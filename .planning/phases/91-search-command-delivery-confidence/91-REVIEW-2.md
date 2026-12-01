---
phase: 91-search-command-delivery-confidence
reviewed: 2026-11-30T00:00:00Z
depth: standard
review_kind: review-after-fixes
diff_range: fd17ac823ddfa4900b9231e66f09802a64379d6d..35acd4a5
files_reviewed: 14
files_reviewed_list:
  - triggarr/clients/base.py
  - triggarr/db.py
  - triggarr/search/engine.py
  - triggarr/search/scheduler.py
  - triggarr/templates/partials/activity_rail.html
  - triggarr/templates/partials/cycle_grade.html
  - triggarr/templates/partials/history_results.html
  - README.md
  - tests/test_app_cards.py
  - tests/test_clients.py
  - tests/test_db.py
  - tests/test_delivery_client_path.py
  - tests/test_scheduler.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 1
  info: 3
  total: 4
status: issues_found
---

# Phase 91: Code Review Report (review after fixes)

**Reviewed:** 2026-11-30
**Depth:** standard
**Files Reviewed:** 14
**Status:** issues_found

## Summary

I reviewed the fix-round diff `fd17ac82..35acd4a5` (excluding `.planning/`) against the owner's review-round decisions in 91-CONTEXT.md (D-03 replaced, D-18, D-19, D-20, D-21) and the dispatch-time fix in 3ca6d6fb.

Checks run on HEAD 35acd4a5:
- `uv run pytest tests/ -x -q`: 3904 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.
- The convention check (`verify conventions --check`) returned no findings.

**Matches the decision text:**
- **D-03 (replaced).** `_classify_command_error` maps every `HTTPStatusError` with status >= 500 to `UNCONFIRMED`. Both POST attempts raise `CommandDeliveryUnconfirmed` for it, so no 5xx reply is ever resent. 4xx and 3xx are still `REJECTED` (D-01 unchanged). The never-sent allowlist is unchanged (D-00c). The new tests cover 500-505, 520-524 and 599 on both the first attempt and the attempt after a never-sent failure. The `[status, 200]` script proves no resend even when a resend would succeed.
- **D-19.** In SQLite every right-hand side of `UPDATE ... SET` reads the pre-update row. Each `CASE` therefore branches on the original outcome. The three bound detail parameters are in the right order: the partial-row test still expects `"partial: 2/5 episodes (instance removed)"` and passes. The detail string matches the decision word for word, and a test pins it. The badge stays "unconfirmed" in amber. The tooltip comes from the stored detail, not the D-13 text. The row stays out of the grab rate (`overall_rate`/`radarr_rate` is None). Both the per-instance close-out and the startup orphan sweep use the same SQL.
- **D-21.**
  - The log now reads "never left Triggarr" and fires only on the never-sent branch.
  - `CommandErrorKind` is a `StrEnum`, and both decision points fail safe: an unknown value raises `CommandDeliveryUnconfirmed` and is not resent. `test_post_unknown_classification_is_never_resent` covers this.
  - The mixed failure+unconfirmed expander now reads "Show N details".
  - The `noqa: E501` line is wrapped. No line in the reviewed modules exceeds 120 characters.
- **D-18 (a)/(b)/(c)** are implemented for command outcomes. Each has a scheduler test that builds its record through a real `CycleTally`, and escalation at the threshold is tested. The one gap is how non-command signals are handled (WR-01).
- **3ca6d6fb (dispatch-time window).**
  - `dispatched_at` is captured before `command()` and passed only on the unconfirmed path.
  - Accepted and failed rows still use the insert time, as before.
  - The stored stamp keeps the existing `...Z` ISO format.
  - The History, activity-rail and grouping queries order by `id`, not by `timestamp`, so moving the stamp earlier does not reorder rows.
  - The test can tell the two behaviors apart. Its grab happens inside the POST handler, before the timeout. With an insert-time stamp the grab would land before the window and fail to correlate.

**No regressions found:**
- `_request_with_retry` (the GET retry) is untouched.
- 4xx replies still make exactly one request.
- After a never-sent failure, a second 4xx raises `HTTPStatusError` and is recorded as failed.
- Searched and partial rows still close as `instance_removed`. Partial rows keep their appended note.
- Stats exclusions are unchanged.

**Security:**
- The only new log text is `_sanitize_exc` output or integer counts.
- No SecretStr handling changed.
- The two new `title="{{ entry.detail | e }}"` attributes are safe under Starlette's default autoescape. `| e` returns `Markup`, so the text is not escaped twice. The value is also always the fixed constant, because `watch_stopped` requires an exact match.

**Previous review (91-REVIEW.md at fd17ac82): status of findings**

| ID | Status | Evidence |
|----|--------|----------|
| WR-01 (unconfirmed Partial resets the failure counter) | **Resolved** by D-18 | `scheduler.py:416-438`. The counter is left unchanged when there are no failures and advances when there are confirmed failures. Tests: `test_all_unconfirmed_cycle_leaves_failure_counter_unchanged`, `test_failed_plus_unconfirmed_cycle_advances_failure_counter`, `test_failed_plus_unconfirmed_cycles_escalate_at_threshold`. See the new WR-01 for a remaining edge. |
| IN-01 ("not delivered" log for an answered 5xx) | **Resolved** | 5xx no longer reaches the retry log. The wording now reads "never left Triggarr" (`base.py:182-187`). |
| IN-02 (stringly-typed classification) | **Resolved** | `CommandErrorKind(StrEnum)` with fail-safe `is not NEVER_SENT` and `not in (NEVER_SENT, REJECTED)` checks (`base.py:178-195`), pinned by a test. |
| IN-03 (mixed expander says "failure reasons") | **Resolved** | `cycle_grade.html:35-36`. Tests: `test_card_unconfirmed_plus_failure_says_details`, `test_card_failure_only_cycle_keeps_failure_reasons_label`. |
| SA-01 (removal turns unconfirmed rows into "Instance removed") | **Resolved** by D-19 | `db.py:1588-1604`, `1640-1642`, `1712-1715`. Both close-out paths are tested. |
| SA-02 (CDN 524 retried) | **Resolved** by the replaced D-03 | Every 5xx, 520-524 included, is unconfirmed and never resent (`test_classify_command_error_status_codes`, `test_post_unconfirmed_gateway_status_sent_once`). |
| SA-03 (0 accepted + many failed + 1 unconfirmed grades Partial) | Ruled by D-18(b). The grade stays Partial and the counter advances. | Implemented as ruled. |
| SA-04 (downgrade) | Accepted by D-20 | No change required. |

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A cycle whose commands were all unconfirmed still advances the failure counter, and logs "search cycle failed", when it skipped a malformed record or a queue was not evaluated

**File:** `triggarr/search/scheduler.py:419-437`

**Issue:** The D-18 branch counts more than confirmed failures as qualifying. It also counts `fetch_error`, a non-empty `unevaluated` list and `malformed_skipped > 0`. I reproduced this with a real `CycleTally`: 1 malformed record skipped plus 2 unconfirmed commands gives grade `partial`, accepted 0, failed 0. Evaluating that cycle advances the counter to 1 and logs:

```
WARNING Radarr: search cycle failed (1/3) -- cycle graded Partial with no accepted command (0 failed, 2 unconfirmed)
```

The scenario fits D-18(a) word for word: "All commands unconfirmed (none accepted, no confirmed failures) ... the failure counter neither increments nor resets." A malformed wanted-list record and an unevaluated queue are not command failures. The implementation reads D-18(b)'s phrase "failures that already qualify for the existing alert" broadly. It is true that a malformed-only or unevaluated-only cycle with nothing dispatched grades Failed today. But the two clauses of the decision disagree on this case, and the code chose escalation without a ruling.

Effect on the owner: a malformed record usually persists from cycle to cycle. If such a library also has a hung or slow Radarr (every POST times out), it now reaches the ERROR escalation after `max_consecutive_failures` cycles, with zero confirmed failures. That is the "unconfirmed shouldn't escalate" outcome D-18 rules out. If the cycle had accepted its commands instead, the same malformed record would reset the counter (D-18(c)). So the unconfirmed commands are what turn the cycle into a counted failure.

The log line makes this worse. It says "search cycle failed ... (0 failed, 2 unconfirmed)", which reads as if unconfirmed commands were counted as failures, and it does not name the signal that actually triggered the count.

Tests: no scheduler test covers the `unevaluated` or `malformed_skipped` qualifying branches. The `fetch_error` clause is unreachable in production: the engine sets `fetch_error` only when the wanted-queue fetch aborts the cycle before any command is sent (`engine.py:1085-1091`, `1371-1377`, `1702-1708`). It is exercised only by the synthetic card test.

**Fix:** Get an owner ruling on which reading of D-18 applies, then do one of the following.
- **Literal D-18(a):** count only confirmed command failures.
  ```python
  failed = _record_count(record, "failed")
  if failed > 0:
      _record_cycle_failure(
          app, job_id, app_name,
          reason=f"cycle graded Partial with no accepted command ({failed} failed, {unconfirmed} unconfirmed)",
      )
      return False
  return True  # counter left exactly as it was
  ```
- **Keep the broader reading:** name the actual trigger in the reason, for example `"... (0 failed, 1 queue(s) not evaluated, 1 malformed record(s) skipped; 2 unconfirmed not counted)"`. Add scheduler tests for unevaluated + unconfirmed and malformed + unconfirmed, built through `CycleTally`. Either remove the unreachable `fetch_error` clause or comment that it is defensive.

## Info

### IN-01: Stale comments and docstrings still describe the old counter and close-out behavior

**File:** `triggarr/search/outcome.py:81-84`, `triggarr/search/scheduler.py:439-440`, `triggarr/db.py:1615`, `triggarr/db.py:1660`, `triggarr/db.py:1704-1708`

**Issue:**
- `grade_cycle`'s docstring still says "The scheduler's consecutive-failure counter reads only GRADE_FAILED, so unconfirmed commands never feed it." The scheduler now also reads `GRADE_PARTIAL` (D-18(b)).
- The scheduler comment "Success / Partial / ... all reset the counter" is no longer true for every Partial cycle.
- The first lines of the docstrings for `close_out_removed_instance_searches` and `close_out_orphaned_pending_searches` still say every pending row gets `instance_removed`.
- The startup info log says "closing {n} pending search(es) of {app} as Instance removed". That `n` now includes unconfirmed rows that close as `unconfirmed_expired`.

**Fix:** Update the wording, for example "Partial with an accepted command resets", and "closing {n} pending search(es) of {app} (unconfirmed ones as unconfirmed)". The orphan log could instead count the two outcomes separately.

### IN-02: The README bullet "What can still repeat" no longer names anything that can repeat

**File:** `README.md:63-68`

**Issue:** After the D-03 rewrite, the bullet explains that a 5xx or a lost reply is *not* resent, "so it will not start a second search". That contradicts its own heading and leaves the section's opening claim ("unlikely, not impossible", which `tests/test_docs_accuracy.py:116` pins) without a stated residual risk. The "Unconfirmed searches" bullet also says Triggarr "cannot tell whether the app received it" in a list that includes "the app ... answered with a server error". An app that answered did receive the request; what is unknown is whether it ran the search.

**Fix:** Retitle the bullet (for example "What is still uncertain"), or name the real residual case: the one never-sent resend relies on the connection-error classification being right. Change "received it" to "acted on it".

### IN-03: Two expander branches render identical summaries

**File:** `triggarr/templates/partials/cycle_grade.html:33-36`

**Issue:** The first branch (`no_failure and (unevaluated or unconfirmed)`) and the new second branch (`ns.unconfirmed > 0`) emit the same `Show N detail(s)` markup. For the unconfirmed case, the second branch makes the first one's `ns.unconfirmed > 0` term redundant. Duplicated markup tends to drift if the wording is edited in one place only.

**Fix:** Merge into one condition: `{% if app.last_cycle.grade != 'failed' and ((no_failure and ns.unevaluated > 0) or ns.unconfirmed > 0) %}`.

## Set aside (needs ruling)

### SA-01: Accepted rows still start their tracking window at insert time, not dispatch time

**Where:** `triggarr/search/engine.py:596-598` (`dispatched_at` is passed only on the unconfirmed path). Correlation uses a strict start at `searched_at` (`triggarr/correlation.py:137`).

**Why excluded:** The 3ca6d6fb fix is scoped to unconfirmed rows, and the accepted-path timing predates this phase.

**Effect if left as is:** When an app answers a command slowly (still under the 30s timeout) but grabs before replying, the accepted row's window opens after the grab. The search then shows as unresolved, not grabbed, and the grab rate undercounts. An unconfirmed row in the same situation is now credited. Users would rarely see this, but the two paths are inconsistent.

**Needs:** A ruling: also pass `dispatched_at` on the accepted path (a one-line change), or defer.

### SA-02: Unconfirmed rows closed on removal now share the normal retention limit

**Where:** `triggarr/db.py:1598-1604`; `triggarr/templates/settings.html:69` ("Searches closed as Instance removed are kept separately, up to the same number").

**Why excluded:** D-19 requires the `unconfirmed_expired` outcome, and that outcome is finished and prunable by design.

**Effect if left as is:** After an instance is removed, its formerly watched unconfirmed rows are pruned along with the normal finished rows instead of being kept in the separate instance-removed allowance. They can disappear from History sooner than the instance's "Instance removed" rows. There is no data corruption.

**Needs:** Accept, or confirm that the Settings help text needs no qualification.

---

_Reviewed: 2026-11-30_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
