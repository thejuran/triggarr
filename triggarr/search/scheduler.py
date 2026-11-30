"""APScheduler integration with FastAPI lifespan for automated search cycles.

Creates interval jobs for Radarr and Sonarr search cycles, managed through
FastAPI's lifespan context manager.  Shared state is exposed on ``app.state``
so that web routes can read it without coupling.  The ``make_search_job``
factory creates job closures that read from ``app.state`` rather than
capturing variables, enabling future hot-reload of clients and settings.

Phase 65 hardening layered on top of the original wiring:
- SAFETY-02 (65-01): narrow-tuple cycle except + EVENT_JOB_ERROR listener so
  code-bug exceptions escape APScheduler's default silence.
- SAFETY-03 (65-02): per-job consecutive-failure counter on
  ``app.state.search_failures`` driven by the graded cycle outcome
  (``outcome.cycle_alert_verdict``);
  split persistence branch with ``app.state.persistence_degraded`` flag.
- RES-01 (65-03): configurable shutdown drain (``_SHUTDOWN_DRAIN_TIMEOUT``,
  env-overridable via ``TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT``) + holder identity
  on ``app.state.search_lock_holder``; INFO-on-entry and WARNING-on-timeout
  shutdown logs both name the stuck cycle and elapsed runtime so operators
  see what was draining even if Docker SIGKILLs mid-drain.
"""

from __future__ import annotations

import asyncio
import functools
import math
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
import httpx
import pydantic
from apscheduler.events import EVENT_JOB_ERROR
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from loguru import logger

from triggarr.attribution import ensure_cutover_recorded
from triggarr.clients.base import ArrClient, Tag
from triggarr.clients.lidarr import LidarrClient
from triggarr.clients.radarr import RadarrClient
from triggarr.clients.sonarr import SonarrClient
from triggarr.db import (
    close_out_orphaned_pending_searches,
    init_db,
    is_connection_retired,
    migrate_from_state,
    replace_retired_connection,
)
from triggarr.models.config import APP_TYPES, InstanceConfig, Settings
from triggarr.search.engine import (
    _sanitize_exc,
    resolve_tag_id,
    run_lidarr_cycle,
    run_radarr_cycle,
    run_sonarr_cycle,
)
from triggarr.search.outcome import AdvanceReason, CounterAction, cycle_alert_verdict
from triggarr.state import (
    TriggarrState,
    _default_instance_state,
    cleanup_orphaned_instances,
    load_state,
    save_state,
)
from triggarr.tracking import run_tracking_check
from triggarr.update_check import check_for_update


def _read_shutdown_drain_timeout(configured: float = 60.0) -> float:
    """RES-01 / DEBT-06: resolve the graceful-shutdown drain timeout.

    Precedence (D-06, 12-factor): the *configured* value (from
    GeneralConfig.shutdown_drain_timeout) is the default; the
    TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT env var overrides it when set. A
    malformed env value falls back to *configured* rather than crashing.
    A non-finite resolved value (env "nan"/"inf"/"-inf", or a non-finite
    *configured* value) is treated as malformed and falls back to a finite
    default — float() parses those WITHOUT raising and max(value, 1.0)
    does NOT neutralize them (max(nan, 1.0) == nan, max(inf, 1.0) == inf),
    so the isfinite guard is required. The result is clamped to >= 1.0 so
    neither source can disable the drain (e.g. "0"), and is always finite
    so asyncio.timeout gets a real bound.

    Recommended deployment: set the host process manager's stop-timeout
    greater than this value (e.g. docker-compose stop_grace_period: 90s,
    docker run --stop-timeout 90, systemd TimeoutStopSec=90) so the
    in-process drain has time to complete before SIGKILL.
    """
    raw = os.environ.get("TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT")
    if raw is None:
        value = configured
    else:
        try:
            value = float(raw)
        except (ValueError, TypeError):
            value = configured
    if not math.isfinite(value):
        value = configured if math.isfinite(configured) else 60.0
    return max(value, 1.0)


# RES-01 (Codex finding 3): configurable; default 60.0s; clamped >= 1.0 to
# prevent misconfig disabling drain entirely. Recommended deployment: set
# docker-compose stop_grace_period > this value (default 90s).
_SHUTDOWN_DRAIN_TIMEOUT: float = _read_shutdown_drain_timeout()

# RES-03 (D-06): tag-list cache TTL. Successful get_tags() responses are cached
# in app.state.tag_cache for this duration, compared via time.monotonic() (not
# wall-clock, so an NTP/DST adjustment cannot make an entry look permanently
# fresh or instantly expired). 1 hour matches typical *arr tag-list churn.
# Invalidated on instance config save (url/api_key/missing_tag/cutoff_tag
# changes) and on remove_instance. Mirrors the _SHUTDOWN_DRAIN_TIMEOUT
# module-constant pattern; unlike the drain timeout this is NOT operator-
# configurable (no env-override) — the TTL is an internal performance knob.
_TAG_CACHE_TTL_SECONDS: float = 3600.0

# Per-step cap (seconds) on how long cleanup waits for one resource close during
# shutdown and failed-startup cleanup. Hardcoded: NOT operator-configurable, no
# env override. The cap bounds how long cleanup waits for a step; it cannot
# interrupt an OS thread blocked inside sqlite3, and a close still blocked at
# process exit can still delay that exit because no forced exit is added.
_CLEANUP_STEP_TIMEOUT: float = 5.0


def _cached_tags_cover_config(cached_tags: list[Tag], instance_config: InstanceConfig) -> bool:
    """Return True when every tag the instance is configured with is in the cached list.

    A tag created in the *arr after the list was cached is invisible until the
    TTL expires; config saves invalidate the cache, but *arr-side changes do
    not. Treating a list that lacks a configured tag as stale makes the
    resolver fetch once before a queue is skipped as "tag not found". A tag
    that really is missing costs one tag-list fetch per cycle until fixed.
    """
    return all(
        resolve_tag_id(tag_name, cached_tags) is not None
        for tag_name in (instance_config.missing_tag, instance_config.cutoff_tag)
        if tag_name
    )


def _revalidate_queued_instance(
    app: FastAPI,
    app_name: str,
    instance_name: str,
    *,
    expected_stable_id: str,
    expected_client: ArrClient,
) -> InstanceConfig | None:
    """Return the live configuration if queued work may still run for this instance, else None.

    Must be called while holding ``app.state.search_lock``. Work that read its
    client and configuration before waiting for the lock may find the instance
    gone when it gets the lock. The name alone is not enough: an instance
    removed and then created again under the same name is a different
    instance, with a new stable ID and a new client. The instance must still be
    configured and enabled under that name with the same stable ID, and the
    client registered under that name must be the very object the work
    captured (compared by identity, since a replaced client has been closed).

    Stable IDs are compared for equality, not required to be non-empty: test
    fixtures (and only they) hold instances with an empty ID, and the client
    identity half of the rule still turns stale work away there.

    Synchronous and free of I/O.
    """
    live_config = app.state.settings.get_enabled_instances(app_name).get(instance_name)
    if live_config is None or live_config.id != expected_stable_id:
        return None
    if getattr(app.state, f"{app_name}_clients", {}).get(instance_name) is not expected_client:
        return None
    return live_config


def make_search_job(
    app: FastAPI, app_name: str, instance_name: str, state_path: Path
) -> Callable[[], Awaitable[None]]:
    """Create an async job function that reads client/state/settings from app.state.

    The returned closure reads all shared objects from ``app.state`` at
    execution time rather than capturing them at creation time.  This
    allows the config editor (Plan 03) to swap clients and settings
    without restarting the scheduler.

    Args:
        app: The FastAPI application instance.
        app_name: One of the APP_TYPES values ("radarr", "sonarr", "lidarr").
        instance_name: Name of this instance (e.g., "Default", "4K").
        state_path: Path to the JSON state file for persistence.

    Returns:
        An async callable suitable for ``scheduler.add_job()``.
    """
    cycle_fns = {"radarr": run_radarr_cycle, "sonarr": run_sonarr_cycle, "lidarr": run_lidarr_cycle}
    cycle_fn = cycle_fns.get(app_name)
    if cycle_fn is None:
        logger.warning("{app}: search cycle not implemented yet, skipping", app=app_name.title())

        async def job() -> None:
            return

        return job

    async def job() -> None:
        clients = getattr(app.state, f"{app_name}_clients", {})
        client = clients.get(instance_name)
        if client is None:
            return
        instance_config = app.state.settings.get_enabled_instances(app_name).get(instance_name)
        if instance_config is None:
            return
        async with app.state.search_lock:
            # The client and configuration above were read before waiting for
            # the lock. An instance can be removed, or removed and created
            # again under the same name, while this job waits. Running then
            # would search through the removed instance's client, record
            # pending searches under its stable ID and track them with that
            # same ID, so selecting rows by stable ID alone does not stop it.
            live_config = _revalidate_queued_instance(
                app, app_name, instance_name, expected_stable_id=instance_config.id, expected_client=client
            )
            if live_config is None:
                logger.info(
                    "{app}/{inst}: skipped a queued search -- the instance was removed or changed while it waited",
                    app=app_name.title(),
                    inst=instance_name,
                )
                return
            instance_config = live_config
            # SAFETY-03: per-job consecutive-failure counter key; also reused
            # by plan 65-03 (lock-holder identity). Assigned first so every
            # branch below can reference it.
            job_id = f"{app_name}_{instance_name}_search"
            # RES-01: record holder identity INSIDE the lock so the shutdown
            # drain can name the stuck cycle. Cleared in the outer finally
            # below — runs even when a propagated exception (RuntimeError
            # from SAFETY-02, re-raised OSError/aiosqlite.Error from the
            # persistence branch below) escapes through.
            app.state.search_lock_holder = (job_id, time.monotonic())
            # RES-03: build the tag resolver at job execution time so it reads
            # app.state.tag_cache at call time (consistent with the "read from
            # app.state at call time" philosophy). The resolver returns a fresh
            # cache entry within the TTL, otherwise fetches and stores. It does
            # NOT catch exceptions: a failed get_tags() propagates to the cycle
            # fn's existing except guard so a transient outage is never cached
            # (D-07 negative-caching avoidance — the store line is unreachable
            # when get_tags() raises).
            cache_key = (app_name, instance_name)

            async def _get_tags_cached() -> list[Tag]:
                cache = app.state.tag_cache
                entry = cache.get(cache_key)
                if entry is not None:
                    cached_tags, fetched_at = entry
                    if time.monotonic() - fetched_at < _TAG_CACHE_TTL_SECONDS and _cached_tags_cover_config(
                        cached_tags, instance_config
                    ):
                        return cached_tags
                fresh_tags = await client.get_tags()
                cache[cache_key] = (fresh_tags, time.monotonic())
                return fresh_tags

            try:
                # SAFETY-03: shared cycle body — counter increment/reset + persistence.
                # Caller (this job()) already holds search_lock; _run_one_cycle must
                # NOT acquire it again (single asyncio.Lock; double-acquire deadlocks).
                await _run_one_cycle(
                    app, app_name, instance_name, client, instance_config,
                    state_path, _get_tags_cached,
                )

                # --- Tracking check: resolve pending search outcomes for this instance ---
                try:
                    tracking_result = await run_tracking_check(
                        app.state.db,
                        client,
                        app_name.title(),
                        instance_name,
                        app.state.settings.general.tracking_window_minutes,
                        instance_stable_id=instance_config.id,
                    )
                    resolved = (
                        tracking_result["grabbed"]
                        + tracking_result["partial"]
                        + tracking_result.get("partial_expired", 0)
                        + tracking_result["unresolved"]
                        + tracking_result.get("unconfirmed_expired", 0)
                    )
                    identity_skipped = tracking_result.get("identity_skipped", 0)
                    if resolved > 0 or tracking_result["errors"] > 0 or identity_skipped > 0:
                        logger.info(
                            "Tracking: {grabbed} grabbed, {partial} partial, "
                            "{partial_expired} partial_expired, "
                            "{unresolved} unresolved, {unconfirmed_expired} unconfirmed_expired, {errors} errors, "
                            "identity_skipped={identity_skipped}",
                            grabbed=tracking_result["grabbed"],
                            partial=tracking_result["partial"],
                            partial_expired=tracking_result.get("partial_expired", 0),
                            unresolved=tracking_result["unresolved"],
                            unconfirmed_expired=tracking_result.get("unconfirmed_expired", 0),
                            errors=tracking_result["errors"],
                            identity_skipped=identity_skipped,
                        )
                except (
                    httpx.HTTPError,
                    pydantic.ValidationError,
                    aiosqlite.Error,
                    OSError,
                ) as tracking_exc:
                    # CR-01: match the sanitization split applied in
                    # `_on_job_error` (see its docstring): httpx/pydantic
                    # exceptions route through `_sanitize_exc` to strip
                    # `request.url` credentials that may carry `?apikey=`
                    # query parameters on legacy *arr installs. aiosqlite
                    # and OSError messages do not carry secrets, so plain
                    # `str(exc)` keeps them readable for debugging.
                    logger.warning(
                        "Tracking: check failed -- {exc}",
                        exc=(
                            _sanitize_exc(tracking_exc)
                            if isinstance(
                                tracking_exc,
                                httpx.HTTPError | pydantic.ValidationError,
                            )
                            else str(tracking_exc)
                        ),
                    )
            finally:
                # RES-01: clear holder regardless of how we exit the in-lock
                # body (success, narrow-tuple swallow + return, persistence
                # re-raise, or propagated unexpected exception).
                app.state.search_lock_holder = None

    return job


def _record_cycle_failure(
    app: FastAPI, job_id: str, app_name: str, reason: str, *, label: str = "search cycle failed"
) -> int:
    """SAFETY-03: increment the per-job failure counter and log at the appropriate level.

    Uses ``>=`` (per RESEARCH A6: count==threshold IS ERROR — the threshold
    represents "the Nth failure escalates"). Returns the new count for
    testability.

    Args:
        app: FastAPI app holding ``app.state.search_failures`` and ``app.state.settings``.
        job_id: ``f"{app_name}_{instance_name}_search"`` — the counter key.
        app_name: Lower-case *arr name ("radarr", "sonarr", "lidarr").
        reason: Pre-sanitized human-readable failure reason for the log line.
        label: Lead-in for the log line; cycles that only saw server-error replies
            use wording that does not claim a search failed.
    """
    count = app.state.search_failures.get(job_id, 0) + 1
    app.state.search_failures[job_id] = count
    threshold = app.state.settings.general.max_consecutive_failures
    # SAFETY-03: >= per RESEARCH A6 (count==threshold IS ERROR)
    log_fn = logger.error if count >= threshold else logger.warning
    log_fn(
        "{app}: {label} ({count}/{threshold}) -- {reason}",
        app=app_name.title(),
        label=label,
        count=count,
        threshold=threshold,
        reason=reason,
    )
    return count


def _plural_commands(n: int) -> str:
    return f"{n} search command{'' if n == 1 else 's'}"


def _evaluate_cycle_outcome(app: FastAPI, app_name: str, instance_name: str, job_id: str) -> bool:
    """OUTCOME-04 (spec Sec 3.3): derive cycle outcome from the cycle's grade, not `connected`.

    The engine grades every cycle Success / Partial / Failed / Nothing needed
    searching and persists it as ``state[app][inst]["last_cycle"]``. A
    reachable *arr that rejects every command still grades Failed, so the
    counter must read the grade, not `connected` -- a *arr that is up but
    rejecting commands must still trip the alert. `connected` remains a
    separate health signal the counter no longer reads; it still drives the
    dashboard's connected/unreachable card body.

    Which cycles move the counter is decided by
    ``triggarr.search.outcome.cycle_alert_verdict`` (D-18): a Failed cycle
    advances it, and so does a Partial cycle with nothing accepted that holds
    a confirmed failure, an explicit HTTP 5xx reply to a search command, or a
    confirmed queue configuration/data failure. Timeouts, dropped connections
    and a queue skipped only because tags could not be loaded leave it
    unchanged, and are logged on their own line.

    Returns True on success (counter reset or left unchanged), False when the
    counter advanced (counter incremented + escalation logged). A missing or
    non-dict ``last_cycle`` (pre-first-cycle, or a tampered/garbage record) is
    treated as success so the pre-first-cycle state never double-counts and a
    malformed record never crashes or false-escalates (T-78-15).

    Called from ``_run_one_cycle``, which is the shared helper used by both
    the scheduled ``make_search_job`` path and the manual ``search_now`` route.
    """
    ist = app.state.triggarr_state.get(app_name, {}).get(instance_name, {})
    verdict = cycle_alert_verdict(ist.get("last_cycle"))
    if verdict.action is CounterAction.ADVANCE:
        label = "search cycle failed"
        if verdict.reason is AdvanceReason.UNREACHABLE:
            # Log-line continuity: operators already search logs/alerts for
            # this exact phrase from the pre-78-05 connected-based path.
            reason = "instance unreachable"
        elif verdict.reason is AdvanceReason.GRADED_FAILED:
            reason = f"cycle graded Failed ({verdict.failed} failed, {verdict.unevaluated} queue(s) not evaluated)"
        else:
            parts: list[str] = []
            if verdict.failed > 0:
                parts.append(f"{verdict.failed} failed")
            if verdict.http_5xx > 0:
                parts.append(f"the app answered {_plural_commands(verdict.http_5xx)} with server errors")
            if verdict.unevaluated_confirmed > 0:
                parts.append(f"{verdict.unevaluated_confirmed} queue(s) skipped (tag not found or malformed data)")
            if verdict.malformed > 0:
                parts.append(f"{verdict.malformed} malformed record(s) skipped")
            if verdict.timed_out > 0:
                parts.append(f"{verdict.timed_out} other unconfirmed not counted")
            reason = f"cycle graded Partial with no accepted command ({', '.join(parts)})"
            if verdict.reason is AdvanceReason.SERVER_ERRORS:
                label = "search endpoint errors"
                reason = f"{', '.join(parts)}; the searches may or may not have run"
            elif verdict.reason is AdvanceReason.QUEUE_PROBLEMS:
                label = "search cycle problems"
        _record_cycle_failure(app, job_id, app_name, reason=reason, label=label)
        return False
    if verdict.action is CounterAction.UNCHANGED:
        # Nothing was confirmed accepted and nothing qualifies as a failure, so
        # the cycle neither proves recovery nor counts toward the alert.
        signals = [
            f"{count} {noun}"
            for count, noun in (
                (verdict.unconfirmed, "unconfirmed"),
                (verdict.malformed, "malformed"),
                (verdict.unevaluated, "unevaluated"),
            )
            if count > 0
        ]
        logger.info(
            "{app}: cycle had no accepted command ({signals}) -- failure counter left unchanged at {count}",
            app=app_name.title(),
            signals=", ".join(signals),
            count=app.state.search_failures.get(job_id, 0),
        )
        return True
    # Success / Nothing needed searching / Partial with an accepted command /
    # unknown-or-missing record (pre-first-cycle) -- all reset the counter per
    # spec Sec 3.3.
    app.state.search_failures[job_id] = 0
    return True


async def _run_one_cycle(
    app: FastAPI,
    app_name: str,
    instance_name: str,
    client: ArrClient,
    instance_config: InstanceConfig,
    state_path: Path,
    get_tags_fn: Callable[[], Awaitable[list[Tag]]],
) -> None:
    """SAFETY-03: shared cycle body for both scheduled and manual search paths.

    Caller MUST hold app.state.search_lock for the full duration.
    This helper acquires NO lock of its own — both callers (make_search_job's
    job() and the manual search_now route) already hold app.state.search_lock
    before calling this function. A second acquisition of the single-worker
    asyncio.Lock would deadlock.

    Counter increment/reset, persistence, and persistence_degraded flag
    are all managed here so both paths share identical semantics.

    Args:
        app: The FastAPI application instance.
        app_name: Lower-case *arr name ("radarr", "sonarr", "lidarr").
        instance_name: Name of this instance (e.g., "Default", "4K").
        client: Already-constructed ArrClient (api_key consumed at init).
        instance_config: Per-instance settings (InstanceConfig).
        state_path: Path to the JSON state file for persistence.
        get_tags_fn: Async callable returning list[Tag] (caller constructs).
    """
    cycle_fns = {"radarr": run_radarr_cycle, "sonarr": run_sonarr_cycle, "lidarr": run_lidarr_cycle}
    cycle_fn = cycle_fns.get(app_name)
    if cycle_fn is None:
        logger.warning("{app}: search cycle not implemented yet, skipping", app=app_name.title())
        return

    job_id = f"{app_name}_{instance_name}_search"

    # --- Cycle execution (narrow-tuple catch; OSError REMOVED — Codex
    # finding 2: OSError is durability, not transient *arr blip). ---
    try:
        app.state.triggarr_state = await cycle_fn(
            client,
            app.state.triggarr_state,
            instance_name,
            instance_config,
            app.state.settings,
            app.state.db,
            get_tags_fn=get_tags_fn,
        )
    # SAFETY-02: narrow tuple — code-bug exceptions (RuntimeError,
    # KeyError, etc.) intentionally propagate to APScheduler's
    # EVENT_JOB_ERROR listener (_on_job_error). Do NOT add
    # asyncio.CancelledError here: it is BaseException, not Exception,
    # and the shutdown drain depends on its propagation.
    # SAFETY-03 (Codex finding 2): OSError moved to the dedicated
    # persistence branch below; persistence durability failures must
    # not be conflated with transient *arr cycle blips.
    except (httpx.HTTPError, pydantic.ValidationError, aiosqlite.Error) as exc:
        _record_cycle_failure(app, job_id, app_name, reason=_sanitize_exc(exc))
        return

    # SAFETY-03 (Codex finding 1): cycle outcome derived from
    # state[app][inst][connected] — covers the REAL *arr outage path
    # where the engine catches httpx.HTTPError internally, sets
    # connected = False, and returns state without raising.
    _evaluate_cycle_outcome(app, app_name, instance_name, job_id)

    # SAFETY-03 (Codex finding 2): persistence is its own try/except.
    # OSError / aiosqlite.Error here are durability failures, NOT
    # transient *arr blips. Log ERROR immediately (no threshold gate),
    # mark persistence_degraded, and re-raise so EVENT_JOB_ERROR also
    # logs with job_id context. The counter is NOT incremented.
    try:
        await asyncio.get_running_loop().run_in_executor(
            None, save_state, app.state.triggarr_state, state_path
        )
        # WR-09: clear `persistence_degraded` once a save succeeds.
        app.state.persistence_degraded = False
    except (OSError, aiosqlite.Error) as persist_exc:
        app.state.persistence_degraded = True
        logger.error(
            "{app}: persistence failed -- {exc}",
            app=app_name.title(),
            exc=_sanitize_exc(persist_exc),
        )
        raise


def _on_job_error(event) -> None:
    """SAFETY-02: log propagated job exceptions at ERROR level.

    Registered via ``add_listener`` on the AsyncIOScheduler so that
    exceptions which fall outside the narrow tuple in ``make_search_job``
    (RuntimeError, KeyError, etc.) become operator-visible instead of
    disappearing into APScheduler's stdlib-logging silence.

    Sanitization split: httpx/pydantic exceptions route through
    ``_sanitize_exc`` (engine.py) to strip ``request.url`` credentials that
    may contain ``apikey=`` query parameters. All other exception types use
    ``str(exc)`` — Triggarr's non-httpx exceptions do not carry secrets.
    """
    exc = event.exception
    exc_repr = (
        _sanitize_exc(exc)
        if isinstance(exc, httpx.HTTPError | pydantic.ValidationError)
        else str(exc)
    )
    logger.error(
        "Job {job} failed unexpectedly: {type}: {exc}",
        job=event.job_id,
        type=type(exc).__name__,
        exc=exc_repr,
    )


# Strong references to close tasks that outlived the cap, so the event loop's
# weak reference cannot let them be garbage-collected while pending. Emptied by
# the done-callback attached when a task is abandoned.
_ABANDONED_CLOSE_TASKS: set[asyncio.Task] = set()


def _observe_abandoned_close(context: str, label: str, reason: str, task: asyncio.Task) -> None:
    """Done-callback for an abandoned close task: release it and log its outcome.

    ``reason`` says why the close was abandoned: "the cap" when the wait timed
    out, or "the caller was cancelled" when ``_safe_close`` itself was cancelled.
    Logged at DEBUG: a timed-out step was already reported once at WARNING when
    the cap fired. Retrieving the exception here also prevents asyncio's "Task
    exception was never retrieved" report. Never logs ``str(exc)``.
    """
    _ABANDONED_CLOSE_TASKS.discard(task)
    if task.cancelled():
        outcome = "cancelled"
    else:
        exc = task.exception()
        if exc is None:
            outcome = "finished"
        elif isinstance(exc, Exception):
            outcome = _sanitize_exc(exc)
        else:
            outcome = type(exc).__name__
    logger.debug(
        "{context}: abandoned close of {label} ended after {reason} ({outcome})",
        context=context,
        label=label,
        reason=reason,
        outcome=outcome,
    )


def _retrieve_close_result(task: asyncio.Task) -> None:
    """Done-callback attached to every close task: retrieve its result, log nothing.

    Retrieving the exception guarantees asyncio never reports "Task exception was
    never retrieved" (with the raw exception text, which can carry a URL with
    credentials) for a close task, whichever way ``_safe_close`` exits. Retrieval
    is idempotent, so later ``task.exception()`` calls are unaffected.
    """
    if task.cancelled():
        return
    task.exception()


async def _safe_close(context: str, label: str, close_fn: Callable[[], Awaitable[None]]) -> bool:
    """Attempt one cleanup step, wait at most ``_CLEANUP_STEP_TIMEOUT`` seconds, never raise.

    Returns whether the step completed. The close runs in a task this helper
    owns and only this helper's wait is bounded: awaiting the close directly
    inside ``asyncio.timeout`` would not return at the cap, because
    ``aiosqlite.Connection.close()`` awaits again in its own ``finally`` after
    being cancelled and so may never finish while its worker thread is blocked.
    """
    try:
        task = asyncio.ensure_future(close_fn())
    except Exception as exc:
        logger.warning(
            "{context}: could not close {label} ({exc}); continuing",
            context=context,
            label=label,
            exc=_sanitize_exc(exc) if isinstance(exc, Exception) else type(exc).__name__,
        )
        return False
    task.add_done_callback(_retrieve_close_result)
    done: set[asyncio.Future] = set()
    abandon_reason = "the cap"
    try:
        done, _ = await asyncio.wait({task}, timeout=_CLEANUP_STEP_TIMEOUT)
    except asyncio.CancelledError:
        abandon_reason = "the caller was cancelled"
        if task.done() and not task.cancelled():
            failure = task.exception()
            if failure is not None:
                logger.warning(
                    "{context}: could not close {label} ({exc}); continuing",
                    context=context,
                    label=label,
                    exc=_sanitize_exc(failure) if isinstance(failure, Exception) else type(failure).__name__,
                )
        raise
    finally:
        if not task.done():
            _ABANDONED_CLOSE_TASKS.add(task)
            task.add_done_callback(functools.partial(_observe_abandoned_close, context, label, abandon_reason))
            task.cancel()
    if task not in done:
        logger.warning(
            "{context}: {label} did not close within {t}s; continuing",
            context=context,
            label=label,
            t=_CLEANUP_STEP_TIMEOUT,
        )
        return False
    if task.cancelled():
        logger.warning(
            "{context}: could not close {label} ({exc}); continuing",
            context=context,
            label=label,
            exc="cancelled",
        )
        return False
    exc = task.exception()
    if exc is None:
        return True
    logger.warning(
        "{context}: could not close {label} ({exc}); continuing",
        context=context,
        label=label,
        exc=_sanitize_exc(exc) if isinstance(exc, Exception) else type(exc).__name__,
    )
    return False


def _safe_stop_scheduler(context: str, scheduler) -> bool:
    """Request a scheduler stop; log and continue on failure, never raise.

    Synchronous because ``BaseScheduler.shutdown`` is a sync call. For a real
    ``AsyncIOScheduler`` a True return means the stop was requested: its
    shutdown queues the state change on the event loop, which takes effect on
    the next loop iteration.
    """
    try:
        scheduler.shutdown(wait=False)
    except Exception as exc:
        logger.warning(
            "{context}: could not stop the scheduler ({exc}); continuing",
            context=context,
            exc=_sanitize_exc(exc),
        )
        return False
    return True


async def _stop_scheduler_if_running(context: str, scheduler) -> bool:
    """Stop the scheduler only if it is actually running; report whether it is observed stopped.

    Never raises. The state is read from the scheduler rather than from a flag
    set after ``start()`` returns: ``BaseScheduler.start()`` sets its running
    state before logging, dispatching its start event and waking up
    (``base.py:213-218``), so a ``start()`` that raises can leave it running.
    A scheduler that is not running is never shut down, which would raise
    ``SchedulerNotRunningError``.
    """
    if not scheduler.running:
        return False
    if not _safe_stop_scheduler(context, scheduler):
        return False
    # AsyncIOScheduler.shutdown only queues the real shutdown on the event loop;
    # one loop iteration lets it take effect before the state is re-read.
    await asyncio.sleep(0)
    if scheduler.running:
        logger.warning("{context}: the scheduler did not stop; continuing", context=context)
        return False
    return True


async def _close_through_cancellation(
    context: str, label: str, close_fn: Callable[[], Awaitable[None]]
) -> tuple[bool, asyncio.CancelledError | None]:
    """Run one ``_safe_close`` step; if the caller is cancelled meanwhile, hand the cancellation back.

    Returns ``(closed, cancellation)``. A cancellation is returned rather than
    raised so failed-startup cleanup and shutdown can still attempt every remaining step
    (the database last, which is what lets the process exit); the caller must
    re-raise it once cleanup is done.
    """
    try:
        return await _safe_close(context, label, close_fn), None
    except asyncio.CancelledError as cancel:
        logger.warning(
            "{context}: closing {label} was interrupted by cancellation; continuing",
            context=context,
            label=label,
        )
        return False, cancel


def _describe_closed(parts: list[str]) -> str:
    """Join closed-resource descriptions as "a, b and c"."""
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def create_lifespan(
    settings: Settings, state_path: Path, config_path: Path
) -> Callable[..., AsyncIterator[None]]:
    """Build a FastAPI lifespan context manager wired to APScheduler.

    Creates long-lived API clients for enabled apps, schedules interval
    jobs for each, and ensures clean shutdown of both the scheduler and
    clients on application exit.  All shared objects are exposed on
    ``app.state`` for web route access.

    Args:
        settings: Application settings with app configs and intervals.
        state_path: Path to the JSON state file for persistence.
        config_path: Path to the TOML configuration file.

    Returns:
        An async context manager suitable for ``FastAPI(lifespan=...)``.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        state: TriggarrState = load_state(state_path)
        scheduler = AsyncIOScheduler()

        # Clean up orphaned instances and ensure new instances get default state
        state = cleanup_orphaned_instances(state, settings)
        for app_type in APP_TYPES:
            instances = getattr(settings, app_type, {})
            for inst_name in instances:
                if inst_name not in state.get(app_type, {}):
                    if app_type not in state:
                        state[app_type] = {}  # type: ignore[literal-required]
                    state[app_type][inst_name] = _default_instance_state()  # type: ignore[literal-required]

        # Initialize search history database with shared WAL connection
        db_path = state_path.parent / "triggarr.db"
        # Resources are tracked as plain locals from the moment they are acquired,
        # so failed-startup cleanup never depends on app.state having been populated.
        db: aiosqlite.Connection | None = None
        created_clients: list[tuple[str, str, ArrClient]] = []

        try:
            db = await aiosqlite.connect(db_path)
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA synchronous=NORMAL")
            # Phase 81 (S1): ensure_config has already backfilled every instance's
            # stable ID before this lifespan runs (startup runs before the
            # lifespan, triggarr/__main__.py _run), so this mapping is complete
            # for the one-time v10 association of existing rows.
            instance_stable_ids = {
                (app_type.title(), name): cfg.id
                for app_type in APP_TYPES
                for name, cfg in getattr(settings, app_type).items()
                if cfg.id
            }
            await init_db(db, db_path, instance_stable_ids=instance_stable_ids)
            # Migrate existing search_log from state.json to SQLite (one-time).
            # Runs before the cutover so imported pre-fix rows fall at or below
            # the cutover's high-water mark (legacy, and disclosed).
            if state.get("search_log"):
                migrated = await migrate_from_state(db, state["search_log"])
                if migrated > 0:
                    state["search_log"] = []
                    await asyncio.get_running_loop().run_in_executor(None, save_state, state, state_path)

            # Phase 81: record the attribution cutover exactly once, after the
            # migration that creates its schema and after the one-time import
            # above, so every pre-fix row is at or below its high-water mark.
            # Deliberately not
            # caught -- a failed cutover must stop startup the same way a failed
            # migration does, so pre-cutover pending rows are never tracked
            # under the new ownership rules.
            await ensure_cutover_recorded(db, {name: cfg.id for name, cfg in settings.sonarr.items()})

            # Close pending searches that no configured instance owns: searches
            # left by instances removed before this release, and by a removal
            # whose close-out failed after the settings write. Must run after
            # the cutover is recorded (before that nothing counts as Legacy and
            # pre-cutover Sonarr rows would be rewritten). The set covers every
            # configured instance, disabled ones included (never
            # get_enabled_instances), so a disabled instance keeps its pending
            # searches. It runs for a configuration with zero instances too: a
            # missing or invalid configuration never reaches the lifespan
            # (ensure_config exits first). Deliberately non-fatal, unlike the
            # cutover: a row is only ever selected under its own stable ID, so
            # an orphan row is not checked or credited by any configured
            # instance, and the next start repeats the sweep. CancelledError is
            # not caught and reaches the failed-startup cleanup. After a
            # failure the connection is either verified clean or replaced
            # before startup continues.
            configured_instance_ids = {
                (app_type.title(), cfg.id)
                for app_type in APP_TYPES
                for cfg in getattr(settings, app_type).values()
                if cfg.id
            }
            try:
                await close_out_orphaned_pending_searches(db, configured=configured_instance_ids)
            except Exception as sweep_exc:
                logger.error(
                    "Startup: could not close out orphaned pending searches ({exc}); "
                    "startup continues and the check runs again at the next start",
                    exc=_sanitize_exc(sweep_exc),
                )
                # A sweep whose rollback could not be verified leaves the
                # connection closed so its abandoned changes can never be
                # committed; continue on a clean connection to the same file.
                # An error here is not caught on purpose: without a usable
                # database, startup must stop through the cleanup below.
                if is_connection_retired(db):
                    db = await replace_retired_connection(db)

            # --- Create long-lived clients for enabled instances ---
            client_classes: dict[str, type[ArrClient]] = {
                "radarr": RadarrClient, "sonarr": SonarrClient, "lidarr": LidarrClient,
            }
            all_clients: dict[str, dict[str, ArrClient]] = {}

            for app_type in APP_TYPES:
                clients: dict[str, ArrClient] = {}
                cls = client_classes[app_type]
                for inst_name, cfg in settings.get_enabled_instances(app_type).items():
                    clients[inst_name] = cls(
                        base_url=cfg.url,
                        api_key=cfg.api_key,
                        timeout=settings.general.request_timeout,
                        page_size=settings.general.page_size,
                    )
                    created_clients.append((app_type, inst_name, clients[inst_name]))
                all_clients[app_type] = clients

            # --- Expose all shared state on app.state ---
            app.state.triggarr_state = state
            app.state.settings = settings
            app.state.db = db
            app.state.scheduler = scheduler
            app.state.radarr_clients = all_clients.get("radarr", {})
            app.state.sonarr_clients = all_clients.get("sonarr", {})
            app.state.lidarr_clients = all_clients.get("lidarr", {})
            app.state.config_path = config_path
            app.state.state_path = state_path
            # search_lock serializes (a) search cycles in scheduler.make_search_job and
            # (b) every config-save call to _atomic_toml_write in triggarr.web.routes.
            # SAFETY-05 (Assumption A1): this asyncio.Lock is correct only because
            # Triggarr runs a single uvicorn worker (__main__.py constructs uvicorn.Config
            # without workers=N). Adding --workers >1 would silently break serialization
            # because asyncio.Lock is per-event-loop. If you ever introduce multi-worker
            # uvicorn, replace this with a file-level lock (fcntl.flock) or a process-level
            # primitive. Verified statically by tests/audit_lock_coverage.py (AST audit of
            # routes.py) and dynamically by
            # tests/test_web.py::test_concurrent_settings_save_serialized.
            app.state.search_lock = asyncio.Lock()
            # WR-05: `app.state` is starlette.datastructures.State -- a
            # SimpleNamespace-like __dict__ container with no class slot to
            # attach __annotations__. Inline `: type = value` annotations on
            # these attributes were misleading: they are discarded at runtime
            # and not stored anywhere consultable. Document the intended types
            # in comments instead so readers do not infer enforcement that
            # does not exist.
            # last_search_time: dict[str, float]  (key: rate-limit token, value: monotonic ts)
            app.state.last_search_time = {}
            # last_refresh_time: dict[str, float]  (key: rate-limit token, value: monotonic ts)
            # Sibling rate-limit dict for the refresh_counts endpoint (D-08, Phase 74).
            # Independent of last_search_time so a count refresh and a manual search
            # do not rate-limit each other.
            app.state.last_refresh_time = {}
            # reset_token: tuple[str, float] | None  (CSPRNG token string, expiry as monotonic ts)
            # Set by reset_request_post, consumed and cleared by reset_confirm_post.
            # A container restart sets this to None, invalidating any pending reset token (D-04, D-18).
            app.state.reset_token = None
            # last_reset_time: dict[str, float]  (key: "request"/"confirm", value: monotonic ts)
            # Rate-limit gate for both reset endpoints (D-14, D-15).
            app.state.last_reset_time = {}
            app.state.last_health_check = None
            # SAFETY-03: per-job consecutive-failure counter keyed by
            # f"{app_name}_{instance_name}_search". Incremented when the engine
            # cycle returns with connected=False or when the narrow-tuple cycle
            # catch fires; reset on cycle success.
            # search_failures: dict[str, int]
            app.state.search_failures = {}
            # SAFETY-03 (Codex finding 2): set to True when save_state raises
            # OSError/aiosqlite.Error mid-persistence. Observable state only in
            # this phase; future phase may surface via /health endpoint.
            # persistence_degraded: bool
            app.state.persistence_degraded = False
            # RES-01 (Codex finding 3): tuple[str, float] | None holding the
            # currently-running cycle's (job_id, monotonic_start). Set INSIDE
            # `async with search_lock` in make_search_job; cleared in the same
            # block's finally. Read by the shutdown drain to log which instance
            # is stuck and how long it's been running.
            # search_lock_holder: tuple[str, float] | None
            app.state.search_lock_holder = None
            # RES-03 (D-05): tag-list cache keyed by (app_name, instance_name).
            # value: (tags: list[Tag], fetched_at: float) where fetched_at is
            # time.monotonic() at the moment of a successful get_tags() fetch.
            # Read+populated by the resolver built in make_search_job's job()
            # closure (and by search_now in routes). Invalidated on instance config
            # save for changed instances; cleared on remove_instance. Only
            # successful fetches are stored (no negative caching — D-07).
            # tag_cache: dict[tuple[str, str], tuple[list, float]]
            app.state.tag_cache = {}

            # Import update_info dict once at lifespan start (not inside job)
            # to avoid circular import during scheduler ticks.
            from triggarr.web.routes import update_info as _update_info

            app.state.update_info = _update_info

            # Sync auth_state at startup so the nav bar logout link renders
            # correctly for users whose session cookie is still valid after restart.
            from triggarr.web.routes import _sync_auth_state

            _sync_auth_state(settings)

            # --- Schedule jobs for enabled instances using make_search_job ---
            for app_name in APP_TYPES:
                for inst_name, cfg in settings.get_enabled_instances(app_name).items():
                    job_fn = make_search_job(app, app_name, inst_name, state_path)
                    job_id = f"{app_name}_{inst_name}_search"
                    scheduler.add_job(
                        job_fn,
                        "interval",
                        minutes=cfg.search_interval,
                        id=job_id,
                        next_run_time=datetime.now(UTC),
                    )
                    logger.info(
                        "Scheduled {app}/{instance} search every {interval}m (first run: now)",
                        app=app_name.title(),
                        instance=inst_name,
                        interval=cfg.search_interval,
                    )

            # SAFETY-02: surface non-narrow-tuple exceptions that propagate out of
            # make_search_job (RuntimeError, KeyError, etc.) by routing them through
            # the EVENT_JOB_ERROR listener instead of APScheduler's silent default.
            scheduler.add_listener(_on_job_error, EVENT_JOB_ERROR)
            scheduler.start()

            async def update_check_job() -> None:
                result = await check_for_update()
                if result is not None:
                    app.state.update_info.update(result)
                    if result["update_available"]:
                        logger.info("Update available: v{version}", version=result["latest_version"])

            scheduler.add_job(
                update_check_job,
                "interval",
                hours=24,
                id="update_check",
                next_run_time=datetime.now(UTC),
            )
        except BaseException as startup_exc:
            # BaseException, not Exception: a startup cancelled or interrupted
            # mid-step (CancelledError, KeyboardInterrupt, SystemExit) must still
            # close the database, whose non-daemon worker thread otherwise keeps
            # the process from exiting (WR-01). The unchanged exception is re-raised below.
            # The cause is reported first; sanitized because a startup error can
            # carry a URL with credentials. A non-Exception is reported by type only.
            if isinstance(startup_exc, Exception):
                outcome = "failed"
                logger.error("Startup failed ({exc}); closing what was opened", exc=_sanitize_exc(startup_exc))
            else:
                outcome = "interrupted"
                logger.error(
                    "Startup interrupted ({exc}); closing what was opened", exc=type(startup_exc).__name__
                )

            # A cancellation that arrives during cleanup is held, not allowed to
            # stop the remaining steps; it is re-raised once every step has run.
            cleanup_cancel: asyncio.CancelledError | None = None

            # Stop the scheduler first so no job runs against clients about to close.
            try:
                scheduler_stopped = await _stop_scheduler_if_running("Startup cleanup", scheduler)
            except asyncio.CancelledError as cancel:
                scheduler_stopped = False
                cleanup_cancel = cancel

            connections_closed = 0
            for app_type, inst_name, client in reversed(created_clients):
                closed, cancel = await _close_through_cancellation(
                    "Startup cleanup", f"{app_type.title()}/{inst_name!r} connection", client.close
                )
                if closed:
                    connections_closed += 1
                cleanup_cancel = cleanup_cancel or cancel
            db_closed = False
            if db is not None:
                db_closed, cancel = await _close_through_cancellation("Startup cleanup", "database", db.close)
                cleanup_cancel = cleanup_cancel or cancel

            parts = ["the scheduler"] if scheduler_stopped else []
            if db_closed:
                parts.append("the database")
            parts.append(f"{connections_closed} connection(s)")
            logger.error(
                "Startup {outcome}; closed {closed} before exiting", outcome=outcome, closed=_describe_closed(parts)
            )
            # A cancellation during cleanup must not be swallowed. It takes over from
            # an ordinary startup error (chained as its cause); an
            # original cancellation or interrupt is re-raised unchanged.
            if cleanup_cancel is not None and isinstance(startup_exc, Exception):
                raise cleanup_cancel from startup_exc
            raise

        try:
            yield
        finally:
            # 1. Stop scheduler from scheduling new jobs (does NOT wait for async jobs)
            _safe_stop_scheduler("Shutdown", scheduler)

            # 2. Drain any in-flight search cycle before closing resources (DEBT-06)
            # DEBT-06 (D-05): resolve drain timeout from config at shutdown time
            # (env overrides). settings is already in scope here, bound at lifespan
            # startup — no new state-access pattern (same as search_lock /
            # search_lock_holder below). The helper is finite-guaranteed, so
            # asyncio.timeout always gets a bounded argument (FLAG 2 confirmed).
            drain = _read_shutdown_drain_timeout(app.state.settings.general.shutdown_drain_timeout)
            # RES-01 (Codex finding 3): log holder identity on entry to the drain
            # so the operator sees which instance is stuck even if Docker SIGKILLs
            # the process before the timeout fires. Then await with the
            # configurable timeout; log a structured WARNING on timeout.
            holder = getattr(app.state, "search_lock_holder", None)
            if holder:
                job_id, started = holder
                elapsed = time.monotonic() - started
                logger.info(
                    "Shutdown: draining search lock (timeout={t}s); holder={job} elapsed={e:.1f}s",
                    t=drain,
                    job=job_id,
                    e=elapsed,
                )
            else:
                logger.info(
                    "Shutdown: draining search lock (timeout={t}s); no current holder",
                    t=drain,
                )
            # WR-01: use `asyncio.timeout()` (Python 3.11+) instead of
            # `asyncio.wait_for(lock.acquire(), ...)`. The wait_for idiom
            # has a documented footgun: if it is *cancelled* (not timed
            # out), the underlying acquire() task may complete after
            # wait_for has unwound, leaving the lock acquired with no
            # matching release. Shutdown is exactly where a higher-level
            # cancel (uvicorn reload, test re-entry) is most likely to
            # interleave with this code path. `asyncio.timeout()` does
            # not have this race: the acquire() runs in the caller's
            # frame, so a cancel propagates as CancelledError before any
            # state is committed.
            #
            # WR-02: a cancellation that arrives during the drain or any close
            # below is held, not allowed to skip the remaining steps (an open
            # database keeps its non-daemon worker thread alive and the process
            # from exiting); it is re-raised once every step has run.
            shutdown_cancel: asyncio.CancelledError | None = None
            acquired = False
            try:
                try:
                    async with asyncio.timeout(drain):
                        await app.state.search_lock.acquire()
                        acquired = True
                except asyncio.CancelledError as cancel:
                    # The lock-holding search cycle may still be mid-write;
                    # closing anyway is preferred over leaving the process hung.
                    shutdown_cancel = cancel
                    logger.warning("Shutdown: drain interrupted by cancellation; closing anyway")
                except TimeoutError:
                    # Re-read holder defensively: a race could have cleared
                    # it if the cycle finished but a different caller
                    # reacquired the lock before our timeout hit zero.
                    holder = getattr(app.state, "search_lock_holder", None)
                    if holder:
                        job_id, started = holder
                        elapsed = time.monotonic() - started
                        logger.warning(
                            "Shutdown: search cycle did not finish in {timeout}s -- "
                            "job={job} elapsed={elapsed:.1f}s -- forcing close",
                            timeout=drain,
                            job=job_id,
                            elapsed=elapsed,
                        )
                    else:
                        logger.warning(
                            "Shutdown: search lock did not drain in {timeout}s "
                            "(no holder recorded) -- forcing close",
                            timeout=drain,
                        )
            finally:
                # WR-01: release only when acquire actually succeeded. A
                # bare `lock.release()` on an unlocked lock raises
                # RuntimeError and would crash the rest of the lifespan
                # shutdown (client close, db close).
                if acquired:
                    app.state.search_lock.release()

            # 3. Close HTTP clients (all instances). Each close is isolated and
            # capped via _safe_close (LIFE-02): one failing or hung close never
            # stops the remaining clients or the database from closing, and a
            # cancellation meanwhile is held until the database is closed (WR-02).
            for app_type in APP_TYPES:
                for inst_name, client in getattr(app.state, f"{app_type}_clients", {}).items():
                    _, cancel = await _close_through_cancellation(
                        "Shutdown", f"{app_type.title()}/{inst_name!r} connection", client.close
                    )
                    shutdown_cancel = shutdown_cancel or cancel

            # 4. Close shared database connection (all writes complete per step 2)
            _, cancel = await _close_through_cancellation("Shutdown", "database", app.state.db.close)
            shutdown_cancel = shutdown_cancel or cancel

            logger.info("Search engine stopped")
            # Never swallow a cancellation: re-raise it once every step has run.
            if shutdown_cancel is not None:
                raise shutdown_cancel

    return lifespan
