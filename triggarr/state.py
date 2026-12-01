"""Atomic JSON state persistence for Triggarr.

State tracks searched-log positions and search history
across container restarts. All writes use atomic write-then-rename
to prevent corruption if the process crashes mid-write.

v2.3: State is nested per-instance -- each configured instance
(e.g., "Default", "4K Radarr") maintains independent searched-logs.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from loguru import logger

from triggarr.models.config import APP_TYPES

if TYPE_CHECKING:
    from triggarr.models.config import Settings


def get_state_path() -> Path:
    """Return the state file path, derived from TRIGGARR_CONFIG_DIR env var.

    Defaults to /config/state.json when the env var is not set.
    """
    from triggarr.models.config import get_config_dir

    return get_config_dir() / "state.json"


STATE_PATH = get_state_path()
# NOTE: STATE_PATH is evaluated once at first import.
# Changing TRIGGARR_CONFIG_DIR after import has no effect on this constant.
# Functions accept path parameters to allow testing without module reload.


class LastCycleRecord(TypedDict, total=False):
    """Per-instance grade and tally for the most recently finished search cycle (OUTCOME-01/06)."""

    grade: str  # "success" | "partial" | "failed" | "nothing_needed"
    accepted: int  # count of *arr search commands accepted this cycle
    failed: int  # count of *arr search commands that raised an error this cycle
    malformed_skipped: int  # count of malformed *arr records skipped (fed by Phase 80)
    # per active queue ("missing"/"cutoff"), count of malformed *arr records skipped this
    # cycle (Phase 80); absent on legacy records that predate the per-queue breakdown
    malformed_by_queue: dict[str, int]
    # accepted commands whose history row was not saved (D-15; includes PendingCapExceeded per R-02)
    persistence_failed: int
    failure_reasons: list[dict]  # [{"reason": sanitized str, "count": int}]
    unevaluated: list[dict]  # [{"queue": "missing"|"cutoff", "reason": sanitized str}] (fed by Phase 79)
    eligible: dict[str, int]  # per active, evaluated queue: the eligible item count the engine could draw from (R-01)
    fetch_error: str | None  # sanitized reason the whole-cycle fetch failed, else None
    finished_at: str  # ISO Z timestamp -- same value as last_run
    # search commands whose delivery could not be confirmed; absent on records written before
    # Phase 91 -- readers must treat absence as zero
    unconfirmed: int
    # [{"reason": sanitized str, "count": int}]; absent on records written before Phase 91 --
    # readers must treat absence as an empty list
    unconfirmed_reasons: list[dict]
    # how many of the unconfirmed commands were explicit HTTP 5xx replies; absent on older
    # records -- readers must treat absence as zero
    unconfirmed_http_5xx: int
    # how many of the unevaluated entries are confirmed configuration/data failures (tag not found,
    # malformed *arr data) rather than uncertainty (tag fetch failed); absent on older records --
    # readers must treat absence as zero
    unevaluated_confirmed: int


class AppState(TypedDict, total=False):
    """Per-instance searched-log and timing state."""

    missing_pass: int  # How many times missing queue has completed a full pass (0-based, first pass sets to 1)
    cutoff_pass: int  # How many times cutoff queue has completed a full pass (0-based, first pass sets to 1)
    missing_searched: list[str]  # Ordered searched-log (oldest first) for the missing queue
    cutoff_searched: list[str]  # Ordered searched-log (oldest first) for the cutoff queue
    last_run: str | None  # ISO timestamp
    # ISO timestamp -- LEGACY ONLY (R-05): pre-upgrade "last connected cycle" value, preserved
    # verbatim for the "Last success (legacy)" label and as the downgrade fallback (see
    # 78-01 <rollback>); new code never writes it.
    last_success: str | None
    # None until the first new-model cycle; absence drives "Not run yet" and the legacy label.
    last_cycle: LastCycleRecord | None
    # ISO timestamp -- last cycle where >=1 search command was accepted; written only by
    # engine _finalize_cycle; never derived from last_success.
    last_successful_search: str | None
    connected: bool | None  # True after successful fetch, False after failure
    unreachable_since: str | None  # ISO timestamp of first failure, None when healthy
    missing_count: int | None  # Total wanted-missing items (before filtering)
    missing_eligible: int | None  # Items eligible for search (after filtering)
    missing_monitored: int | None  # Monitored items before tag/unreleased filtering
    missing_searchable: int | None  # Searchable units (Sonarr: seasons after dedup; None for Radarr)
    cutoff_count: int | None  # Total cutoff-unmet items (before filtering)
    cutoff_searchable: int | None  # Searchable units for cutoff (Sonarr: seasons; None for Radarr)
    total_items: int | None  # Total library items (Radarr: movies, Sonarr: episodes)
    # [{"tag": name, "field": "missing"|"cutoff", "reason": "not_found"|"fetch_failed"|"malformed"}] --
    # active tag-scoped queues skipped this cycle
    tag_warnings: list[dict]
    # Phase 79: {field: configured tag} for queues whose tag is unresolved this
    # cycle (active or inactive)
    unresolved_tag_scopes: dict[str, str]
    # Phase 79: tag each committed scoped count was computed under (None =
    # untagged); absent pre-upgrade
    scoped_count_tags: dict[str, str | None]


class TriggarrState(TypedDict, total=False):
    """Top-level application state with per-instance cursors.

    radarr, sonarr, and lidarr map instance names to their AppState:
    {"Default": AppState(...), "4K Radarr": AppState(...)}
    """

    radarr: dict[str, AppState]
    sonarr: dict[str, AppState]
    lidarr: dict[str, AppState]
    search_log: list[dict]  # deprecated: migrated to SQLite (SRCH-13), kept for migration compat


def _default_instance_state() -> AppState:
    """Return a fresh AppState for a single instance with empty searched-logs."""
    return AppState(
        missing_searched=[],
        cutoff_searched=[],
        last_run=None,
        last_success=None,
        last_cycle=None,
        last_successful_search=None,
    )


def _default_state(settings: Settings | None = None) -> TriggarrState:
    """Return a fresh default state.

    Without settings: returns empty dicts for radarr/sonarr.
    With settings: populates per-instance entries from configured instance names.
    """
    if settings is None:
        return TriggarrState(radarr={}, sonarr={}, lidarr={}, search_log=[])

    state: TriggarrState = TriggarrState(search_log=[])
    for app_type in APP_TYPES:
        instances = getattr(settings, app_type, {})
        state[app_type] = {name: _default_instance_state() for name in instances}  # type: ignore[literal-required]
    return state


def _is_v22_state_format(data: dict) -> bool:
    """Check if state uses v2.2 flat format (AppState directly under radarr/sonarr).

    v2.2 format has keys like "missing_cursor" directly under radarr/sonarr.
    v2.3 format has instance names (e.g., "Default") under radarr/sonarr.

    Only checks radarr/sonarr — lidarr is new in v2.3 and never had flat state.
    """
    for section in ("radarr", "sonarr"):
        section_data = data.get(section, {})
        if isinstance(section_data, dict) and "missing_cursor" in section_data:
            return True
    return False


def _migrate_v22_state(data: dict) -> dict:
    """Transform v2.2 flat state to v2.3 per-instance format.

    Wraps each flat AppState into {"Default": AppState} to match
    the Phase 33 config migration naming convention.

    Only migrates radarr/sonarr — lidarr is new in v2.3 and never had flat state.
    """
    result = dict(data)
    for section in ("radarr", "sonarr"):
        section_data = result.get(section, {})
        if isinstance(section_data, dict) and "missing_cursor" in section_data:
            result[section] = {"Default": section_data}
    return result


def _merge_defaults(loaded: dict) -> TriggarrState:
    """Merge loaded state over defaults so missing keys get default values.

    Performs a two-level-deep merge: iterates instance names within each
    app key, and merges each instance's AppState against _default_instance_state().
    """
    defaults = _default_state()

    for app_key in APP_TYPES:
        loaded_section = loaded.get(app_key, {})
        if isinstance(loaded_section, dict):
            merged_section: dict[str, AppState] = {}
            for instance_name, instance_data in loaded_section.items():
                if isinstance(instance_data, dict):
                    merged = {**_default_instance_state(), **instance_data}
                    # HIGH-1: strip legacy cursor keys that pre-upgrade state.json may carry.
                    # {**defaults, **instance_data} preserves unknown keys; without this pop
                    # save_state would write them back indefinitely.
                    for legacy_key in ("missing_cursor", "cutoff_cursor"):
                        merged.pop(legacy_key, None)
                    # Phase 78 (R-05): normalize a tampered/wrong-shape last_cycle or
                    # last_successful_search on load rather than trusting disk contents.
                    if merged.get("last_cycle") is not None and not isinstance(merged["last_cycle"], dict):
                        merged["last_cycle"] = None
                    if merged.get("last_successful_search") is not None and not isinstance(
                        merged["last_successful_search"], str
                    ):
                        merged["last_successful_search"] = None
                    merged_section[instance_name] = merged
                else:
                    merged_section[instance_name] = _default_instance_state()
            defaults[app_key] = merged_section

    if "search_log" in loaded and isinstance(loaded["search_log"], list):
        defaults["search_log"] = loaded["search_log"]

    return defaults


def _describe_json_kind(data: object) -> str:
    """Describe a parsed JSON value's kind in plain words, for warnings (D-10).

    Never includes the value itself -- only its type.
    """
    if isinstance(data, bool):
        return "a true/false value"
    if isinstance(data, (int, float)):
        return "a number"
    if isinstance(data, str):
        return "a string"
    if isinstance(data, list):
        return "a list"
    if data is None:
        return "null"
    return "an unexpected value"


def _recover_from_bad_state_file(state_path: Path, found: str) -> TriggarrState:
    """Reset to default state after a broken state file, logging one D-10 warning.

    Shared by the broken-content cases (D-09): a non-object JSON root, and content
    the JSON parser rejects (syntax errors, bytes that are not UTF-8, an overlong
    number, or nesting too deep to parse). Never reads or logs the file's
    contents -- only the path and a description of what was found.

    Before resetting, sets the bad file aside as a single diagnostic copy next
    to the original (D-08): copies to a temp file in the same directory via
    shutil.copy2 (preserves mode bits, so the copy is never wider than the
    source), then os.replace onto one fixed name, overwriting any previous
    copy rather than accumulating. If any step fails, the failure is logged
    and recovery continues regardless -- the copy step must never block
    startup (D-11).
    """
    set_aside = state_path.with_name(state_path.name + ".corrupt")
    copy_succeeded = False
    tmp: str | None = None
    try:
        fd, tmp = tempfile.mkstemp(dir=state_path.parent, prefix=state_path.name + ".corrupt.", suffix=".tmp")
        os.close(fd)
        shutil.copy2(state_path, tmp)
        os.replace(tmp, set_aside)
        tmp = None
        copy_succeeded = True
    except OSError as exc:
        logger.warning(
            "Could not set aside the bad state file {path}: {exc}",
            path=state_path,
            exc=f"{type(exc).__name__}: {exc}",
        )
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            except OSError as cleanup_exc:
                logger.warning(
                    "Could not clean up temp file {tmp} after set-aside failure: {exc}",
                    tmp=tmp,
                    exc=cleanup_exc,
                )

    extra = f" A copy was kept at {set_aside} for diagnosis." if copy_succeeded else ""
    logger.warning(
        "State file {path} held {found} where a JSON object was expected; queue progress "
        "and last-run times were reset to defaults (search history is unaffected).{extra}",
        path=state_path,
        found=found,
        extra=extra,
    )
    return _default_state()


def _start_with_defaults_for_unreadable_state_file(state_path: Path, exc: OSError) -> TriggarrState:
    """Return default state when the state file could not be opened or read.

    Distinct from _recover_from_bad_state_file: nothing is known about the
    file's content here (it may be intact), so the warning names the access
    failure instead of describing bad content, and no set-aside copy is
    attempted -- the copy would need the same read that just failed. Startup
    behavior is unchanged: Triggarr continues with defaults and never crashes.
    The message carries only the path and the system reason, never contents.
    """
    logger.warning(
        "State file {path} could not be opened or read ({reason}); starting with default "
        "queue progress and last-run times (search history is unaffected). The file was "
        "left as it is and no copy was made; the next state save will try to replace it.",
        path=state_path,
        reason=f"{type(exc).__name__}: {exc}",
    )
    return _default_state()


def load_state(state_path: Path | None = None) -> TriggarrState:
    """Load state from a JSON file.

    If the file does not exist, returns a default empty state.
    Automatically migrates v2.2 flat format to v2.3 nested format.

    Args:
        state_path: Path to the state JSON file. When omitted, derived from
            the current TRIGGARR_CONFIG_DIR value.

    Returns:
        Parsed state dictionary.
    """
    resolved_state_path = state_path or get_state_path()
    if not resolved_state_path.exists():
        return _default_state()

    try:
        with open(resolved_state_path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        # type(exc).__name__ + str(exc) names why parsing failed (parser reason and
        # position) without ever touching exc.doc, which holds the raw file contents
        # and must never be logged.
        return _recover_from_bad_state_file(
            resolved_state_path, f"content that could not be read as JSON ({type(exc).__name__}: {exc})"
        )
    except (ValueError, RecursionError) as exc:
        # Other content the parser rejects -- bytes that are not UTF-8
        # (UnicodeDecodeError), a number longer than Python's int-conversion limit
        # (plain ValueError), or nesting deeper than the parser can recurse -- is bad
        # content just like a JSON syntax error. Only the exception type is logged:
        # these messages can quote bytes or digits from the file.
        return _recover_from_bad_state_file(
            resolved_state_path, f"content that could not be read as JSON ({type(exc).__name__})"
        )
    except OSError as exc:
        return _start_with_defaults_for_unreadable_state_file(resolved_state_path, exc)

    if not isinstance(data, dict):
        return _recover_from_bad_state_file(resolved_state_path, _describe_json_kind(data))

    if _is_v22_state_format(data):
        logger.info("Migrating v2.2 state to v2.3 per-instance format")
        data = _migrate_v22_state(data)

    return _merge_defaults(data)


def save_state(state: TriggarrState, state_path: Path | None = None) -> None:
    """Atomically write state to disk.

    Uses write-to-temp-file then ``os.replace()`` to ensure the state
    file is never left in a partially written state. This prevents
    corruption if the process crashes mid-write.

    Args:
        state: State dictionary to persist.
        state_path: Destination path for the state file. When omitted, derived
            from the current TRIGGARR_CONFIG_DIR value.
    """
    resolved_state_path = state_path or get_state_path()
    parent = resolved_state_path.parent
    parent.mkdir(parents=True, exist_ok=True)

    dir_fd = None
    renamed = False
    fd, tmp_path = tempfile.mkstemp(dir=parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, resolved_state_path)
        renamed = True
        # fsync the directory to ensure rename is durable (matches config.py)
        dir_fd = os.open(parent, os.O_RDONLY)
        os.fsync(dir_fd)
    except OSError as exc:
        if renamed:
            logger.warning(
                "State written but directory fsync failed: {path} - {exc}",
                path=resolved_state_path,
                exc=exc,
            )
            return
        logger.error(
            "State write failed: {path} - {exc}",
            path=resolved_state_path,
            exc=exc,
        )
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        except OSError as cleanup_exc:
            logger.error(
                "Failed to clean up temp file {tmp} during state write: {exc}",
                tmp=tmp_path,
                exc=cleanup_exc,
            )
        raise
    except Exception as exc:
        logger.error(
            "State write failed (unexpected error): {path} - {exc}",
            path=resolved_state_path,
            exc=exc,
        )
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        except OSError as cleanup_exc:
            logger.error(
                "Failed to clean up temp file {tmp} during state write: {exc}",
                tmp=tmp_path,
                exc=cleanup_exc,
            )
        raise
    finally:
        if dir_fd is not None:
            os.close(dir_fd)


def cleanup_orphaned_instances(state: TriggarrState, settings: Settings) -> TriggarrState:
    """Remove state entries for instances not in current config.

    Compares instance names in state against configured instance names
    in settings, removing any that are no longer configured.

    Returns a new dict -- the input state is not mutated.

    Args:
        state: Current application state.
        settings: Current application settings.

    Returns:
        New state dict with orphaned instance entries removed.
    """
    result = dict(state)
    for app_type in APP_TYPES:
        configured_names = set(getattr(settings, app_type, {}).keys())
        current = result.get(app_type, {})
        result[app_type] = {k: v for k, v in current.items() if k in configured_names}
    return result
