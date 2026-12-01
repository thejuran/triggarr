---
phase: 91-search-command-delivery-confidence
reviewed: 2026-11-30T00:00:00Z
depth: standard
review_kind: review-after-fixes
diff_range: 59188abc36dfd3a16c8c35135bb28a16626eba47..ab417935
files_reviewed: 18
files_reviewed_list:
  - triggarr/clients/base.py
  - triggarr/db.py
  - triggarr/search/engine.py
  - triggarr/search/outcome.py
  - triggarr/search/scheduler.py
  - triggarr/state.py
  - triggarr/templates/partials/cycle_grade.html
  - README.md
  - tests/test_clients.py
  - tests/test_db.py
  - tests/test_delivery_client_path.py
  - tests/test_outcome.py
  - tests/test_scheduler.py
  - tests/test_search.py
  - .planning/phases/91-search-command-delivery-confidence/91-02-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-04-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-05-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-07-PLAN.md
findings:
  critical: 0
  warning: 1
  info: 5
  total: 6
status: issues_found
---

# Phase 91: Code Review Report (review after fix round 2)

**Reviewed:** 2026-11-30
**Depth:** standard
**Files Reviewed:** 18
**Status:** issues_found

## Summary

I reviewed `git diff 59188abc..ab417935` (HEAD ab417935, clean tree). I checked it against 91-CONTEXT.md § "Review-round decisions", where "D-18 (REVISED ...)", D-22 and "D-19 retention" are the ruling text. `triggarr/state.py` (one additive `LastCycleRecord` key) is in the diff but was not in the file list, so I reviewed it too. `tests/test_search.py` has no changes in this range.

Checks run on ab417935:
- `uv run pytest tests/ -x -q`: 3935 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.
- `verify conventions --check` on the changed source files: no findings.
- Mutation check on a scratch copy (not the repo). With `timestamp=dispatched_at` removed from the accepted path, `test_accepted_row_window_starts_at_dispatch_so_grab_before_slow_reply_counts` fails for all three apps. The unconfirmed-path test still passes. So the D-22 test does tell the two behaviors apart.

**Matches the decision text:**
- **D-18 (revised).** The rule now lives in one place, `outcome.cycle_alert_verdict` (`outcome.py:132-165`), next to `grade_cycle`, and the `grade_cycle` docstring now describes it.
  - A Failed grade advances the counter.
  - A Partial grade with unconfirmed commands and nothing accepted advances it only when `failed > 0` or `http_5xx > 0`. Otherwise the counter is left unchanged (neither incremented nor reset).
  - Every other case resets it.
  - Malformed records, unevaluated queues and `fetch_error` no longer count when the cycle has nothing accepted. This matches "alone leave the counter unchanged".
  - The unchanged case is logged on its own INFO line, which names the signals (`scheduler.py:434-449`).
  - When only 5xx replies count, the log label is "search endpoint errors" and the text is "...the searches may or may not have run". It does not claim the searches failed. The test pins that the ERROR line contains no "failed".
  - 5xx rows stay `unconfirmed` and are never resent; the client path is unchanged apart from the flag.
- **`http_5xx` flag (`base.py:184-186`, `200-202`).** `isinstance(exc, httpx.HTTPStatusError)` is correct on both attempts. An `HTTPStatusError` reaches that branch only when the classifier returned UNCONFIRMED, which for a status error means `>= 500`. Tests cover a first-attempt 5xx, a ConnectError followed by a 5xx, and a transport error (flag False). The engine passes the flag through (`engine.py:603`), and `test_5xx_command_sent_once_and_recorded_unconfirmed` / the read-timeout test check the persisted count (1 / 0) end to end.
- **D-22.** Accepted rows now pass `timestamp=dispatched_at` (`engine.py:662`). Failed rows still use the insert time. That is correct: failed rows are never tracked, so their stamp only affects display.
- **Naive-datetime guard (`db.py:931-932`).** It runs before the pending-cap query and the insert, and the test checks that no row was written. Every production caller passes `datetime.now(UTC)`. A naive value would be a code bug, and its `ValueError` escapes to the EVENT_JOB_ERROR listener (it is not in the narrow catch tuples). That is the right handling for a programmer error.
- **Expander merge (`cycle_grade.html:33`).** The merged condition is logically identical to the two old branches: B∧((A∧U)∨C) equals (A∧B∧(U∨C))∨(B∧C).
- **README.** The heading is now "What is still uncertain". "received" became "acted on". The residual risk (a wrong never-sent judgment) is named. The 5xx alert exception is described accurately, including "Timeouts and dropped connections alone never count toward it."

**Regressions checked, none found:**
- **Cycles with no unconfirmed commands.** A Failed grade still advances with the same reason text. The `fetch_error` → "instance unreachable" log phrase is kept. Success, Nothing needed and Partial-with-accepted still reset. The only difference is that a tampered negative or boolean `failed` value now logs as 0 instead of its raw value.
- **Old records without `unconfirmed_http_5xx`.** `as_count(None)` is 0, so they read as zero 5xx replies. This is pinned in `test_outcome.py` and `test_scheduler.py`. `last_cycle` is rewritten every cycle, so at most one evaluation after upgrade can see an old record.
- **GET path.** `_request_with_retry` is untouched.
- **4xx.** Still REJECTED, raised at once, and recorded as failed. The flag only matters on the unconfirmed path.
- **Ordering.** History, rail and grouping queries order by `id` (verified in REVIEW-2), and correlation compares parsed datetimes. Moving the accepted stamp earlier therefore changes nothing but the window start, which is the intent.

**Security and logging:**
- All new log fields are integer counts, fixed text or the existing `_sanitize_exc` output.
- No SecretStr handling changed.
- The template change only rearranges a condition and adds no new output, so autoescaping is not affected.

**Previous review (91-REVIEW-2.md at 59188abc): status of findings**

| ID | Status | Evidence |
|----|--------|----------|
| WR-01 (malformed/unevaluated + unconfirmed advanced the counter and logged "search cycle failed") | **Resolved** by D-18 revised | `cycle_alert_verdict` counts only `failed` or `http_5xx` when nothing was accepted. Tests: `test_malformed_plus_unconfirmed_without_failure_or_5xx_leaves_counter_unchanged` (scheduler, through a real `CycleTally`), and the `unevaluated` / `malformed` cases of `test_cycle_alert_verdict_actions`. The unchanged-counter log names the signals. The `fetch_error` clause no longer gates the counter and only picks the Failed log wording. |
| IN-01 (stale counter/close-out wording) | **Resolved** | The `grade_cycle` docstring, the scheduler reset comment, both close-out docstrings and the startup log are updated. One stale docstring remains in a different function (new IN-01 below). |
| IN-02 (README "What can still repeat") | **Resolved** | `README.md:69` |
| IN-03 (duplicate expander branches) | **Resolved** | `cycle_grade.html:33`. The merged condition is equivalent (see above). |
| SA-01 (accepted rows start at insert time) | **Resolved** by D-22 | `engine.py:662`. The mutation-checked test is above. |
| SA-02 (removal-closed unconfirmed rows share normal retention) | **Accepted** by "D-19 retention" | No change required. The Settings help text names only "Instance removed" rows, so it is still accurate. |

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Two executed plans that contain superseded steps have no SUPERSEDED notice (91-01, 91-06)

**File:** `.planning/phases/91-search-command-delivery-confidence/91-01-PLAN.md:45,122,130,138,215`; `.planning/phases/91-search-command-delivery-confidence/91-06-PLAN.md:24,121,133,187`

**Issue:** ab417935 (Codex F001) adds "DO NOT RE-EXECUTE AS WRITTEN" notices to 91-02, 91-04, 91-05 and 91-07. Two other plans still tell an agent to restore behavior the review rounds removed:
- **91-01-PLAN.md:**
  - Line 130 tells the agent to write a `grade_cycle` docstring saying "the scheduler's failure counter reads only GRADE_FAILED". The current docstring deliberately says the opposite.
  - Line 138: "Do not change `triggarr/search/scheduler.py`: `_evaluate_cycle_outcome` already increments only on GRADE_FAILED."
  - Line 45 (Purpose) and threat T-91-03 (line 215): "an unconfirmed cycle does not feed the failure alert". Under D-18 revised, a cycle whose only commands got 5xx replies does feed it.
  - Line 122 pins the `to_record` key set without `unconfirmed_http_5xx`.
- **91-06-PLAN.md:**
  - Line 121 / test `test_card_unconfirmed_plus_failure_keeps_failure_label` expects "Show 2 failure reasons" for a mixed failure+unconfirmed cycle. D-21 replaced this with "Show N details" (`test_card_unconfirmed_plus_failure_says_details`); the old test no longer exists.
  - Line 133: "Branch 3 ('failure reason(s)') unchanged."
  - Lines 24 and 187 give every expired unconfirmed row the D-13 tooltip. D-19 overrides this for rows whose watch stopped because the instance was removed.

These are agent instructions, the same problem class F001 was raised for. An agent re-running 91-01 or 91-06, or a reviewer reading the T-91-03 threat register, gets the old rule. The current tests would catch most code regressions. They would not catch the docstring or the threat-register rationale, and a re-executing agent might "fix" a test it thinks is wrong.

**Fix:** Add the same notice block to the top of both files, listing the superseded items above:
- **91-01:** "superseded by D-18 revised: the counter may advance on a Partial cycle with HTTP 5xx replies; the rule lives in `outcome.cycle_alert_verdict`; T-91-03 is now partially mitigated rather than accepted; `to_record` also emits `unconfirmed_http_5xx`".
- **91-06:** "superseded by D-21 / D-19: a mixed expander says 'Show N details'; removal-closed rows show their stored detail, not the D-13 text". Name the current pins: `test_card_unconfirmed_plus_failure_says_details`, and the `watch_stopped` tests in `tests/test_web.py`.

## Info

### IN-01: `_finalize_cycle` docstring still says unconfirmed commands never reach the failure counter

**File:** `triggarr/search/engine.py:679-682`

**Issue:** The docstring reads "no connection-status write, no failure counter and no escalation happens here or anywhere for unconfirmed commands." Under D-18 revised, unconfirmed commands answered with HTTP 5xx do advance the counter and can escalate to ERROR, through `cycle_alert_verdict`. It is the same kind of stale wording that REVIEW-2 IN-01 covered, in a function that fix round missed.

**Fix:** "...no connection-status write happens here. Whether unconfirmed commands (HTTP 5xx replies only) move the failure counter is decided by `outcome.cycle_alert_verdict`."

### IN-02: The 91-02 notice names `tests/test_activity_rail.py` as a D-19 pin, but that file has no D-19 test

**File:** `.planning/phases/91-search-command-delivery-confidence/91-02-PLAN.md:44`

**Issue:** The notice says "Current pins: the D-19 tests in `tests/test_db.py`, `tests/test_web.py`, `tests/test_activity_rail.py`". `tests/test_activity_rail.py` only tests the generic D-12/D-13 tooltips. The rail's watch-stopped pin is `test_activity_rail_watch_stopped_row_shows_stored_detail_not_expiry_tooltip` in `tests/test_web.py:5536`. A reader who checks the named file finds no pin.

**Fix:** Drop `tests/test_activity_rail.py` from the list, or name the `tests/test_web.py` rail test explicitly.

### IN-03: The alert reason leaves out timeout counts when 5xx replies are present

**File:** `triggarr/search/scheduler.py:419-429`

**Issue:** Take a cycle with `failed=1, unconfirmed=4, http_5xx=1`. It logs "(1 failed, the app answered 1 search command with server errors)", and the 3 timeouts are not mentioned. A 5xx-only cycle with extra timeouts likewise reports only the 5xx count. The `failed > 0, http_5xx == 0` branch does report `unconfirmed`, so the three branches are inconsistent. This affects only the log; the counter is correct.

**Fix:** Append the remainder when `verdict.unconfirmed > verdict.http_5xx`, for example `"; {n} other unconfirmed not counted"`.

### IN-04: The D-22 test's string assertion fails when the dispatch microsecond is 0

**File:** `tests/test_delivery_client_path.py:431`

**Issue:** `row["timestamp"] <= fake.grabs[0]["date"]` compares ISO strings. `datetime.isoformat()` leaves out the fractional part when `microsecond == 0`. In that case the row reads `...:00Z`, the grab reads `...:00.000001Z`, and `'Z' > '.'` makes the assertion fail even though the times are in the right order. This happens about once in 10^6 runs. Correlation itself parses datetimes, so production is unaffected.

**Fix:** Compare parsed values, for example `datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")) <= ...`. Alternatively, drop the assertion, because the `grabbed` outcome already proves the ordering.

### IN-05: The scheduler compares the grade to the literal `"failed"` after dropping the `GRADE_FAILED` import

**File:** `triggarr/search/scheduler.py:410`

**Issue:** `if verdict.grade == "failed":` replaces a comparison against the `GRADE_FAILED` constant, and the import was removed in the same diff. The rest of the codebase compares grades through the `outcome.GRADE_*` constants. If the constant is ever renamed, this branch quietly falls through to the Partial wording.

**Fix:** Re-import `GRADE_FAILED` and compare against it, or add a `reason_kind` field to `CycleAlertVerdict` so the scheduler does not re-derive the grade.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-11-30_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
