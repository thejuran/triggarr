---
phase: 91-search-command-delivery-confidence
reviewed: 2026-11-30T18:26:57Z
depth: standard
review_kind: review-after-fixes (final round under the review stopping rule)
diff_range: 1159b4dd9aee60425c09be7151e977ca2dae88be..4e2fc58c
files_reviewed: 18
files_reviewed_list:
  - triggarr/search/engine.py
  - triggarr/search/outcome.py
  - triggarr/search/scheduler.py
  - triggarr/state.py
  - triggarr/db.py
  - triggarr/templates/partials/app_card.html
  - README.md
  - tests/test_search.py
  - tests/test_outcome.py
  - tests/test_scheduler.py
  - tests/test_queue_malformed_matrix.py
  - tests/test_db.py
  - tests/test_app_cards.py
  - CLAUDE.md
  - .planning/phases/91-search-command-delivery-confidence/91-CONTEXT.md
  - .planning/phases/91-search-command-delivery-confidence/91-REVIEW-4.md
  - .planning/phases/91-search-command-delivery-confidence/91-01-PLAN.md
  - .planning/phases/91-search-command-delivery-confidence/91-04-PLAN.md
findings:
  critical: 0
  warning: 0
  info: 3
  total: 3
  runtime_behavior: 0
  non_runtime: 3
status: issues_found
---

# Phase 91: Code Review Report (final round, after fix round 4)

**Reviewed:** 2026-11-30T18:26:57Z
**Depth:** standard
**Files Reviewed:** 18
**Status:** issues_found (Info only; no RUNTIME-BEHAVIOR findings)

## Summary

I reviewed `git diff 1159b4dd..4e2fc58c` (HEAD 4e2fc58c, clean tree). I checked it against 91-CONTEXT.md § "Review-round decisions", reading the two newest entries as the ruling text: "D-18 corrupt tag list" and "Review stopping rule".

Checks run:
- `uv run pytest tests/ -x -q` on 4e2fc58c: 3968 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.
- `verify conventions --check` on the four changed source files: no findings.
- Mutation checks on a scratch copy built with `git archive` (the repo was not touched):
  - Changing `confirmed=tag_fetch_ok or tag_data_malformed` back to `confirmed=tag_fetch_ok` makes 3 tests fail: both cases of `test_resolve_tag_scope_malformed_tag_list_is_confirmed_with_distinct_reason` and the `advance` case of `test_tag_load_failure_with_timeouts_moves_alert_counter_by_kind`.
  - Removing `, confirmed=True` from all six malformed-data backstops makes all 6 cases of `test_fault_after_partial_processing_keeps_previous_counts` fail, one for each (app, queue) pair.
  - Removing the `malformed` branch from the multi-queue tag badge passes every test (see IN-02).

**The change matches the D-18 corrupt-tag-list decision:**
- `_resolve_tag_scope` (`engine.py:931-952`) now has two catch blocks instead of one.
  - `httpx.HTTPError` covers transport errors, timeouts and `HTTPStatusError`. It keeps the old log line, reason "couldn't load tags", warning kind `fetch_failed`, and `confirmed=False`.
  - `pydantic.ValidationError` and `ValueError` cover a reply that arrived but holds a corrupt tag list. These set `tag_data_malformed`, log "App returned malformed tag data", use warning kind `malformed`, and pass `confirmed=True`.
  - The two catch blocks together cover exactly what the old tuple covered, so no new exception type is caught and none is dropped. A bare catch-all is still not used.
- For the production tag fetch, `get_tags` → `get_json_list` → `response.json()`:
  - A `ValueError` (non-array, `JSONDecodeError`, or `UnicodeDecodeError`) or a `ValidationError` from `Tag.model_validate` can only come from a reply that was received.
  - An HTTP error status raises `HTTPStatusError`, which subclasses `httpx.HTTPError`, so it stays neutral. This matches "no usable reply: transport error, timeout, HTTP error status".
  - The cached resolvers (`scheduler.py:255`, `routes.py:1541`) do not catch exceptions, so the classification reaches `_resolve_tag_scope` unchanged.
- The reason text and warning kind come from fixed strings and flags, never from exception text. Only the log line includes `_sanitize_exc(exc)`. The existing tests still assert that raw exception text ("Expected JSON array", "Expecting value") does not appear.
- In the alert path, a corrupt tag list adds to `unevaluated_confirmed`, so a Partial cycle with unconfirmed commands and nothing accepted advances with `AdvanceReason.QUEUE_PROBLEMS`. The scheduler wording "N queue(s) skipped (tag not found or malformed data)" with the label "search cycle problems" describes it accurately.

**Regressions checked, none found:**
- **Healthy tag list:** when the tag is found the branch is unchanged. "Not found" on a successful fetch still gives `tag '{name}' not found` / `not_found` / confirmed.
- **httpx errors:** they still give "couldn't load tags" and `fetch_failed`. This is pinned for `ConnectError`, `ReadTimeout` and `HTTPStatusError(503)` by `test_resolve_tag_scope_inconclusive_tag_load_stays_unconfirmed`, and the counter outcome by `test_tag_load_failure_with_timeouts_moves_alert_counter_by_kind`.
- **Cycles without unconfirmed commands:** `cycle_alert_verdict` is logically identical. The `queue_problems` local equals the removed property. The `Failed` branch and the reset branch are untouched.
- **Existing card reasons:** the `fetch_failed` and default (`not_found`) template branches are byte-identical. The new `elif` is placed between them, so a legacy or tampered reason still falls through to the `not_found` text as before.
- **Autoescape:** `_jinja_env` has `autoescape=True` (`routes.py:90`). The new branch renders fixed text plus `{{ app.app_label }}`, so it adds no new data into the markup.
- **Persistence/downgrade:** no new record key. `tag_warnings[].reason` gains the value `"malformed"`. An older build reading it falls into the `else` branch and shows "tag '<name>' not found", which is wrong text but does not crash. This only applies to a D-20 rollback, which was accepted.
- **Scheduler UNCHANGED log:** dropping the `malformed` tuple is safe, because UNCHANGED requires `malformed == 0`.

**Security and logging:** the new log line has the same shape as the old one: fixed reason plus `_sanitize_exc(exc)`. No SecretStr handling, URLs or response bodies were touched.

**Previous review (91-REVIEW-4.md at 4a1e60e8): status of findings**

| ID | Status | Evidence |
|----|--------|----------|
| WR-01 (five malformed-data sites unpinned) | **Resolved** | `tests/test_queue_malformed_matrix.py:695` asserts `rec["unevaluated_confirmed"] == 1` in the test parametrized over all six (app, queue) pairs. Mutation: removing all six flags makes 6/6 cases fail. |
| WR-02 (91-04 notice stated the pre-amendment rule) | **Resolved** | `91-04-PLAN.md:49-50` now lists "D-18 scope and amendment" and "D-18 corrupt tag list". Its "Now" sentence states the amended rule, including the malformed tag list and the inconclusive-load distinction. |
| IN-01 (unused `queue_problems`, dead `malformed` log term) | **Resolved** | The property is gone and the scheduler tuple was removed. The optional relabel of `unevaluated` in the UNCHANGED log was not done, which is acceptable because it was optional. |
| IN-02 (test-matrix gaps, duplicate row) | **Resolved** | The duplicate row was removed. The clamp test `test_cycle_alert_verdict_confirmed_count_is_clamped_to_unevaluated_queues` was added. It uses a different shape from the one suggested (99 vs 1 queue → clamps to 1 → ADVANCE), but it does exercise the upper clamp. `test_insert_search_entry_rejects_timezone_without_utc_offset` uses a `tzinfo` whose `utcoffset()` returns `None`, which the old `tzinfo is None` check would have accepted, so it pins the new branch. |
| IN-03 (word-order mismatch) | **Resolved** | The tally attribute is now `unevaluated_confirmed_queues`, and the test is renamed `..._defaults_to_not_a_confirmed_queue_failure`. One older test name, `test_tally_records_confirmed_unevaluated_count_for_active_queues_only` (`tests/test_outcome.py:1067`), still uses the old order. This is cosmetic and not reopened. |
| IN-04 (91-01 `_as_count` key_link) | **Resolved** | The 91-01 notice now says to read every `_as_count` reference, including the verification grep, as `as_count`. |
| SA-01 (corrupt tag list classed as neutral) | **Resolved by owner ruling** | Ruled by "D-18 corrupt tag list" and implemented as described above. Tests cover both sides of the distinction. |

## Narrative Findings (AI reviewer)

Under the stopping rule, each finding below is labeled. None of them is RUNTIME-BEHAVIOR, so none reopens fixes.

## Info

### IN-01: The `_resolve_tag_scope` docstring still says "Both reasons are derived from `tag_fetch_ok`" [NON-RUNTIME]

**File:** `triggarr/search/engine.py:904-905`
**Issue:** The docstring now lists three reasons: "couldn't load tags", "App returned malformed tag data" and "tag '{name}' not found". The next sentence still says "Both reasons are derived from `tag_fetch_ok`". The third reason comes from `tag_data_malformed`. The point of the sentence (reasons never come from exception text) is still true. Only the count and the flag name are stale. This affects documentation only.
**Fix:** "All three reasons are derived from `tag_fetch_ok` / `tag_data_malformed`, never from the caught exception's text ...".

### IN-02: The multi-queue tag badge's new `malformed` branch is not tested [NON-RUNTIME]

**File:** `triggarr/templates/partials/app_card.html:71-72`; `tests/test_app_cards.py:1103-1114`
**Issue:**
- The new card test checks the single-warning branch (lines 60-61).
- The `{% for w in app.tag_warnings %}` branch (lines 71-72) is a separate copy. I deleted it on a scratch copy, and the app-card and web tag tests still passed (44 passed).
- Today both copies are correct. A later edit to only one copy would not be caught.
- This is a missing test, not wrong behavior. If it regressed, a two-queue malformed badge would read "tag '<name>' not found", which is misleading text, but the counter would not change.

**Fix:** Add one case to `test_tag_skip_badge_two_queues_names_both`, or a sibling test, with both warnings set to `"reason": "malformed"`. Assert "malformed tag data from Radarr" appears and "not found" does not.

### IN-03: The expander row's wording starts mid-sentence with a capital and differs from the badge [NON-RUNTIME]

**File:** `triggarr/search/engine.py:853` (reason text); rendered by `triggarr/search/outcome.py:477`
**Issue:**
- The unevaluated reason is shown verbatim as `"{label} queue not evaluated: {reason}"`, which becomes "Missing queue not evaluated: App returned malformed tag data".
- The other reasons in the same position are lowercase and the same style as the badge: "couldn't load tags" and "tag 'x' not found".
- The badge says "malformed tag data from Radarr", but the expander says "App returned ...". This is wording only. The text matches the example given in the decision ("such as 'App returned malformed tag data'"), so I am not grading it above Info.

**Fix (optional):** Use `"app returned malformed tag data"` as the reason string to match the lowercase style of the other reasons. The log assertions in `tests/test_search.py:3294,3297,7663-7665` would need updating. Otherwise, accept it as is.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-11-30T18:26:57Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
