---
phase: 91-search-command-delivery-confidence
plan: 03
subsystem: tracking
tags: [tracking, unconfirmed, scheduler, tdd]
requires: [91-02]
provides:
  - "_determine_outcome resolves a watched unconfirmed row with the searched per-app rules; zero-grab expiry becomes unconfirmed_expired"
  - "run_tracking_check counts include unconfirmed_expired"
  - "Scheduler tracking summary counts and logs unconfirmed_expired via .get()"
affects: [91-04]
tech-stack:
  added: []
  patterns: ["one wrapper in _determine_outcome carries the rule; per-app outcome functions untouched"]
key-files:
  created: []
  modified:
    - triggarr/tracking.py
    - triggarr/search/scheduler.py
    - tests/test_tracking.py
    - tests/test_scheduler.py
key-decisions:
  - "Unconfirmed rows are rewritten to 'searched' only for the Sonarr first-partial branch; the stored row keeps its outcome until it resolves"
requirements-completed: [DELIV-03]  # backfilled 2026-11-30 from the plan's requirements; each SATISFIED in 91-VERIFICATION.md Requirements Coverage
duration: ~20min
completed: 2026-11-29
---

# Phase 91 Plan 03: Grab tracking of unconfirmed searches Summary

A watched unconfirmed search is tracked like an accepted one for Radarr, Sonarr and Lidarr (grabbed, Sonarr partial, partial_expired), and ends as `unconfirmed_expired` instead of `unresolved` when nothing downloads. The scheduler summary counts and logs the new state and tolerates results that lack the key.

## Commits

- 6c1486dc test(91-03): unconfirmed tracking tests
- b0f52877 feat(91-03): tracking resolves unconfirmed rows to grabbed or unconfirmed_expired
- 670be4fd test(91-03): tracking summary unconfirmed_expired tests
- fafae707 feat(91-03): tracking summary includes unconfirmed_expired

## Evidence (observed runs)

Task 1
- Baseline (untouched): the two exact-dictionary tests, 2 passed. The grep for exact-dictionary assertions found only those two (tests/test_tracking.py lines 204 and 454).
- RED run (selector `unconfirmed or searched_expiry` plus the two interface tests): 15 failed, 39 passed.
  - RED, failed as planned: `test_radarr_unconfirmed_window_expired_is_unconfirmed_expired`, `test_lidarr_unconfirmed_window_expired_is_unconfirmed_expired`, `test_sonarr_unconfirmed_partial_keeps_grab_ownership`, `test_sonarr_unconfirmed_partial_then_complete_is_grabbed`, `test_sonarr_unconfirmed_partial_window_expired_is_partial_expired`, `test_sonarr_unconfirmed_window_expired_no_grabs_is_unconfirmed_expired` (both cases), `test_unconfirmed_expired_row_not_reprocessed`, and 7 table cases: the six zero-grab expired cases (Radarr, Sonarr, Lidarr, each with missing None and 3) plus `RED-Sonarr-grabs1-missing3-open`.
  - PASS pins, passed before the fix: `test_radarr_unconfirmed_grabbed`, the cutoff grabbed test, `test_radarr_unconfirmed_within_window_no_grab_stays_unconfirmed`, `test_lidarr_unconfirmed_grabbed`, `test_sonarr_unconfirmed_all_episodes_grabbed`, `test_determine_outcome_searched_expiry_still_unresolved` (3 apps), and the 17 `PIN-*` table cases.
  - Interface transition: the two exact-dictionary tests passed untouched in the RED run.
- GREEN: whole `tests/test_tracking.py` 108 passed. In the GREEN commit both expected dicts gained `"unconfirmed_expired": 0` (the only change to those tests).
- The Sonarr non-terminal path was read: it guards on the stored outcome `== "partial"`, and the first-partial result is written through the normal resolution write, so an unconfirmed row reaching "partial" is persisted with its ownership exactly like a searched row. No branch there compares to the literal "searched"; no change needed.

Task 2
- RED run (`-k tracking_summary`): 2 failed (`test_tracking_summary_logs_unconfirmed_expired`, `test_tracking_summary_reports_zero_unconfirmed_expired_for_legacy_result`), 2 passed (the PASS pin `test_tracking_summary_tolerates_result_without_unconfirmed_expired` and the existing identity_skipped test).
- GREEN: `tests/test_scheduler.py tests/test_tracking.py` 217 passed.

Plan-end gate: `uv run pytest tests/ -x -q` gave 3709 passed, 1 skipped; `uv run ruff check triggarr/ tests/` gave All checks passed.

## Deviations from Plan

**1. [Rule 1 - Test bug] Wrong helper signature in the ownership test**
- **Found during:** Task 1 GREEN run
- **Issue:** My `test_sonarr_unconfirmed_partial_keeps_grab_ownership` called `get_owned_grabs(db, [row_id])`; the real signature is `get_owned_grabs(db, *, app, instance_stable_id, series_id)`. In the RED run the test failed anyway at the outcome assertion; after the code fix it failed with a TypeError in the test.
- **Fix:** Called it with the keyword arguments and asserted `(grab_id, history_id)` equals `(10, row_id)`. Test-only change in the GREEN commit.
- **Cost if wrong:** none; a test assertion fixed.
- **Files modified:** tests/test_tracking.py
- **Commit:** b0f52877

**2. Process note:** Bash commands containing a long heredoc and one with a piped sed were blocked by the holdout-guard PreToolUse hook (not bypassed); the edits were made with the Edit tool. No repo content outside the plan was touched.

## Known Stubs

None.

## Self-Check: PASSED

triggarr/tracking.py, triggarr/search/scheduler.py, tests/test_tracking.py, tests/test_scheduler.py and commits 6c1486dc, b0f52877, 670be4fd, fafae707 exist on `phase-91-search-command-delivery-confidence`.
