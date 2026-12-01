---
phase: 91-search-command-delivery-confidence
reviewed: 2026-11-29T00:00:00Z
depth: standard
files_reviewed: 22
files_reviewed_list:
  - triggarr/clients/base.py
  - triggarr/db.py
  - triggarr/search/engine.py
  - triggarr/search/outcome.py
  - triggarr/search/scheduler.py
  - triggarr/state.py
  - triggarr/tracking.py
  - triggarr/templates/partials/activity_rail.html
  - triggarr/templates/partials/cycle_grade.html
  - triggarr/templates/partials/history_results.html
  - README.md
  - tests/test_activity_rail.py
  - tests/test_app_cards.py
  - tests/test_clients.py
  - tests/test_db.py
  - tests/test_delivery_client_path.py
  - tests/test_docs_accuracy.py
  - tests/test_outcome.py
  - tests/test_scheduler.py
  - tests/test_search.py
  - tests/test_tracking.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 1
  info: 3
  total: 4
status: issues_found
---

# Phase 91: Code Review Report

**Reviewed:** 2026-11-29
**Depth:** standard
**Files Reviewed:** 22
**Status:** issues_found

## Summary

Reviewed the phase diff `4b4ef044..HEAD` for the search-command delivery-confidence work. Verification run on the reviewed tree: `uv run pytest tests/ -x -q` gave 3870 passed and 1 skipped. `uv run ruff check triggarr/ tests/` was clean. The convention check returned no findings.

**Retry classification.** I checked the never-sent allowlist against the httpcore source installed in `.venv`:
- `ConnectError` and `ConnectTimeout` are raised only from `connect_tcp`, `connect_unix_socket` and `start_tls`. That covers TLS and proxy-tunnel setup, all before the request is written.
- `UnsupportedProtocol` is raised in `connection_pool.handle_async_request` before a connection is assigned.
- `PoolTimeout` happens before a connection is assigned.
- `ReadError`, `WriteError`, `RemoteProtocolError` ("Server disconnected without sending a response"), `ProxyError`, `DecodingError` and `LocalProtocolError` all fall through to the fail-safe "unconfirmed" default.
- httpx turns httpcore exceptions into its own types and keeps the original as the cause, so the `isinstance` checks work on wrapped errors.
- The decision is made from the exception object, never from the sanitized string (D-00d).
- Using `from None` keeps the URL-bearing cause out of tracebacks.

**Redaction, templates and old records.**
- The only reason ever logged or stored is the `_sanitize_exc` output.
- No new SecretStr handling was added, and no template uses `| safe`.
- Older records are read safely: `cycle_view` reads `unconfirmed` / `unconfirmed_reasons` through `_as_count` and type guards, and the scheduler uses `.get("unconfirmed_expired", 0)`.

**Pending rule.**
- `unconfirmed` is in `PENDING_OUTCOMES`, so it is tracked, capped and never pruned. `unconfirmed_expired` is finished and can be pruned.
- The Sonarr partial path is correctly reached through the `effective_current` rewrite.

The one substantive defect is a side effect in the scheduler. A cycle that has no confirmed success but does contain an unconfirmed command now resets the consecutive-failure counter, which can hide a broken instance. Several behaviors that follow the letter of a locked decision but have user-visible effects are listed under Set aside.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A cycle with zero confirmed searches resets the consecutive-failure counter whenever any command was unconfirmed

**File:** `triggarr/search/scheduler.py:405-407` (with `triggarr/search/outcome.py:89-90`)

**Issue:** `grade_cycle` now returns `GRADE_PARTIAL` whenever `unconfirmed >= 1`, even when `accepted == 0` and `failed > 0`. `_evaluate_cycle_outcome` treats every grade other than Failed as success and sets `app.state.search_failures[job_id] = 0`.

D-00b requires only that unconfirmed commands never *add* to the counter. The implementation also lets them *clear* it. Example: an instance rejects 9 commands and times out on the 10th, every cycle. It never trips the SAFETY-03 escalation, because each cycle grades Partial and wipes the streak. A Radarr that has hung (every POST hits ReadTimeout) behaves the same way: it stays "connected", grades Partial, and the counter is reset on every cycle.

`test_failure_counter_resets_on_all_unconfirmed_cycle_after_failed` (tests/test_scheduler.py) pins the reset as intended behavior. However, the D-15 rationale ("preserve the distinction between an attempted search and confirmed success") points the other way. Effect on the owner: a genuinely failing instance can go without an alert indefinitely.

**Fix:** Leave the counter unchanged, neither incremented nor reset, when the cycle had no confirmed success and its grade depends only on unconfirmed commands:

```python
if grade == GRADE_FAILED:
    ...
    return False
if (
    grade == GRADE_PARTIAL
    and isinstance(record, dict)
    and record.get("accepted") == 0
    and isinstance(record.get("unconfirmed"), int)
    and record["unconfirmed"] > 0
):
    # Unconfirmed-only Partial: no confirmed success, so the failure streak
    # is neither advanced (D-00b) nor cleared.
    return True
app.state.search_failures[job_id] = 0
return True
```

Update the pinning test to match. If the owner prefers the current reset, record that as an explicit ruling.

## Info

### IN-01: The retry debug log says "not delivered" for a 5xx the app actually answered

**File:** `triggarr/clients/base.py:172-177`

**Issue:** The first-attempt log line `"Search command to {path} not delivered ({exc}), retrying once in 2s"` is also emitted for `retryable_5xx` (for example HTTP 500 or 503). In that case the request was delivered and the app replied with an error. The wording could mislead someone reading logs to diagnose a duplicate search, which is exactly the case README line 68 warns about.

**Fix:** Branch the wording on `kind`: "not delivered" for `never_sent`, and "answered {exc}, retrying once in 2s" for `retryable_5xx`.

### IN-02: The classification result is an untyped string, so a typo silently falls through to the resend path

**File:** `triggarr/clients/base.py:63-79, 168-171, 185`

**Issue:** `_classify_command_error` returns `str`, and `post()` compares it to literals. If a future edit misspells `"unconfirmed"` in one of the comparisons, the condition is silently never true, and the code falls through to `asyncio.sleep(2)` and a second POST. That is a duplicate search, the exact failure this phase exists to prevent.

**Fix:** Give the function a return type of `Literal["never_sent", "unconfirmed", "retryable_5xx", "rejected"]`, or use a small `enum.Enum`, so ruff/pyright or an IDE can catch a mismatched literal.

### IN-03: The mixed-reasons summary counts unconfirmed rows as "failure reasons"

**File:** `triggarr/templates/partials/cycle_grade.html:37-38`

**Issue:** When a cycle has both failed and unconfirmed commands, the summary reads "Show N failure reasons", and N includes the unconfirmed rows. D-10 only rules on the unconfirmed-only case, so this is not a violation. It does, however, label uncertain commands as failures in the same panel that is meant to keep them distinct.

**Fix (optional):** When both `ns.other > 0` (or `failed > 0`) and `ns.unconfirmed > 0`, use the neutral "Show N details" wording.

## Set aside (needs ruling)

### SA-01: Removing an instance turns its watched unconfirmed rows into "Instance removed"

**Where:** `triggarr/db.py:1615`, `triggarr/db.py:1688` (close-out uses `_PENDING_SQL`, which now includes `unconfirmed`). This is pinned by `test_removed_instance_close_out_covers_unconfirmed_rows`.

**Why excluded:** This follows the CONTEXT discretion note ("unconfirmed-while-watching counts as pending everywhere"). It literally conflicts with D-14 ("Unconfirmed must never be shown as ... 'Instance removed'").

**Effect if left as is:** History loses the fact that the command's delivery was never confirmed. The row reads "This instance was removed before the search finished", which implies the search started.

**Needs:** A ruling. Either accept, or close out to `unconfirmed_expired` (with detail "instance removed") for rows whose outcome is `unconfirmed`.

### SA-02: Cloudflare 524 (and similar CDN codes) is retried even though the request reached the origin

**Where:** `triggarr/clients/base.py:59, 73-76`; README.md:68

**Why excluded:** D-02 names only 502 and 504, and the README openly discloses that 520-524 are retried.

**Effect if left as is:** Cloudflare's 524 means the origin accepted the request and did not reply in time. That is the same situation as a 504. Users behind a Cloudflare tunnel or proxy can get duplicate searches on slow Radarr/Sonarr replies.

**Needs:** A ruling on whether to add 524 (and possibly 520/522/523) to `_UNCONFIRMED_STATUSES`, or to accept the disclosed risk.

### SA-03: A cycle with 0 accepted, many failed and 1 unconfirmed grades "Partial"

**Where:** `triggarr/search/outcome.py:89-90`

**Why excluded:** This is exactly what D-00b says ("any unconfirmed ... Partial at worst").

**Effect if left as is:** The card shows "Partial · 0 accepted, 9 failed, 1 unconfirmed" in amber, not red, for an instance that is mostly rejecting commands. Combined with WR-01, it also suppresses the failure alert.

**Needs:** Owner confirmation that "Partial at worst" is meant to apply when real failures dominate. The alternative is to apply it only when `failed == 0`.

### SA-04: Downgrading leaves `unconfirmed` rows untracked

**Where:** `triggarr/db.py:828`

**Why excluded:** Downgrade compatibility is not a stated requirement of this phase.

**Effect if left as is:** A pre-Phase-91 build treats `unconfirmed` as a finished outcome. Those rows are never tracked, are prunable, and render with the default blue badge. No crash and no data corruption.

**Needs:** Accept, or note it in the release notes.

---

_Reviewed: 2026-11-29_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
