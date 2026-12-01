---
phase: 91-search-command-delivery-confidence
reviewed: 2026-11-30T00:00:00Z
depth: standard
review_kind: review-after-fixes
diff_range: 1f343d5896d393667f70782529efad35492291fa..4a1e60e8
files_reviewed: 15
files_reviewed_list:
  - triggarr/search/outcome.py
  - triggarr/search/scheduler.py
  - triggarr/search/engine.py
  - triggarr/state.py
  - triggarr/db.py
  - tests/test_outcome.py
  - tests/test_scheduler.py
  - tests/test_search.py
  - tests/test_delivery_client_path.py
  - .planning/phases/91-search-command-delivery-confidence/91-CONTEXT.md
  - .planning/phases/91-search-command-delivery-confidence/91-01-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-02-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-04-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-06-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-07-PLAN.md
findings:
  critical: 0
  warning: 2
  info: 4
  total: 6
status: issues_found
---

# Phase 91: Code Review Report (review after fix round 3)

**Reviewed:** 2026-11-30
**Depth:** standard
**Files Reviewed:** 15
**Status:** issues_found

## Summary

I reviewed `git diff 1f343d58..4a1e60e8` (HEAD 4a1e60e8, clean tree). I checked it against 91-CONTEXT.md § "Review-round decisions". The newest entry, "D-18 scope and amendment", is the ruling text. I also read 91-04, 91-05 and 91-07 because their SUPERSEDED notices describe the D-18 rule that this round amends.

Checks run on 4a1e60e8:
- `uv run pytest tests/ -x -q`: 3958 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.
- `verify conventions --check` on the five changed source files: no findings.
- Mutation check on a scratch copy (not the repo). I removed `confirmed=True` from five of the six malformed-data call sites (all except Sonarr missing) and ran the full suite: 3955 passed. Nothing fails (see WR-01). The tag-resolution site is pinned: `test_resolve_tag_scope_classifies_not_found_as_confirmed_and_fetch_failure_as_not` catches it either way.

**Matches the decision text:**
- **Scope.** `cycle_alert_verdict` (`outcome.py:166-210`) only uses the new rule under `grade == partial and unconfirmed > 0 and accepted == 0`. Every cycle without unconfirmed commands follows the old paths:
  - A Failed grade advances. The reason is `UNREACHABLE` when `fetch_error` is set, otherwise `GRADED_FAILED`.
  - Everything else resets.
  - The scheduler wording for those two reasons is byte-identical to before: "instance unreachable" and "cycle graded Failed (N failed, M queue(s) not evaluated)", with the label "search cycle failed".
  - The new parametrized scheduler test checks that malformed-only, unevaluated-only, tag-missing-only and malformed-data-only cycles grade Failed and advance.
- **Qualifying signals.** In a Partial cycle with unconfirmed commands and nothing accepted, the counter advances on any of these: `failed > 0`, `unevaluated_confirmed + malformed_skipped > 0`, or `http_5xx > 0`. If none applies, the counter is unchanged. Timeouts alone and couldn't-load-tags plus timeouts are both unchanged and both tested. Missing tag plus timeouts, malformed data plus timeouts, and malformed records plus timeouts all advance and are all tested.
- **Classification at the call sites.**
  - `_resolve_tag_scope` passes `confirmed=tag_fetch_ok` (`engine.py:965`). "Not found" means the tag list loaded and the tag is missing from it, so it is confirmed. "Couldn't load tags" is not confirmed.
  - All six malformed-data backstops (`engine.py:1198, 1228, 1481, 1527, 1809, 1843`) pass `confirmed=True`.
  - `grep` finds no other `mark_unevaluated` callers.
  - Per-record skips flow through `record_malformed` → `malformed_skipped`, which counts as confirmed with no flag needed.
  - The whole-cycle fetch failure aborts before dispatch, so it cannot appear together with unconfirmed commands.
- **Persistence.**
  - `to_record` emits `unevaluated_confirmed`, filtered to active queues the same way as `unevaluated`.
  - `cycle_alert_verdict` reads it with `as_count` and clamps it to `len(unevaluated)`.
  - `LastCycleRecord` documents the field as additive, with absence read as zero.
  - Old records without the key read as 0. A tag-not-found plus timeouts record from before this commit is therefore neutral for at most one evaluation, which is pinned in both `test_outcome.py` and `test_scheduler.py`.
- **Alert wording.**
  - `AdvanceReason` replaces the `"failed"` string literal.
  - The queue-problem label is "search cycle problems". The 5xx-only label is still "search endpoint errors" with "...the searches may or may not have run".
  - The tag-missing escalation test checks the ERROR line contains no "searches failed".
  - The label is "search cycle failed" only when there is a confirmed command failure.
- **`utcoffset()` guard (`db.py:931`).** It is stricter than `tzinfo is None` (it also rejects a tzinfo that returns no offset) and accepts everything the old check accepted.
- **Datetime comparison.** Both D-22 window tests now compare parsed datetimes.

**Regressions checked, none found:**
- Cycles without unconfirmed commands: the grade, counter action and log text are unchanged. The only difference is one additive key in the persisted record.
- Downgrade (D-20): older builds do not read `unevaluated_confirmed`, and `LastCycleRecord` is `total=False`.
- The `_finalize_cycle` docstring now matches the behavior.

**Security and logging:** All new log content is integer counts and fixed text. The `reason` passed to `mark_unevaluated` is unchanged and contains no exception text. No SecretStr handling was touched.

**Previous review (91-REVIEW-3.md at 1f343d58): status of findings**

| ID | Status | Evidence |
|----|--------|----------|
| WR-01 (91-01 / 91-06 lacked SUPERSEDED notices) | **Resolved** | Both notices were added and cover every item listed in REVIEW-3. Every pin they name exists: `test_card_unconfirmed_plus_failure_says_details` (tests/test_app_cards.py), the two `watch_stopped` tests (tests/test_web.py), the DB test (tests/test_db.py), and the D-18 tests. However, the 91-04 notice written in round 2 is now stale. See the new WR-02. |
| IN-01 (`_finalize_cycle` docstring) | **Resolved** | `engine.py:679-684` |
| IN-02 (91-02 notice named test_activity_rail.py) | **Resolved** | The notice now names the exact `tests/test_db.py` / `tests/test_web.py` tests, and they exist. |
| IN-03 (alert reason left out timeout counts) | **Resolved** | `verdict.timed_out` produces "N other unconfirmed not counted" (`scheduler.py:427-428`). Pinned by `test_5xx_with_timeouts_reports_the_timed_out_count`. |
| IN-04 (ISO string comparison) | **Resolved** | `_parse_iso` in `tests/test_delivery_client_path.py:222`, used at lines 415 and 436. |
| IN-05 (`"failed"` literal) | **Resolved** | The scheduler branches on `AdvanceReason`, so the grade string is not compared any more. |

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Five of the six malformed-data call sites have no test for their `confirmed=True` classification

**File:** `triggarr/search/engine.py:1198,1228,1527,1809,1843` (tests: `tests/test_search.py:1903`)

**Issue:** Only the Sonarr-missing backstop is checked end to end (`assert ist["last_cycle"]["unevaluated_confirmed"] == 1`, test_search.py:1903). I removed `, confirmed=True` from the Radarr missing/cutoff, Sonarr cutoff and Lidarr missing/cutoff sites on a scratch copy, and the full suite still passed (3955 passed).

The scheduler and outcome tests build records with `CycleTally` directly, so they never reach the engine call sites. If one of these flags is dropped in a later refactor, those queues go back to being neutral. Then an *arr that returns malformed data for a queue, in a cycle whose commands all time out, would never trigger the alert. That breaks the D-18 amendment without any test failing. The review brief asked for all six sites to be classified correctly; the code does that today, but nothing keeps it that way.

**Fix:** One line closes the gap for all six sites. `test_fault_after_partial_processing_keeps_previous_counts` in `tests/test_queue_malformed_matrix.py:681-697` is already parametrized over every (app, queue) pair and drives the real backstop. Add this assertion after the `rec["unevaluated"]` check at line 694:
```python
assert rec["unevaluated_confirmed"] == 1
```

### WR-02: The 91-04 SUPERSEDED notice still gives the pre-amendment D-18 rule as the current rule

**File:** `.planning/phases/91-search-command-delivery-confidence/91-04-PLAN.md:49-50`

**Issue:** The notice written in round 2 reads: "Now (D-18 revised): with nothing accepted, the counter advances only on a confirmed failure or an explicit HTTP 5xx reply; timeouts, dropped connections, malformed records and unevaluated queues alone leave it unchanged". Its list of decisions does not include "D-18 scope and amendment".

After 9704c59a, that sentence is wrong in two ways:
- Malformed records and confirmed unevaluated queues (tag not found, malformed data) now advance the counter.
- The rule now applies only to cycles with unconfirmed commands.

This is the same problem class as REVIEW-3 WR-01. These notices exist as agent instructions, and this one states superseded behavior as current. The general clause "CONTEXT wins on conflict" does not help, because the notice's own "Now" text is what a re-executing agent or a reviewer will quote. `test_cycle_alert_verdict_actions` would catch a code regression, but not a docstring or threat-register rewrite based on this text.

The 91-02, 91-05 and 91-07 preambles also omit the amendment from their decision lists. Their bodies do not restate the D-18 rule, so they do not conflict.

**Fix:** Replace the "Now (D-18 revised): ..." sentence in 91-04 with the amended text already used in 91-01, and add "D-18 scope and amendment" to its decision list. For example: "Now (D-18 revised plus the scope/amendment): in a Partial cycle with unconfirmed commands and nothing accepted, the counter advances on a confirmed command failure, an explicit HTTP 5xx reply, or a confirmed queue configuration/data failure (tag not found, malformed data, malformed records skipped); timeouts, dropped connections and a tag-fetch failure alone leave it unchanged; cycles without unconfirmed commands keep their pre-Phase-91 behavior."

## Info

### IN-01: Dead code left over from the amendment: an unused `queue_problems` property and an always-zero `malformed` term in the unchanged-counter log

**File:** `triggarr/search/outcome.py:143-146,189`; `triggarr/search/scheduler.py:439-446`

**Issue:**
- `CycleAlertVerdict.queue_problems` is never read. `cycle_alert_verdict` recomputes the same sum inline at line 189, so the rule is written in two places, and the copy that would be edited later is the one nothing uses.
- In `_evaluate_cycle_outcome`'s UNCHANGED branch, the `(verdict.malformed, "malformed")` entry can never be non-zero. UNCHANGED now requires `malformed == 0`, because any malformed count advances the counter. The `unevaluated` entry can now only mean couldn't-load-tags queues.

**Fix:**
- Use the property inline: build the verdict's counts first, then call `verdict.queue_problems`. Or drop the property.
- Remove the malformed tuple. Optionally relabel `unevaluated` as "queue(s) skipped (couldn't load tags)" so the log names the actual reason.

### IN-02: Test-matrix gaps and one duplicate case

**File:** `tests/test_outcome.py:1051`; `triggarr/search/outcome.py:184`; `triggarr/db.py:931`

**Issue:**
- `({"timeouts": 1, "unevaluated": 1, "malformed": 0}, UNCHANGED)` is the same case as the row two lines above it, because `malformed=0` is falsy in `_alert_record`. It adds no coverage.
- The upper clamp `min(unevaluated_confirmed, unevaluated)` has no test. Only the negative tamper value (-3) is tested. A record with `unevaluated_confirmed: 5, unevaluated: []` is not covered.
- The new `utcoffset()` branch (a tzinfo that returns `None`) is not exercised. The existing test at `tests/test_db.py:81` passes a plain naive datetime, which the old check also rejected.

**Fix:**
- Replace the duplicate with a useful row, for example `{"timeouts": 1, "unevaluated": 1, "tag_missing": 1}` → ADVANCE (mixed neutral and confirmed).
- Add a tamper test with an oversized `unevaluated_confirmed` and an empty `unevaluated` list, expecting UNCHANGED.
- Add a `ValueError` test with a `tzinfo` subclass whose `utcoffset` returns `None`.

### IN-03: The tally attribute and the record key use opposite word orders for the same concept

**File:** `triggarr/search/outcome.py:241` (`confirmed_unevaluated`), `:369` (`unevaluated_confirmed`); `tests/test_outcome.py:1077`

**Issue:** The tally keeps `confirmed_unevaluated: list[str]`, while the record, verdict and `LastCycleRecord` use `unevaluated_confirmed: int`.

The test `test_tally_unevaluated_defaults_to_unconfirmed` also uses "unconfirmed" to mean "not a confirmed queue failure". In this phase, "unconfirmed" already means "command delivery unknown", so the name is easy to misread.

**Fix:** Rename the tally attribute to `unevaluated_confirmed_queues` (or similar), and rename the test to `test_tally_unevaluated_defaults_to_not_confirmed`.

### IN-04: 91-01's `must_haves` key_link pattern and acceptance grep no longer match the code

**File:** `.planning/phases/91-search-command-delivery-confidence/91-01-PLAN.md:38-39,195`

**Issue:** The plan's key_link pattern and acceptance check both look for `_as_count\(record.get\("unconfirmed"\)\)` in `triggarr/search/outcome.py`. The helper was renamed to the public `as_count` in an earlier round (`outcome.py:177,424`), so a verifier re-running 91-01's must_haves would report a broken link.

The new SUPERSEDED notice covers this plan's behavior changes but not this rename. This was not introduced in this diff; it was found while checking the notice.

**Fix:** Add "the `_as_count` key_link pattern (the helper is now `as_count`)" to the 91-01 superseded list, or update the pattern.

## Set aside (needs ruling)

### SA-01: A malformed tag-list response from the *arr is classed as "couldn't load tags" (neutral), not as malformed data (counts)

**Where:** `triggarr/search/engine.py:924-934,949,965`

**Why excluded:** `_resolve_tag_scope` catches `(httpx.HTTPError, pydantic.ValidationError, ValueError)` together and sets `tag_fetch_ok = False` for all three. A tag list the *arr returned but that failed validation therefore becomes "couldn't load tags" with `confirmed=False`.

The amendment lists "a queue skipped only because tags couldn't be loaded (tag fetch failed)" as neutral, and also lists "a queue skipped because the *arr returned malformed data" as counting. A malformed tag response matches both descriptions. The current code follows the first reading, which matches the existing user-facing reason text. I could not tell from the decision text which reading the owner intended.

**Effect if left as is:** Suppose an *arr keeps returning a corrupt tag list, a tag-scoped queue is skipped every cycle, and the other queue's commands all time out. No alert fires; the only signals are the per-cycle WARNING lines and the card's "couldn't load tags" badge. If the corrupt tag list is a persistent fault, the user is not told through the alert.

**Needs:** An owner ruling: accept the current classification (a tag-list validation failure is uncertainty), or treat `pydantic.ValidationError`/`ValueError` from the tag fetch as a confirmed data failure. The second option would split the catch and give that case a distinct reason string.

---

_Reviewed: 2026-11-30_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
