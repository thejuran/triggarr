---
phase: 91-search-command-delivery-confidence
plan: 02
subsystem: database
tags: [history, unconfirmed, pending-rule, grab-rate, tdd]
requires: [91-01]
provides:
  - "OUTCOME_UNCONFIRMED, OUTCOME_UNCONFIRMED_EXPIRED, UNCONFIRMED_OUTCOMES, _UNCONFIRMED_OUTCOMES_SQL in triggarr/db.py"
  - "'unconfirmed' in PENDING_OUTCOMES (tracked, never pruned, counted by the pending limit, closed on instance removal)"
  - "unconfirmed_expired is a finished outcome"
  - "Grab rate excludes unconfirmed and unconfirmed_expired rows; History filter 'unconfirmed' returns both"
affects: [91-03, 91-04]
tech-stack:
  added: []
  patterns: ["new pending states join the single PENDING_OUTCOMES tuple; no new literal lists"]
key-files:
  created: []
  modified:
    - triggarr/db.py
    - tests/test_db.py
key-decisions:
  - "Watched unconfirmed rows count toward and are bounded by the pending limit (cap guard now 'if outcome in PENDING_OUTCOMES')"
requirements-completed: [DELIV-03]  # backfilled 2026-11-30 from the plan's requirements; each SATISFIED in 91-VERIFICATION.md Requirements Coverage
duration: ~25min
completed: 2026-11-29
---

# Phase 91 Plan 02: Unconfirmed History states in the database layer Summary

The database treats `unconfirmed` as pending through the shared rule and `unconfirmed_expired` as finished, keeps both out of the grab rate, and expands the History `unconfirmed` filter to both states. No schema migration (outcome is free text).

## Commits

- a6262700 test(91-02): unconfirmed pending-rule and cap tests
- 55f9b659 feat(91-02): unconfirmed joins the shared pending rule and the pending limit
- 76472947 test(91-02): unconfirmed stats and filter tests
- b2759494 feat(91-02): grab rate excludes unconfirmed rows; History filter covers both states
- a1489f34 style(91-02): fix lint in unconfirmed tests (two ruff findings in the new tests: import order, one long line)

## Evidence (observed runs)

Task 1 (selector `-k "unconfirmed or pending_predicate_constants or legacy_cutover_never"`)
- Pre-fix: 8 failed, 4 passed.
  - RED (failed before, pass after): `test_pending_predicate_constants` (tuple assertion), `test_unconfirmed_row_is_trackable`, `test_unconfirmed_rows_are_never_pruned`, `test_unconfirmed_insert_rejected_when_pending_cap_reached`, `test_unconfirmed_rows_count_toward_pending_cap_for_searched_inserts`, `test_unconfirmed_cap_is_scoped_per_instance` (stable-ID and name-mode cases), `test_removed_instance_close_out_covers_unconfirmed_rows`.
  - PASS pins (passed before and after): `test_unconfirmed_expired_row_is_not_trackable`, `test_unconfirmed_expired_rows_are_pruned_with_resolved_budget`, `test_unconfirmed_expired_rows_do_not_count_toward_pending_cap`, `test_legacy_cutover_never_marks_new_unconfirmed_rows_legacy`.
- Post-fix verify: `-k "unconfirmed or pending or cap or prune or close_out or legacy"` 71 passed; `test_removed_instance_lifecycle.py` + `test_tracking.py` 75 passed.
- Greps: `if outcome in PENDING_OUTCOMES` 1, `if outcome == "searched"` 0, single-quoted `'unconfirmed'` outside comments 0.

Task 2 (selector `-k unconfirmed`)
- Pre-fix: 7 failed (cases), 20 passed.
  - RED: `test_unconfirmed_rows_left_out_of_grab_rate`, `test_unconfirmed_only_rows_give_no_grab_rate` (Radarr, Sonarr, Lidarr), `test_unconfirmed_rows_excluded_per_instance_view`, `test_unconfirmed_sonarr_precutover_rows_do_not_trip_rate_historical_flag`, `test_history_filter_unconfirmed_includes_expired`.
  - PASS pins: `test_unconfirmed_resolved_to_grabbed_counts_in_grab_rate`, `test_unconfirmed_resolved_to_partial_expired_counts_in_grab_rate`, `test_time_to_grab_unaffected_by_unconfirmed_rows`, `test_history_filter_other_outcomes_exclude_unconfirmed` (six filter values).
- Post-fix: `-k unconfirmed` 27 passed; `tests/test_db.py tests/test_stats_health.py tests/test_removed_instance_lifecycle.py` 237 passed (the latter two unmodified). `_UNCONFIRMED_OUTCOMES_SQL` appears 3 times.

Plan-end gate: `uv run pytest tests/ -x -q` gave 3654 passed, 1 skipped. `uv run ruff check triggarr/ tests/` first reported 2 findings in the new tests, fixed in a1489f34, then All checks passed (`tests/test_db.py` re-run: 203 passed).

## Deviations from Plan

None in behavior. The module-level import block of tests/test_db.py was not touched in the test commits, as required.

## Notes

- Requirements were not marked complete: DELIV-03 spans later plans, marked at phase verification.
- Parametrized cases are counted as separate test cases in the failure counts above.

## Known Stubs

None.

## Self-Check: PASSED

triggarr/db.py, tests/test_db.py and commits a6262700, 55f9b659, b2759494, a1489f34 exist on `phase-91-search-command-delivery-confidence`.
