# Phase 91: Search-Command Delivery Confidence - Research

**Researched:** 2026-11-29
**Domain:** httpx delivery semantics, History/outcome lifecycle, cycle grading (Python 3.11, FastAPI, aiosqlite, Jinja)
**Confidence:** HIGH (all code claims read from the repo and the installed httpx 0.28.1 / httpcore 1.0.9 source in `.venv`)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Carried forward**
- **D-00a:** No new runtime dependency. Each fix lands with a regression test that fails on the unfixed code.
- **D-00b:** (DELIV-04, owner 2026-11-15) Unconfirmed commands never grade a cycle Failed and never add to the consecutive-failure counter (`search_failures`, read via `_evaluate_cycle_outcome` in `search/scheduler.py`). A cycle containing any unconfirmed command grades Partial at worst, including a cycle where every dispatched command was unconfirmed (zero accepted, zero failed). Under today's `grade_cycle` formula an all-unconfirmed cycle would fall into the Failed branch if fed through `incomplete`; the grading must be built so it cannot.
- **D-00c:** Transport retry rule (DELIV-01/02): a search command whose request provably never left Triggarr (connection could not be established, e.g. `ConnectError`/`ConnectTimeout`, and pool-acquire timeouts if the planner confirms they are pre-send) keeps its retry. A command that may have reached the app (read/write timeout, connection dropped after sending, protocol error mid-exchange) is never resent and is recorded unconfirmed. If the safe retry itself then hits a may-have-reached-the-app error, that is unconfirmed too. GET requests keep their existing retry unchanged.
- **D-00d:** The retry/unconfirmed decision is made from the original exception object, never from the sanitized `_sanitize_exc` string. The sanitized string stays the only thing logged or stored.
- **D-00e:** (DELIV-06) Queue ordering already counts an unconfirmed item as attempted: `prioritize_batch` marks every batched item in the searched-log at dispatch time, regardless of outcome. No behavior change; the phase adds a test pinning that an unconfirmed item is not re-searched ahead of never-tried items.
- **D-00f:** Out of scope: FUT-14 (confirm via `GET /command/{id}`), and any automatic resend of an unconfirmed command on a later cycle.

**Error replies**
- **D-01:** Rejected (HTTP 4xx): the search command fails immediately with no retry. (Today every error is retried once.)
- **D-02:** Gateway errors (HTTP 502 and 504): no retry; recorded as unconfirmed, because a proxy may already have forwarded the command.
- **D-03:** Other server errors (HTTP 500, 503 and any other 5xx not in D-02): keep the single retry; if the retry also errors, the command fails. If the retry instead hits a may-have-reached-the-app transport error or a 502/504, it is unconfirmed (D-00c/D-02).
- **D-04:** D-01..D-03 apply to search-command POSTs only. GET retry behavior is unchanged.

**Grab tracking of unconfirmed searches**
- **D-05:** An unconfirmed search gets a History row that is watched for a download during the normal tracking window, exactly like an accepted search (same item matching, same window, all three apps).
- **D-06:** If a download is detected in the window, the row resolves to the normal `grabbed` outcome (green badge). Partial-episode handling for Sonarr follows the same rules as an accepted search.
- **D-07:** If the window expires with no download, the row resolves to a final `unconfirmed` state, never `unresolved`.
- **D-08:** Stats: an unconfirmed search that resolves to grabbed counts in grab-rate and effectiveness figures in both numerator and denominator. An unconfirmed search that never resolves to a grab (still watching, or expired unconfirmed) is excluded from both, the same way Legacy and "Instance removed" rows are excluded today.

**Card wording**
- **D-09:** The card's cycle line appends the unconfirmed count only when it is above zero: `Partial · 3 accepted, 0 failed, 2 unconfirmed · 5m ago`. With zero unconfirmed the line is exactly as today.
- **D-10:** The card's detail expander lists unconfirmed commands as a reason line in the existing style: `Search command to {App} unconfirmed ({sanitized reason})` with the usual `×N` grouping. The expander's summary label must not call these "failure reasons" when the only reasons are unconfirmed ones (e.g. "Show 1 detail", matching the existing unevaluated-only wording logic in `cycle_grade.html`).

**History wording**
- **D-11:** Badge text `unconfirmed`, amber (`bg-amber-500/20 text-amber-400`), shown both while the row is being watched and after the window expires without a grab.
- **D-12:** Tooltip while watching (exact text): "Triggarr couldn't confirm this search was accepted; still watching for a download."
- **D-13:** Tooltip after expiry (exact text): "Triggarr couldn't confirm this search was accepted. No download was detected during the watch period. It may or may not have run."
- **D-14:** The History outcome filter gets an "Unconfirmed" option alongside the existing outcomes. Unconfirmed must never be shown as Legacy, "Instance removed", failed, searched or unresolved.

**Side effects**
- **D-15:** `last_successful_search` moves only when at least one command in the cycle is confirmed accepted. An all-unconfirmed cycle still updates `last_run` and grades Partial.
- **D-16:** No escalation for repeated unconfirmed cycles: no connection-status change (`connected`/`unreachable_since` untouched), no unhealthy flag, no new counter. Each affected cycle logs one warning with its unconfirmed count (secrets redacted by the existing sink). Existing "couldn't reach" handling for real connection failures is unchanged.

**Documentation**
- **D-17:** (DELIV-07) The README states plainly: a duplicate search is made unlikely, not impossible; an unconfirmed command may or may not have run; Triggarr does not resend it and keeps watching for a download.

### Claude's Discretion
- Mechanism for the unconfirmed state (distinct pending value while watching + distinct terminal value, or one value plus existing resolution fields). Must go through the shared pending-outcome predicate consolidated in Phase 90 (unconfirmed-while-watching = pending everywhere; expired-unconfirmed = finished and prunable everywhere).
- Whether watched unconfirmed rows count toward the per-instance pending-row cap (`PendingCapExceeded`); expected yes. Persistence-failure handling for an unconfirmed row's history insert mirrors the accepted path.
- How the POST retry split is implemented, and how `PoolTimeout` is classified, with evidence.
- Where the unconfirmed count lives in `CycleTally` / `LastCycleRecord` / `cycle_view` (new additive field following the `unevaluated`/`malformed` precedent), including backward-compatible reading of older stored `last_cycle` records.
- Exact log wording for D-16 and per-command log lines; exact README section placement.
- Test structure.

### Deferred Ideas (OUT OF SCOPE)
- Streak warning for repeated unconfirmed cycles (backlog candidate).
- FUT-14: confirm an unconfirmed command via the app's command-status endpoint.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| DELIV-01 | Command that may have reached the app is not resent | Section "httpx exception classification" + "POST send path" |
| DELIV-02 | Command that provably never left is still retried; GET keeps retry | Same sections; GET path untouched |
| DELIV-03 | Unknown delivery recorded "unconfirmed" in cycle result and History | "Unconfirmed state in History", "CycleTally / grade / cycle_view" |
| DELIV-04 | Unconfirmed never grades Failed / never feeds failure counter; Partial at worst | "Grading" (grade_cycle redesign) |
| DELIV-05 | Instance card shows unconfirmed count | "Card" section (`cycle_view`, `cycle_grade.html`) |
| DELIV-06 | Unconfirmed item counts as attempted for ordering | "Queue ordering" (no code change, pin with test) |
| DELIV-07 | Docs state delivery limits | "README" section |
</phase_requirements>

## Summary

The bug site is exactly one function: `ArrClient._request_with_retry` in `triggarr/clients/base.py` (lines 64-99) retries every `httpx.HTTPStatusError` and `httpx.TransportError` once after 2s, for both GET and POST. All three apps send search commands through `ArrClient.post()` (radarr.py:63, sonarr.py:174, lidarr.py:95), and nothing else calls `post()`, so `post()` can be rewritten in place without touching GET. [VERIFIED: grep of `triggarr/clients`]

The cleanest design is an explicit, delivery-aware POST path in `base.py` that classifies the ORIGINAL exception (never the sanitized string) and raises a new `CommandDeliveryUnconfirmed` exception for the may-have-reached cases. `_search_and_record` in `engine.py` catches it before the generic failure handler, increments a new `CycleTally.unconfirmed` bucket, and inserts a History row with a new pending outcome `unconfirmed`. Tracking resolves that row to `grabbed`/`partial`/`partial_expired` exactly like a `searched` row, and to a new terminal `unconfirmed_expired` instead of `unresolved`. No DB migration is needed: `search_history.outcome` is a free-text column with no CHECK constraint. [VERIFIED: `_migrate_v1` adds `outcome TEXT`; no CHECK anywhere in db.py]

The riskiest parts are (1) grading, where the current `grade_cycle` would grade an all-unconfirmed cycle Failed, (2) the Sonarr tracking branch, which keys its first-partial detection on `current_outcome == "searched"` and would strand ownership of grabs for an `unconfirmed` row, and (3) several hardcoded outcome lists in db.py/templates (stats SQL, History filter, activity rail) that each need an explicit unconfirmed case.

**Primary recommendation:** Rewrite `ArrClient.post()` as the only delivery-aware path using an explicit allowlist `(ConnectError, ConnectTimeout, PoolTimeout)` for "never sent"; add `unconfirmed` to `PENDING_OUTCOMES` and `unconfirmed_expired` as the terminal value; add a required `unconfirmed` keyword to `grade_cycle` that returns Partial whenever any command was dispatched-but-unconfirmed and nothing was accepted.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Delivery classification + retry split | API client (`clients/base.py`) | — | Only layer that sees the original httpx exception |
| Unconfirmed accounting per command | Search engine (`search/engine.py`) | — | Single accepted/failed split point for all 3 apps |
| Cycle grading and persisted record | `search/outcome.py` + `state.py` | scheduler (reads grade) | Pure functions; scheduler already reads only `grade` |
| Pending/terminal outcome lifecycle | DB layer (`db.py`) + `tracking.py` | — | Shared predicate lives in db.py |
| Card + History + rail display | Jinja templates + `routes.py` view-models | — | `cycle_view` builds render dict |
| Delivery-limits documentation | README | — | D-17 |

## Standard Stack

No new packages. [VERIFIED: D-00a; `uv.lock`]

| Library | Version | Purpose |
|---------|---------|---------|
| httpx | 0.28.1 | HTTP client; exception hierarchy used for classification [VERIFIED: uv.lock, `.venv`] |
| httpcore | 1.0.9 | Transport under httpx; source read for pre-send evidence [VERIFIED: uv.lock] |
| pytest / pytest-asyncio (auto mode) | existing | Tests |

**Package Legitimacy Audit:** not applicable. This phase installs no external packages (slopcheck not run).

**Test HTTP mocking:** `httpx.MockTransport(handler)` swapped into `client._client = httpx.AsyncClient(transport=transport, base_url=...)`, with `patch("asyncio.sleep", new_callable=AsyncMock)` to skip the 2s wait (tests/test_clients.py:113-170). A MockTransport handler may simply `raise httpx.ReadTimeout("...")`/`httpx.ConnectError(...)`; that propagates out of `client.request` as-is. No respx/pytest-httpx is installed or needed. Engine tests use `AsyncMock` clients, e.g. `client.search_movies = AsyncMock(side_effect=httpx.ConnectError("instance down"))` (tests/test_search.py:4245).

## httpx exception classification (research question 1)

Evidence from installed source (`.venv/lib/python3.11/site-packages`):

| Exception | Source of raise | Request bytes sent? | Class |
|-----------|-----------------|---------------------|-------|
| `ConnectError` | httpcore anyio backend `connect_tcp`/`connect_unix_socket` maps `OSError`, `BrokenResourceError` to ConnectError; `start_tls` maps `ssl.SSLError`, `BrokenResourceError`, `EndOfStream` (`_backends/anyio.py:61-65,108-113,133-138`) | No. Raised in `AsyncHTTPConnection._connect` (`_async/connection.py:106-168`) before `handle_async_request` on the HTTP/1.1 layer | NEVER SENT (retry) |
| `ConnectTimeout` | same maps, `TimeoutError -> ConnectTimeout` | No | NEVER SENT (retry) |
| `PoolTimeout` | `AsyncPoolRequest.wait_for_connection(timeout=timeouts.get("pool"))` in `connection_pool.py:232`; anyio/trio `TimeoutError -> PoolTimeout` in `_synchronization.py:142-149`. Happens while the request is still queued with `connection is None` | No. The request has not been assigned a connection yet | NEVER SENT (retry) |
| `ReadTimeout` | `read` maps `TimeoutError` (`anyio.py:26-32`); raised while waiting for the response after the request was written | Yes, probably fully | MAY HAVE REACHED |
| `WriteTimeout`, `WriteError` | `write` maps (`anyio.py:43-48`); request may be partially written | Possibly | MAY HAVE REACHED |
| `ReadError` | read maps `BrokenResourceError/ClosedResourceError/EndOfStream` | Yes | MAY HAVE REACHED |
| `RemoteProtocolError` | h11 `RemoteProtocolError`; includes "Server disconnected without sending a response" (`http11.py:213-235`) | Yes, e.g. a stale keep-alive connection closed by the app/proxy | MAY HAVE REACHED |
| `CloseError`, `ProxyError`, other `TransportError` subclasses | various | Unknown | Treat as MAY HAVE REACHED (fail safe) |
| `UnsupportedProtocol` | `AsyncConnectionPool.handle_async_request` scheme check, first statements of the method (`_async/connection_pool.py:205-213`), before the request is queued or assigned a connection | No. No connection exists yet | NEVER SENT (retry once, then failed). Deterministic, so the retry cannot help, but it is harmless. See Open Question 2 (RESOLVED) |
| `LocalProtocolError` | client-side protocol violation; no single pre-send raise site | Unknown | Treat as MAY HAVE REACHED (fail safe). See Open Question 2 (RESOLVED) |

**Hierarchy caveat:** `ConnectTimeout` is a `TimeoutException`, NOT a `ConnectError` (httpx `_exceptions.py`: `ConnectTimeout(TimeoutException)`, `ConnectError(NetworkError)`), so the allowlist must name both, plus `PoolTimeout`. `ReadTimeout`/`WriteTimeout` are also `TimeoutException` siblings, so never classify with `isinstance(exc, httpx.TimeoutException)`. [VERIFIED: `.venv/.../httpx/_exceptions.py`]

**Answer to the PoolTimeout question:** PoolTimeout is pre-send. It is raised inside `wait_for_connection` before any connection is assigned to the request, so no bytes of that request were written. Include it in the retry allowlist. [VERIFIED: httpcore `connection_pool.py`, `_synchronization.py`]

**Use an allowlist, not a denylist.** Define once in `base.py`:

```python
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)
_UNCONFIRMED_STATUSES = frozenset({502, 504})
```
Any other `httpx.TransportError` on a command POST is "may have reached" (fail-safe toward not resending). Test the allowlist with a table-driven test over every httpx exception class.

**Do not use `httpx.AsyncHTTPTransport(retries=N)`.** It retries only `ConnectError`/`ConnectTimeout` inside httpcore (`connection.py:159`), with exponential backoff, and would also apply to GET (D-04 says GET unchanged). Existing tests replace `client._client` with a MockTransport client, so a transport-level retry cannot be unit tested through the repo's established pattern. It also does not cover PoolTimeout, and cannot implement D-01..D-03 status handling. The STACK.md suggestion is superseded for this reason. [VERIFIED: `_transports/default.py`, tests/test_clients.py pattern]

## POST send path (research question 2)

Recommended structure in `triggarr/clients/base.py`:

```python
class CommandDeliveryUnconfirmed(Exception):
    """A search command may or may not have reached the app. ``reason`` is already sanitized."""
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

def _classify_command_error(exc: httpx.HTTPError) -> str:
    """Return 'never_sent' | 'unconfirmed' | 'retryable_5xx' | 'rejected' from the ORIGINAL exception."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in _UNCONFIRMED_STATUSES:
            return "unconfirmed"
        if status >= 500:
            return "retryable_5xx"
        return "rejected"            # 4xx and (non-followed) 3xx: no retry (D-01)
    if isinstance(exc, _NEVER_SENT):
        return "never_sent"
    return "unconfirmed"             # every other TransportError: may have reached the app
```

`post()` flow (keep `asyncio.sleep(2)` so the existing `patch("asyncio.sleep")` test pattern works):

1. Attempt 1. Success returns. On `HTTPStatusError`/`TransportError`, classify:
   - `rejected` -> re-raise the original (engine records `failed`, reason `HTTP 4xx`). No sleep, no second request.
   - `unconfirmed` -> `raise CommandDeliveryUnconfirmed(_sanitize_exc(exc)) from exc`. No retry.
   - `never_sent` or `retryable_5xx` -> sleep 2, attempt 2.
2. Attempt 2 outcome classification differs by what attempt 1 was:
   - Any `unconfirmed` classification (including 502/504 status, or may-have-reached transport) -> raise `CommandDeliveryUnconfirmed`. D-00c/D-02/D-03: the retry itself could have landed.
   - Otherwise (`never_sent`, `retryable_5xx`, `rejected`) -> re-raise the original so the engine records `failed`. (After attempt 1 returned a 500, a never-sent attempt 2 is `failed` per D-03; after attempt 1 never-sent, attempt 2 never-sent is `failed`.)
3. Keep the existing "Retry failed" warning, using the sanitized string only.

Because `post()` has no other callers, either rewrite `post()` in place or add `post_command()` and delete `post()`. Recommend rewriting `post()` and updating its docstring to say it is the search-command path; this keeps the three client methods unchanged. `_request_with_retry` stays untouched for GET (D-04); `get()` and `post()` no longer share it.

**Pitfall: exception chaining.** `raise CommandDeliveryUnconfirmed(...) from exc` retains the original httpx exception, whose `str()` can contain the request URL. It is safe as long as nothing logs `exc.__cause__` or uses `logger.exception`; engine code only logs `exc.reason`. Alternatively use `from None`. Either is acceptable; add a test that the caplog/sink output contains no URL/API key for an unconfirmed command.

**Pitfall: redirect/3xx.** `raise_for_status()` raises on 3xx in httpx 0.28 (redirects are not followed by default). Classified `rejected`: fail immediately with `HTTP 3xx`. Matches today's sanitized output.

## Engine integration (research question 5)

`_search_and_record` (engine.py:510-599) is the single accept/fail split for Radarr, Sonarr, Lidarr. Add before the generic `except (httpx.HTTPError, ...)`:

```python
except CommandDeliveryUnconfirmed as unc:
    tally.record_unconfirmed(unc.reason)
    logger.warning("{app}: Search command for {name} unconfirmed: {reason}", app=app_label, name=item_name, reason=unc.reason)
    # insert History row outcome="unconfirmed" (same kwargs as accepted path),
    # with PendingCapExceeded -> record_persistence_failure, (aiosqlite.Error, OSError) -> record_persistence_failure
    return False
```

- `CommandDeliveryUnconfirmed` is NOT an `httpx.HTTPError`, so if the new `except` is forgotten it would propagate and abort the whole cycle. Add a test that a cycle with an unconfirmed command completes and still dispatches the remaining items.
- Return value stays "True only when accepted". Callers ignore it (the Sonarr comment at engine.py:1477 refers to the claim happening independent of it).
- The insert should share code with the accepted branch (factor a small helper taking `outcome` and `detail`) so the PendingCapExceeded and DB-error handling stay identical ("mirrors the accepted path"). Detail text suggestion: `"search command unconfirmed (<reason>)"`; it shows as the History name tooltip, so it must stay sanitized.
- `tally.accepted` is not incremented, so `_finalize_cycle`'s `tally.accepted >= 1` already satisfies D-15 (`last_successful_search` untouched, `last_run` still stamped). No change needed there, only a regression test.
- D-16 warning: add one cycle-level warning when `tally.unconfirmed > 0`. `_finalize_cycle(ist, tally, instance_config)` has no app label; either add an `app_label` keyword to it (all call sites are in engine.py; `_finish_both_inactive_unreachable` can pass it through) or log from each of the three cycle summary blocks (engine.py ~1226, ~1555, ~1840, where `{accepted} accepted, {failed} failed` is already logged; add `{unconfirmed} unconfirmed` there too). Recommend the `_finalize_cycle` approach so the warning is written once. Do not touch `ist["connected"]` / `_mark_unreachable` for unconfirmed commands (D-16).
- Per-command warning shows the item name, matching the existing "Failed to search {name}" style.

## CycleTally, grading, record, view (research question 4)

**Tally** (`search/outcome.py`): add `unconfirmed: int = 0`, `unconfirmed_reasons: dict[str, int]`, and `record_unconfirmed(reason)` mirroring `record_failed` (reason must be pre-sanitized).

**`grade_cycle`:** add required keyword `unconfirmed: int`. Required (not defaulted) follows the module's stated "no caller can forget" rule and the only production caller is `to_record`. Existing `tests/test_outcome.py` grade tests (about 10 calls) need the keyword added mechanically.

```python
incomplete = fetch_failed or unevaluated_active > 0 or malformed_skipped > 0
if accepted >= 1:
    return GRADE_SUCCESS if failed == 0 and unconfirmed == 0 and not incomplete else GRADE_PARTIAL
if unconfirmed >= 1:
    return GRADE_PARTIAL      # D-00b: dispatched but unconfirmed; Partial at worst, even when
                              # accepted == 0 and failed == 0 (the case that would otherwise fall to Failed)
if failed > 0 or incomplete or eligible_active > 0:
    return GRADE_FAILED
return GRADE_NOTHING_NEEDED
```

This is also consistent with the existing rule that "accepted >= 1 with failures" grades Partial: a dispatched command that was not a plain failure keeps the cycle out of Failed. Interpretation to flag (Open Question 1): a cycle with zero accepted, some failed AND some unconfirmed grades Partial under D-00b's literal "Partial at worst". The failed commands still appear in the card counts and reasons; only the failure-streak counter (which reads Failed only) does not advance.

Why this keeps the counter clean: `_evaluate_cycle_outcome` (scheduler.py:367-406) increments only on `GRADE_FAILED` and resets to 0 on every other grade, so Partial automatically resets the counter. No scheduler change is required (D-00b). Its Failed log line reads `record.get("failed")`; unaffected.

**`to_record`:** add `"unconfirmed": self.unconfirmed` and `"unconfirmed_reasons": [{"reason", "count"}...]` (sorted like `failure_reasons`). Additive keys; `LastCycleRecord` is `TypedDict(total=False)` and `_merge_defaults` in state.py does not whitelist keys, so old and new records both load. `tests/test_outcome.py::test_cycle_tally_to_record_exact_keys_and_json_serializable` pins the exact key set and must be updated. The unconfirmed count must NOT be filtered by `active_queues` (dispatch only happens for active queues anyway).

**`cycle_view` backward compatibility:** read with `_as_count(record.get("unconfirmed"))` (absent or tampered -> 0) and `record.get("unconfirmed_reasons")` guarded with the same `isinstance(list)`/`isinstance(dict)`/`isinstance(str)` pattern as `failure_reasons`. A pre-Phase-91 record renders exactly as today. Add to the returned dict: `"unconfirmed": int`. Add reason rows with `"kind": "unconfirmed"` and text `Search command to {app_label} unconfirmed ({reason})` through `_truncate`. Place them after the `failure` rows and before `unevaluated`. `has_detail` must also be true when `unconfirmed_rows > 0` and `len(reasons) > 0` (the Partial grade already makes it true; still include for tampered grade/record combinations).

**Template `cycle_grade.html` (D-09/D-10):**
- Cycle line: after `{{ accepted }} accepted, {{ failed }} failed` append `{% if app.last_cycle.unconfirmed > 0 %}, {{ app.last_cycle.unconfirmed }} unconfirmed{% endif %}`. Existing tests assert the literal `"Success · 5 accepted, 0 failed ·"`, which remains valid when the count is 0.
- Expander summary: the `ns` counting loop must count `unconfirmed` rows separately (currently the `else` branch counts them as `ns.other`, which would label them "failure reasons"). Extend `no_failure` so unconfirmed rows do not count toward `ns.other`, and add a `Show N detail(s)` summary branch for the case "only unconfirmed (and/or unevaluated) reasons, no failures, not fetch_failed, grade != failed". Keep the existing unevaluated-only and malformed-only branches working; cover mixed unconfirmed+unevaluated (both are "detail", not "failure reason"), and mixed unconfirmed+malformed (malformed-only branch requires `ns.unevaluated == 0` and equality of skip totals, so an unconfirmed row must fall to the generic "Show N detail(s)" branch, not the "skipped record" one).
- Test in `tests/test_app_cards.py` using `_last_cycle_record(...)` helper (line 463), adding `unconfirmed`/`unconfirmed_reasons`.

## Unconfirmed state in History (research question 3)

**Mechanism (recommended):** two new outcome values.

| Value | Meaning | Pending? |
|-------|---------|----------|
| `unconfirmed` | Command delivery unknown, row still watched for a download | YES: add to `PENDING_OUTCOMES` |
| `unconfirmed_expired` | Window expired, no download seen | NO: finished, prunable |

Precedent: the existing `partial` (pending) / `partial_expired` (terminal) pair.

**The shared predicate (Phase 90), `triggarr/db.py:820-829`:**
```python
PENDING_OUTCOMES = ("searched", "partial")   # -> ("searched", "partial", "unconfirmed")
_PENDING_SQL / _NOT_PENDING_SQL are derived from it
```
Because everything is derived from this tuple, adding `"unconfirmed"` automatically makes it: selected by `get_trackable_entries`; excluded from pruning (both DELETE statements); counted by the pending cap query; swept by `close_out_removed_instance_searches` and `close_out_orphaned_pending_searches` (becoming `instance_removed`); and part of `_LEGACY_PENDING_SQL` (Sonarr, `id <= cutover` only, so new rows are never Legacy). `unconfirmed_expired` is automatically "not pending", so the resolved-row prune trims it with the `max_rows` budget. `tests/test_db.py:3220-3226` pins `PENDING_OUTCOMES == ("searched", "partial")` and the literal SQL strings; update those assertions.

**Pending cap:** `insert_search_entry` guards with `if outcome == "searched":` (db.py:920). Change to `if outcome in PENDING_OUTCOMES:` (shared predicate, avoids an eighth literal) so a watched unconfirmed row is bounded like an accepted one. `PendingCapExceeded` then reaches the engine's unconfirmed branch, which records a persistence failure (same as accepted path). Update the docstring (lines 865-890).

**Closing out a removed instance:** an `unconfirmed` row becomes `instance_removed` with the plain note (only `partial` keeps its detail, `_CLOSE_OUT_DETAIL_SQL`). The unconfirmed marker is lost on that row; acceptable because `instance_removed` is also excluded from stats and never checked again. Optional: pin with a test.

**Stats (D-08), `get_dashboard_stats` db.py:1813-1925:** the effectiveness query counts `total_count = outcome != 'failed'` (so pending `searched` rows are in the denominator today) and `grabbed_count` for `grabbed/partial/partial_expired`. Add exclusion `AND outcome NOT IN ('unconfirmed','unconfirmed_expired')` next to the existing `AND outcome != '{OUTCOME_INSTANCE_REMOVED}'` in BOTH the effectiveness query (line ~1825) and the `rate_includes_historical` EXISTS query (line ~1906). A row that resolved to `grabbed`, `partial` or `partial_expired` already has its new outcome, so it counts normally in numerator and denominator with no further change (D-06/D-08). Define `UNCONFIRMED_OUTCOMES = ("unconfirmed", "unconfirmed_expired")` plus a derived SQL fragment constant beside `OUTCOME_INSTANCE_REMOVED`. The time-to-grab query uses `outcome = 'grabbed'` and is unaffected. Lifetime stats counters are written only by `update_outcome_and_stats` increments and unaffected by the unconfirmed-expired transition (`stat_increments=None`).

**History filter parsing:** `get_search_history` (db.py:1112-1119) expands `partial` to include `partial_expired`. Add the same for `unconfirmed` -> also `unconfirmed_expired`. `routes.py:partial_history_results` just splits the comma list and passes it through; no validation to change. Template filter list (`history_results.html:82`) add `'unconfirmed'` to the `o_val` list with amber active styling (`bg-amber-500/20 text-amber-400`) in the active-style chain (line ~92). Existing options render the raw lowercase value; D-14 says an "Unconfirmed" option; either keep raw `unconfirmed` for consistency with `searched/grabbed/...` or render a capitalized label like `Instance removed` does. Planner choice; recommend matching the existing lowercase chips unless the owner wants capitalization.

**Badge (`history_results.html:144-160`):** add before the `else` fallthrough:
- class: `{% elif entry.outcome in ('unconfirmed', 'unconfirmed_expired') %}bg-amber-500/20 text-amber-400`
- title: `unconfirmed` -> D-12 text; `unconfirmed_expired` -> D-13 text (exact strings from CONTEXT).
- text: the current expression `{{ 'partial' if entry.outcome == 'partial_expired' else ... }}` must also map `unconfirmed_expired` to `unconfirmed` (otherwise the raw word `unconfirmed_expired` is rendered). The Legacy and Instance-removed branches stay first, so an unconfirmed row can never display as those (D-14). The tooltip strings contain an apostrophe inside a double-quoted attribute, which is fine.

**Activity rail (`partials/activity_rail.html`)** is not named in CONTEXT but renders the same outcomes: unknown outcomes fall to the gray `else` pill showing the raw `entry.outcome` text, so `unconfirmed_expired` would appear verbatim. Add amber dot/pill branches for both values, printing `unconfirmed`. `get_recent_searches` returns the raw outcome. Add a rendering test (tests/test_activity_rail.py).

## Tracking (research question 3, `triggarr/tracking.py`)

All three apps funnel through `_determine_outcome` (line 810). Smallest-change approach:

```python
def _determine_outcome(*, current_outcome, ...):
    watched_unconfirmed = current_outcome == "unconfirmed"
    # Treat an unconfirmed row as a 'searched' row for all per-app logic
    effective_current = "searched" if watched_unconfirmed else current_outcome
    outcome, detail, stats = <app function using effective_current>
    if watched_unconfirmed and outcome == "unresolved":
        return "unconfirmed_expired", "no download detected within tracking window; search command unconfirmed", None
    return outcome, detail, stats
```

Why the `effective_current` rewrite is mandatory: `_sonarr_outcome` detects the first partial grab with `if current_outcome == "searched":` (tracking.py:894). With `current_outcome == "unconfirmed"` that branch would be skipped and fall to "Already partial, not yet expired -- no-op", so a partially grabbed unconfirmed Sonarr season would never transition to `partial`, and the non-terminal ownership write in `_run_sonarr_tracking_check` (guarded by `entry["outcome"] == "partial"`, line 752) would never fire, leaving grabs unclaimed and re-creditable by another search. With the rewrite, the row moves to `partial` (a download proves it ran), then `partial_expired` or `grabbed` per the normal rules (D-06).

Both existing paths (Radarr/Lidarr in `run_tracking_check`, Sonarr in `_run_sonarr_tracking_check`) call `_determine_outcome` with `entry["outcome"]`, and `get_trackable_entries` hands the outcome through (db.py:1240), so the fix is one function. The Radarr/Lidarr `unresolved`-on-expiry returns become `unconfirmed_expired` through the same wrapper, and the Sonarr "expected == 0" and "no grabs at all" expiry returns are both `"unresolved"`, so the wrapper covers them. `partial_expired` (some grabs) is not remapped.

Other tracking edits:
- `counts` dict in `run_tracking_check` (line 102): add `"unconfirmed_expired": 0` and update the docstring. `counts[outcome] = counts.get(outcome, 0) + 1` already handles new keys.
- `scheduler.py:287-304`: the "resolved" sum and log line enumerate keys. Use `tracking_result.get("unconfirmed_expired", 0)` (tests mock `run_tracking_check` with dicts that lack the key, e.g. tests/test_scheduler.py:258, 629).
- `update_outcome_and_stats` (db.py:1276) has no guard on previous outcome; it writes `outcome`, `detail`, `resolved_at`. `resolved_at` is set for `unconfirmed_expired`, harmless.
- Unconfirmed-expired is terminal: `get_trackable_entries` no longer selects it, so no double-processing.
- Tests: extend tests/test_tracking.py, which already has `test_radarr_unresolved_window_expired` (166), Sonarr partial tests (246-380) and `test_lidarr_unresolved_window_expired` (1244). Parametrize on the starting outcome to prove `unconfirmed` behaves like `searched` for grabbed/partial/partial_expired and diverges only at zero-grab expiry.

## Queue ordering (DELIV-06)

`prioritize_batch` is invoked before dispatch and the cycle sets `ist["missing_searched"] = new_log` after the loop regardless of per-item outcome (engine.py:1161-1190; Sonarr also claims season keys at attempt time, line ~1477). An unconfirmed command is therefore already "attempted". No production change. Add a cycle-level test: Radarr cycle with item A search raising `ReadTimeout`; next cycle `prioritize_batch` input shows never-searched items B, C chosen ahead of A (test pattern: tests/test_search.py `test_prioritize_batch_*` at lines 82-176 and `test_run_sonarr_cycle_dedup_missing_failure_still_claims` at 1309).

## README (DELIV-07, D-17)

README sections: "How It Works" (line 53), "Features" (39), "Security Model" (225). Recommend a short subsection directly after "How It Works" titled "Search delivery limits" (own heading so it is easy to find). Content must say plainly: Triggarr does not resend a search command if it cannot tell whether the app received it; a duplicate search is made unlikely, not impossible; an unconfirmed command may or may not have run; Triggarr keeps watching for a download and shows the item as "unconfirmed" in History and a count on the instance card. Existing docs tests (`tests/test_docs_accuracy.py`) use `_normalized(_read(README))` substring assertions; add one test asserting the key phrases ("unlikely", "not impossible", "may or may not have run"). CLAUDE.md: no docs-only PRs; the README change rides in the phase PR. Check `tests/test_changelog.py` conventions before adding any CHANGELOG entry (CHANGELOG is version-headed; an entry may only belong to the release step).

## Architecture Patterns

```
search cycle (engine.run_*_cycle)
  -> prioritize_batch (marks item attempted, always)
  -> _search_and_record(command)
       -> client.search_*()  -> ArrClient.post()   [delivery-aware, 1 retry only if safe]
            ok                        -> tally.accepted, row outcome 'searched'
            HTTP 4xx / 5xx-retry-fail -> tally.failed,   row outcome 'failed'
            CommandDeliveryUnconfirmed-> tally.unconfirmed, row outcome 'unconfirmed' (pending)
  -> _finalize_cycle: grade_cycle(accepted, failed, unconfirmed, ...), last_run always,
        last_successful_search only if accepted>=1, one WARNING if unconfirmed>0
  -> scheduler._evaluate_cycle_outcome: counter++ only on grade == failed
tracking check (per instance, each interval)
  pending rows ('searched','partial','unconfirmed') -> grabbed | partial | partial_expired
        | unresolved (searched)  | unconfirmed_expired (was unconfirmed)
```

### Anti-Patterns to Avoid
- Classifying from `_sanitize_exc` output: it collapses ConnectTimeout/ReadTimeout/PoolTimeout all to "request timeout" (D-00d).
- `isinstance(exc, httpx.TimeoutException)` as a "retry" test: includes ReadTimeout/WriteTimeout.
- Adding yet another literal outcome list to db.py: derive from `PENDING_OUTCOMES`.
- Feeding `unconfirmed` into `fetch_failed`/`incomplete` in grading.
- Writing `ist["connected"] = False` or calling `_mark_unreachable` for unconfirmed commands.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Connect-only retry | A custom socket-level probe | Explicit allowlist on the caught httpx exception | httpx already tells you which phase failed |
| Pending-state SQL | New outcome string literals | `PENDING_OUTCOMES` / `_PENDING_SQL` | Phase 90 consolidated this; a seventh copy was explicitly warned against (MAINTENANCE.md) |
| Backward-compatible record reads | New schema/version field | `_as_count` + `isinstance` guards in `cycle_view` | Existing precedent (`malformed_by_queue`) |
| HTTP mocking | respx / pytest-httpx | `httpx.MockTransport` | Already used 20+ times; no new dependency |

## Common Pitfalls

1. **All-unconfirmed cycle graded Failed.** Zero accepted, zero failed falls to `eligible_active > 0` Failed branch, and would increment the failure counter. Handled by the `unconfirmed >= 1 -> PARTIAL` branch before the Failed branch. Test: `grade_cycle(accepted=0, failed=0, unconfirmed=3, malformed_skipped=0, unevaluated_active=0, fetch_failed=False, eligible_active=5) == "partial"`, plus an end-to-end cycle test and a scheduler test that the counter stays 0 after an all-unconfirmed cycle.
2. **Sonarr partial ownership stranded** for `unconfirmed` rows (see Tracking). Test with Sonarr unconfirmed row + partial grabs.
3. **Raw outcome string leaks into UI** (`unconfirmed_expired` in badge, rail, or filter). Test each surface.
4. **Stats denominator drift.** Pending `searched` rows are in today's denominator; unconfirmed rows must be excluded explicitly or they dilute the grab rate. Test a mixed DB: grabbed + unconfirmed (watching) + unconfirmed_expired + unconfirmed->grabbed.
5. **Exception forgotten at the engine boundary** propagates and aborts the cycle (not an `httpx.HTTPError`).
6. **Stale keep-alive connections** produce `RemoteProtocolError`/`WriteError` on a reused idle connection; these are now unconfirmed (never resent) rather than silently retried. This is by design under D-00c but may raise the unconfirmed rate for apps behind aggressive proxy idle timeouts. [ASSUMED: real-world frequency not measured]
7. **Existing tests assert old behavior.** `test_request_with_retry_*` use `_request_with_retry` directly for GET (unchanged). Any test that drove a POST error through retry (grep before editing) must be updated. Scheduler tests mock `run_tracking_check` results lacking the new key.
8. **Pending-row cap literal.** `if outcome == "searched"` must change or watched unconfirmed rows bypass the cap.

## Code Examples

Table-driven classification test (pattern from tests/test_clients.py):

```python
@pytest.mark.parametrize("exc", [httpx.ConnectError("x"), httpx.ConnectTimeout("x"), httpx.PoolTimeout("x")])
async def test_post_retries_when_request_never_left(exc):
    calls = 0
    def handler(request):
        nonlocal calls; calls += 1
        if calls == 1: raise exc
        return httpx.Response(200, json={"ok": True})
    client = _ConcreteClient(base_url="http://test", api_key=SecretStr("key")); client._app_name = "Test"
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    with patch("asyncio.sleep", new_callable=AsyncMock):
        resp = await client.post("/api/v3/command", {"name": "MoviesSearch"})
    assert calls == 2 and resp.status_code == 200
```
(and the inverse: `ReadTimeout`, `WriteTimeout`, `ReadError`, `WriteError`, `RemoteProtocolError`, status 502/504 -> `pytest.raises(CommandDeliveryUnconfirmed)` with `calls == 1`; 4xx -> `HTTPStatusError`, `calls == 1`; 500 then 200 -> success `calls == 2`; 500 then 500 -> `HTTPStatusError`; 500 then `ReadTimeout` -> unconfirmed; ConnectError then ReadTimeout -> unconfirmed; ConnectError then 503 -> `HTTPStatusError` failed. GET: `ReadTimeout` then 200 still retried.)

## State of the Art

| Old | Current | Impact |
|-----|---------|--------|
| One shared retry for GET and POST | Delivery-aware POST, unchanged GET | Duplicate search commands no longer sent after read/write timeouts |
| Two cycle buckets (accepted/failed) | Three (plus unconfirmed) | Honest cycle grading |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Real-world rate of stale-keepalive `RemoteProtocolError` on command POSTs is low enough that treating it as unconfirmed (not retry) is acceptable | Pitfall 6 | More unconfirmed rows than expected for users behind proxies with short idle timeouts; owner already chose fail-safe in D-00c |
| A2 | "Partial at worst" (D-00b) is intended to also cover a cycle with failed AND unconfirmed commands and zero accepted | Grading | If owner wants Failed when failures exist alongside unconfirmed, the middle branch must be `unconfirmed >= 1 and failed == 0` |

## Open Questions (RESOLVED)

All four questions are settled. Plans implement the resolutions below as fixed rules; nothing here is left for an executor to decide.

1. **Mixed failed + unconfirmed, zero accepted.** What we know: D-00b says a cycle containing any unconfirmed command grades Partial at worst. What was unclear: whether real failures in the same cycle should still be allowed to grade it Failed. Failure reasons still show on the card.
   **RESOLVED:** grades Partial. A cycle with failed and unconfirmed commands and zero accepted grades Partial, never Failed, and does not add to the consecutive-failure counter (D-00b, owner guidance 2026-11-15: any unconfirmed command means Partial at worst). This also settles assumption A2. Implemented in plan 91-01 Task 1.
2. **Non-connect "never sent" errors** (`UnsupportedProtocol`, `LocalProtocolError`). Both look like the request was not sent, and a retry cannot help.
   **RESOLVED:** `UnsupportedProtocol` IS in the never-sent allowlist; `LocalProtocolError` is NOT (it stays in the fail-safe "may have reached" bucket and is recorded unconfirmed). The allowlist is fixed as `(httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)`. Evidence, read from the installed source (httpx 0.28.1, httpcore 1.0.9) on 2026-11-29: `httpcore/_async/connection_pool.py` lines 205-213 raise `UnsupportedProtocol` as the first statements of `AsyncConnectionPool.handle_async_request`, when the URL scheme is empty or not one of http/https/ws/wss. That is before the request is wrapped and queued (`AsyncPoolRequest(request)`, lines ~219-221), before `wait_for_connection` (line ~232) and before `connection.handle_async_request` (line ~236), so no connection exists and no request bytes can have been written. It is raised nowhere else in httpcore or httpx; `httpx/_transports/default.py:88` maps it to `httpx.UnsupportedProtocol`, a direct `TransportError` subclass (`httpx/_exceptions.py:208`). Consequence: it gets the single never-sent retry and then counts as a plain failure, which is the honest label (the command provably did not run) and costs one harmless 2 s wait on a case config validation already prevents. `LocalProtocolError` has no such single pre-send raise site (h11 can raise it while a request is being written), so it keeps the fail-safe treatment. Implemented in plan 91-05 Task 1 with no executor-side conditional.
3. **Proxy/CDN 5xx other than 502/504** (for example Cloudflare 520-524, which can mean the origin timed out after connecting, or 408/499).
   **RESOLVED:** no change to the locked rules. 520-524 are 5xx codes outside D-02, so they retry once under D-03 and fail if the retry also errors; the README names this as a known limit (plan 91-07 Task 2, threat T-91-24). 408 and 499 are 4xx, so they fail immediately with no retry (D-01). Pinned by `test_classify_command_error_status_codes` in plan 91-05 Task 1.
4. **History filter label capitalization** ("Unconfirmed" vs `unconfirmed` chip).
   **RESOLVED:** the visible filter label is "Unconfirmed" (capital U), as D-14 words it. This overrides the earlier default of matching the lowercase chips. The query value stays `outcome=unconfirmed` and the D-11 badge text stays lowercase `unconfirmed`. Implemented in plan 91-06 Task 2.

## Environment Availability

Step 2.6: SKIPPED (no external dependencies; code/template/docs changes only). Python 3.11 venv present with httpx 0.28.1 / httpcore 1.0.9.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9 + pytest-asyncio (`asyncio_mode = "auto"`) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` |
| Quick run command | `uv run pytest tests/test_clients.py tests/test_outcome.py tests/test_tracking.py -x -q` |
| Full suite command | `uv run pytest tests/ -x -q` (plus `uv run ruff check triggarr/ tests/`) |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DELIV-01 | POST with ReadTimeout/WriteTimeout/ReadError/WriteError/RemoteProtocolError/502/504 is sent exactly once and raises `CommandDeliveryUnconfirmed` (table-driven; fails on old code because old code retries) | unit | `uv run pytest tests/test_clients.py -k "post and unconfirmed" -x` | extend (new tests) |
| DELIV-01 | 4xx fails with no retry; 5xx other than 502/504 retries once; retry hitting maybe-delivered -> unconfirmed | unit | `uv run pytest tests/test_clients.py -k "post" -x` | extend |
| DELIV-02 | ConnectError/ConnectTimeout/PoolTimeout POST retried once; GET (any TransportError/5xx) still retried | unit | `uv run pytest tests/test_clients.py -k "retry" -x` | extend |
| DELIV-02 | Allowlist exhaustiveness over httpx exception classes | unit | `uv run pytest tests/test_clients.py -k "classif" -x` | extend |
| DELIV-03 | Engine records unconfirmed (tally + History row outcome `unconfirmed`) for Radarr, Sonarr, Lidarr; cycle continues; PendingCapExceeded/DB error -> persistence_failed | integration | `uv run pytest tests/test_search.py -k unconfirmed -x` | extend |
| DELIV-03 | Tracking: unconfirmed -> grabbed / partial / partial_expired like searched; zero-grab expiry -> `unconfirmed_expired` (Radarr, Lidarr, Sonarr incl. expected==0); never `unresolved` | integration | `uv run pytest tests/test_tracking.py -k unconfirmed -x` | extend |
| DELIV-03 | DB: `unconfirmed` pending (trackable, cap, never pruned, close-out), `unconfirmed_expired` finished and prunable; stats exclusion/inclusion; filter expansion | unit | `uv run pytest tests/test_db.py -k "unconfirmed or pending" -x` | extend (update pinned `PENDING_OUTCOMES` test at 3220) |
| DELIV-03 | History badge text/class/tooltips (D-11..D-13), filter chip, rail pill; never Legacy/Removed/failed/searched/unresolved | web/template | `uv run pytest tests/test_web.py tests/test_activity_rail.py -k unconfirmed -x` | extend |
| DELIV-04 | `grade_cycle` all-unconfirmed -> partial; unconfirmed + accepted -> partial; never failed; `to_record` keys; scheduler counter stays 0 and resets after unconfirmed cycle | unit/integration | `uv run pytest tests/test_outcome.py tests/test_scheduler.py -k unconfirmed -x` | extend (update exact-keys test) |
| DELIV-04 | `last_successful_search` unchanged and `last_run` set on all-unconfirmed cycle; `connected` untouched | integration | `uv run pytest tests/test_search.py -k unconfirmed_cycle -x` | extend |
| DELIV-05 | `cycle_view` unconfirmed count/reason rows, legacy record without keys renders as before, tampered values -> 0; card line `... , 2 unconfirmed ·` only when > 0; summary label "Show N detail(s)" not "failure reason" | unit/web | `uv run pytest tests/test_outcome.py tests/test_app_cards.py -k unconfirmed -x` | extend |
| DELIV-06 | Unconfirmed item not re-searched ahead of never-tried items next cycle | integration | `uv run pytest tests/test_search.py -k unconfirmed_attempted -x` | extend |
| DELIV-07 | README contains the three required statements | docs | `uv run pytest tests/test_docs_accuracy.py -k delivery -x` | extend |
| D-16 | One WARNING per affected cycle with count; no URL/API key in sink output | integration | `uv run pytest tests/test_search.py tests/test_logging.py -k unconfirmed -x` | extend |

### Sampling Rate
- Per task commit: the quick run command above for the touched layer.
- Per wave merge: `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/`.
- Phase gate: full suite green before `/bm:verify-work`.

### Wave 0 Gaps
- None for infrastructure: pytest, MockTransport, AsyncMock client patterns and the card-record helper (`_last_cycle_record`, tests/test_app_cards.py:463) already exist. All new tests extend existing files. Per D-00a and `tdd_mode`, write each regression test first and confirm it fails on the unfixed code.

## Security Domain

`security_enforcement` is not disabled in `.planning/config.json`, so included.

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V5 Input Validation | yes (state.json is read from disk) | `cycle_view` validates the new record fields at the boundary (`_as_count`, isinstance guards, `_truncate`) |
| V7 Error Handling and Logging | yes | Log only `_sanitize_exc` output; never `str(exc)` or `__cause__` (httpx messages and request URLs may carry the API key); redacting sink stays in place |
| V2/V3/V4/V6 | no | No auth, session, access-control or crypto change |

| Threat | STRIDE | Mitigation |
|--------|--------|------------|
| API key or URL in log/History detail via exception text | Information disclosure | Store/log only the sanitized reason; test the sink output |
| Tampered `state.json` unconfirmed fields breaking the card | Tampering | Boundary validation + truncation (Jinja autoescape handles HTML) |
| XSS via History detail tooltip | Tampering | Existing `title="{{ entry.detail \| e }}"`; keep detail sanitized |

## Sources

### Primary (HIGH confidence)
- `.venv/lib/python3.11/site-packages/httpx/_exceptions.py`, `_transports/default.py` (httpx 0.28.1): hierarchy, `HTTPCORE_EXC_MAP`, `retries` arg
- `.venv/.../httpcore/_async/connection_pool.py`, `connection.py`, `http11.py`, `_backends/anyio.py`, `_synchronization.py` (httpcore 1.0.9): where each exception is raised relative to sending
- Repo source read in full: `clients/base.py`, `search/outcome.py`, `search/engine.py` (510-620, cycle dispatch blocks), `tracking.py`, `db.py` (pending predicate, insert, prune, stats, filters), `search/scheduler.py` (`_evaluate_cycle_outcome`, tracking summary), `state.py`, templates `cycle_grade.html`, `history_results.html`, `activity_rail.html`
- `.planning/research/STACK.md`, `91-CONTEXT.md`, `.planning/backlog/MAINTENANCE.md`

### Secondary (MEDIUM)
- STACK.md citation of httpx official docs on `AsyncHTTPTransport(retries=N)` (consistent with installed `connection.py:159`)

## Metadata

**Confidence breakdown:**
- httpx classification: HIGH, read from installed source
- Architecture / integration points: HIGH, every touchpoint located by line
- Pitfalls: HIGH (code-derived), A1 is the only assumption

**Research date:** 2026-11-29
**Valid until:** 30 days (stable code; recheck only if httpx/httpcore are bumped by Dependabot before execution)
