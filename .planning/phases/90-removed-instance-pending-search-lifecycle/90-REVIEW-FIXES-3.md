---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-20
iteration: 3
reviewed_head: a4d6e399151ccb3786447071dce640c805b300ff
diff_base: 177cf0d3de6fa3e5637d35f608624fc84f7b5ce7
depth: standard
files_reviewed: 2
files_reviewed_list:
  - triggarr/db.py
  - tests/test_db.py
findings:
  critical: 0
  warning: 1
  info: 1
  total: 2
status: issues_found
---

# Phase 90: Code Review Report (review after fix round 3)

**Reviewed:** 2026-11-20
**Reviewed head:** a4d6e399151ccb3786447071dce640c805b300ff (diff base 177cf0d3)
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (0 critical, 1 warning, 1 info, 1 set aside)

## Summary

This round reviews the fix for UAT finding F1. The resolved-row trim in
`insert_search_entry` used one shared budget, so a close-out's
`instance_removed` rows (always the oldest resolved rows) were pruned by the
next insert. The fix runs the DELETE twice, once per class: every resolved
outcome other than `instance_removed`, then `instance_removed`. Each class
keeps its newest `max_rows` rows.

What was checked and holds up:

- **SQL and NULLs.** `_NOT_PENDING_SQL` is `COALESCE(outcome,'searched') NOT IN ('searched','partial')`,
  so NULL-outcome rows are pending and excluded before either class filter
  applies. `outcome IS NOT 'instance_removed'` is NULL-safe (true for NULL),
  but NULL rows never reach it because of the AND. `IS` / `IS NOT` against a
  non-NULL literal behave like `=` / `!=` here. The two classes are disjoint
  and together cover every resolved row, so no resolved row escapes both
  budgets and none is counted in both. Checked against SQLite directly: a
  NULL row and a `searched` row survive, an `instance_removed` row is not
  touched by the ordinary-class DELETE.
- **Pending and Legacy rows.** `_LEGACY_PENDING_SQL` is a subset of
  `_PENDING_SQL`, so frozen Legacy rows are pending and excluded by
  `_NOT_PENDING_SQL` in both statements. The close-out UPDATEs exclude
  Legacy rows, so Legacy rows never become `instance_removed`.
- **Injection.** The f-string interpolates the module constant
  `OUTCOME_INSTANCE_REMOVED`, not user input. `max_rows` stays a bound
  parameter.
- **Transaction.** Both DELETEs run inside the existing `try` between the
  INSERT and the single `db.commit()`. A failure in either rolls back the
  INSERT and the other DELETE together (R-08 path unchanged). No new
  commit point was added.
- **Pending cap.** Unchanged. It counts pending rows only and still derives
  from `max_rows`.
- **Grab rate.** The effectiveness query already excludes
  `instance_removed` from numerator and denominator, so keeping more of
  those rows does not change the rate.
- **Close-outs.** `close_out_removed_instance_searches` and the startup
  sweep only UPDATE and commit. They do not prune, so `instance_removed`
  rows are bounded at the next `insert_search_entry`, as before.
- **`max_history_rows = 0`.** Behavior is the same before and after: `LIMIT 0`
  keeps nothing, so every resolved row (now in both classes) is deleted on
  every insert, and the pending cap of `2 * 0 = 0` rejects every new
  search. The fix did not cause this, but the settings text "0 = unlimited"
  is wrong. See SA-01.
- **Tests fail on the old code.** See IN-01 for the run results.

## Warnings

### WR-01: The "max resolved rows" contract is now false in the docstring, Args and settings help text

**File:** `triggarr/db.py:864-869`, `triggarr/db.py:908-909`, `triggarr/templates/settings.html:49`, `triggarr/models/config.py:146`
**Issue:** After this change, the number of resolved rows kept can reach
`2 * max_rows`: up to `max_rows` ordinary resolved rows plus up to
`max_rows` `instance_removed` rows. The text still describes the old
single budget:
- Docstring "Bounds" bullet: "Resolved rows (any outcome but 'searched'/'partial') are trimmed inline after every insert to keep their count <= max_rows."
- Args: "max_rows: Maximum resolved rows to keep."
- Settings UI help: "Max resolved rows kept in search history."
- Config comment: "max resolved rows kept in search_history".

The comment inside the function body is correct, but the docstring above it
contradicts it. The next maintainer, or a test written from the docstring,
will assume total resolved rows ≤ `max_rows`. An operator who sizes the
setting for disk or History length gets up to twice the rows shown in the
UI. With the default of 1000 the effect is small. But the stated
contract is now false, and this function is the reference for the pruning
rules (DEBT-03 / SAFETY-01).
**Fix:** Update the docstring bullet and Args, for example:
```python
        * Resolved rows are trimmed inline after every insert in two
          separate budgets of max_rows each: 'instance_removed' rows, and
          every other resolved outcome. Total resolved rows can therefore
          reach 2 * max_rows. ...
    ...
        max_rows: Rows kept per resolved class (ordinary resolved and
            'instance_removed'). The pending cap is derived as
            ``PENDING_CAP_MULTIPLIER * max_rows``.
```
Adjust the settings help and config comment to match, for example "Max finished searches kept in history (searches closed by an instance removal are kept separately, up to the same number)". The exact wording is a product call. At minimum, the code docstring must stop stating `<= max_rows`.

## Info

### IN-01: The new tests pin the contract and fail on the old code. One edge case (NULL outcome) is not pinned.

**File:** `tests/test_db.py:451-497`, `tests/test_db.py:3367-3393`
**Issue:** I checked by running the new tests against the pre-fix
`triggarr/db.py` (from 177cf0d3) in a scratch copy. Results: all 3 new or changed tests FAIL on the old code, and all 176 tests in `tests/test_db.py` pass on a4d6e399.
- `test_pruning_keeps_instance_removed_rows_out_of_the_ordinary_budget`
  reproduces F1 exactly: 3 pending, 3 resolved, close-out, 3 more inserts.
  Under the old code, the 3 closed rows are the oldest resolved rows and get
  pruned.
- `test_pruning_bounds_instance_removed_rows_by_their_own_budget` pins that
  the new class is still bounded, keeping the newest 3 of 5. It also fails
  on the old code: the `grabbed` insert there takes one slot of the shared
  budget, so only 2 removed rows survive.
- The renamed `test_instance_removed_rows_age_out_within_their_own_budget`
  asserts `closed_id in remaining` after 3 `failed` inserts. That fails on
  the old code.

Not pinned: a NULL-outcome (pending) row surviving both DELETEs. Without it,
a future edit that swaps `_NOT_PENDING_SQL` for a plain `outcome NOT IN (...)`
in either statement would go unnoticed. The `IS NOT` filter would then let
NULL rows be deleted. The existing
`test_pruning_preserves_pending_rows` covers `searched`, not NULL.
**Fix:** Optional. Add one assertion: insert a row with `outcome=None`
(or UPDATE one to NULL), fill both budgets past `max_rows`, and assert the
NULL row survives.

## Set aside (needs ruling)

### SA-01: `max_history_rows = 0` is labelled "unlimited" but deletes all history and blocks all searches

**Where:** `triggarr/templates/settings.html:49` (help text), `triggarr/web/routes.py:658` (form accepts 0), `triggarr/db.py:918` (pending cap) and `triggarr/db.py:977-992` (trim)
**Why excluded:** This bug existed before this fix (old single DELETE also used `LIMIT ?` with 0) and is unchanged by this diff. The fix only extends it to the second class. It is outside the F1 fix scope.
**Effect if left as is:** An operator who follows the UI hint and sets 0 for "unlimited" gets the opposite. SQLite `LIMIT 0` keeps nothing, so every insert deletes every resolved row, `instance_removed` rows included. History shows only pending rows. Also, the pending cap becomes `2 * 0 = 0`, so `pending_count >= 0` is always true. Every new search insert raises `PendingCapExceeded` and logs a WARNING. Search triggering and tracking stop working. The pydantic model (`models/config.py:146`) has no lower bound, so a TOML value of 0 or a negative number gets through too. A negative value means `LIMIT -1`, which is unlimited for the trim, while the cap still rejects everything.
**Needs:** Ruling from the owner: fix now, or backlog. The likely fix: treat `max_rows <= 0` as "no resolved trim" and skip the pending cap, or else remove the "0 = unlimited" text and enforce `ge=1` in the model and the form clamp.

---

_Reviewed: 2026-11-20_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-11-20)

- **WR-01:** fixed in the follow-up wording commit. The `insert_search_entry` docstring, the `max_rows` argument text, the config comment and the Settings help text now describe the separate "Instance removed" budget. The help text wording is the owner's choice: "Max finished searches kept in search history. Searches closed as Instance removed are kept separately, up to the same number."
- **IN-01:** accepted as is. NULL outcomes are pending by `_NOT_PENDING_SQL`, which neither DELETE changes, and existing pending-preservation tests cover that predicate.
- **SA-01:** owner 2026-11-20: backlog. Pre-existing and unchanged by this fix. Recorded in `.planning/backlog/MAINTENANCE.md`.
