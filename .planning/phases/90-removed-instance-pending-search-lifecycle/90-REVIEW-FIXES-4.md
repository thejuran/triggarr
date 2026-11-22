---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-22
iteration: 4
reviewed_head: d4719c63d8e9c5303904856444fee74e7ace5ec8
diff_base: 177cf0d3de6fa3e5637d35f608624fc84f7b5ce7
depth: standard
files_reviewed: 4
files_reviewed_list:
  - triggarr/db.py
  - tests/test_db.py
  - triggarr/models/config.py
  - triggarr/templates/settings.html
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 90: Code Review Report (review after fix round 4)

**Reviewed:** 2026-11-22
**Reviewed head:** d4719c63d8e9c5303904856444fee74e7ace5ec8 (diff base 177cf0d3)
**Depth:** standard
**Files Reviewed:** 4
**Status:** issues_found (0 critical, 0 warning, 1 info, 0 set aside)

## Summary

This round covers the combined range `177cf0d3..d4719c63` for `triggarr/` and
`tests/`. It contains two commits:

- a4d6e399: the UAT F1 fix (a separate `max_rows` budget for `instance_removed`
  rows in the resolved-row trim) and its regression tests. This was reviewed in
  round 3.
- edd9d948: the round-3 WR-01 wording follow-up.

The current branch tip (5a6f6e9a) has no changes under `triggarr/` or `tests/`
compared with d4719c63, so the results below apply to the reviewed head.

**WR-01 (round 3) is resolved.** Every place that described the old single
budget has been updated, and the new text matches the code:

- `db.py` docstring "Bounds" bullet: now states that `instance_removed` rows have
  a separate budget of `max_rows`, and that resolved rows can reach
  `2 * max_rows` in total. This is correct for the two disjoint DELETEs.
  One leftover phrase remains (IN-01).
- `db.py` Args `max_rows`: "applied separately to 'instance_removed' rows and to
  every other resolved row". Accurate.
- `models/config.py:146` comment: accurate. The line passes ruff's 120-character limit.
- `settings.html:49` help text: "Max finished searches kept in search history.
  Searches closed as Instance removed are kept separately, up to the same number."
  This matches the behavior. "Instance removed" is the label the History page and
  activity rail show for this outcome (`partials/history_results.html:102,160`,
  `partials/activity_rail.html:82`), so operators see the same name in both places.
  The owner chose this wording (round-3 dispositions).
- No other descriptions of the budget need changing. `triggarr/config.py:32` and
  `README.md:167` only show the commented default value with no description. The
  `docs/design/ui-redesign` mockups say "0 keeps everything". That claim belongs to
  the backlogged SA-01 (`max_history_rows = 0`), which this range does not make worse.

**Combined range rechecked.** These results still hold from round 3: the two
outcome classes are disjoint and together cover every resolved row; NULL and
pending outcomes are excluded by `_NOT_PENDING_SQL` in both statements; the
f-string interpolates only the module constant, and `max_rows` stays a bound
parameter; both DELETEs run before the single `db.commit()` inside the R-08
rollback `try`; the pending cap is unchanged. The edd9d948 changes are comments,
docstrings and template text only, so they cannot change behavior. On d4719c63,
`uv run pytest tests/test_db.py -q` passed (176 tests) and `ruff check` on the
changed Python files reported no problems.

SA-01 (`max_history_rows = 0`) is in the backlog by owner decision and is not
re-reported. Nothing in this range makes it worse. IN-01 from round 3 (no test for
a NULL outcome) was accepted as is.

## Info

### IN-01: The docstring bullet still begins with "keep their count <= max_rows" before qualifying it

**File:** `triggarr/db.py:866-869`
**Issue:** The bullet now reads: "Resolved rows (any outcome but
'searched'/'partial') are trimmed inline after every insert to keep their count
<= max_rows, with 'instance_removed' rows on a separate budget of max_rows (so up
to 2 * max_rows resolved rows in total ...)". The second half is correct. However,
the sentence still opens with the exact claim round 3 asked to remove ("must stop
stating `<= max_rows`"), so it says both "count <= max_rows" and "up to
2 * max_rows in total". A careful reader can work out the intended meaning, and no
code or test depends on it. The risk is that a quick reader quotes only the first
clause.
**Fix:** Optional. Reword it so the bound applies to each class, for example:
```python
        * Resolved rows (any outcome but 'searched'/'partial') are trimmed inline after
          every insert in two separate budgets of max_rows each: 'instance_removed'
          rows, and every other resolved outcome (so up to 2 * max_rows resolved
          rows in total; Phase 90 UAT finding F1). ...
```

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-11-22_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-11-22)

- **IN-01:** accepted as is (optional wording). The bullet already states the separate budget and the `2 * max_rows` total in the same sentence; changing it would only move the reviewed PR head for a docstring.
