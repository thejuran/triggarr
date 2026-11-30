---
phase: 91-search-command-delivery-confidence
plan: 06
subsystem: web-templates
tags: [jinja, history, activity-rail, instance-card, tdd]
requires: [91-01, 91-02, 91-05]
provides:
  - "Instance card cycle line shows 'N unconfirmed' only when above zero; unconfirmed-aware detail summary label"
  - "History amber 'unconfirmed' badge with the D-12/D-13 tooltips and an 'Unconfirmed' filter chip"
  - "Activity rail amber dot and pill for both unconfirmed states"
affects: [91-07]
tech-stack:
  added: []
  patterns: ["badge assertions scoped to the row's badge span, not the whole page"]
key-files:
  created: []
  modified:
    - triggarr/templates/partials/cycle_grade.html
    - triggarr/templates/partials/history_results.html
    - triggarr/templates/partials/activity_rail.html
    - tests/test_app_cards.py
    - tests/test_web.py
    - tests/test_activity_rail.py
key-decisions:
  - "Chip visible label is 'Unconfirmed' (capital U, D-14); query value, badge text and rail pill text stay lowercase"
  - "No CSS rebuild: every Tailwind class used is already in output.css (verified by grep)"
requirements-completed: [DELIV-05, DELIV-03]  # backfilled 2026-11-30 from the plan's requirements; each SATISFIED in 91-VERIFICATION.md Requirements Coverage
duration: ~25min
completed: 2026-11-29
---

# Phase 91 Plan 06: Unconfirmed display Summary

The instance card, History page and activity rail now show an unconfirmed search honestly: amber, lowercase "unconfirmed", with the owner's exact tooltips, and the raw `unconfirmed_expired` value is never displayed. No Python production code changed.

## Commits

- 64d0075e test(91-06): card unconfirmed rendering tests
- 6701dd10 feat(91-06): instance card shows unconfirmed count and honest detail label
- 239f27b9 test(91-06): History and activity-rail unconfirmed rendering tests
- 1fd03d2b feat(91-06): unconfirmed badge, tooltips and filter in History and the activity rail

## TDD record (observed)

Task 1 (`tests/test_app_cards.py -k unconfirmed`)
- Pre-change: 6 failed, 4 passed. RED as planned: count appended, all-unconfirmed line, details label singular/plural, plus unevaluated, plus malformed. PASS pins as planned: zero count, legacy record, mixed-failure label, tampered Failed grade.
- Post-change: whole file 100 passed.

Task 2 (`tests/test_web.py tests/test_activity_rail.py -k unconfirmed`)
- Pre-change: 9 failed, 3 passed. RED: badge and tooltip (2 parametrized), never-other-outcome, raw expired value never rendered, filter chip, rail pill and dot, rail expired pill, rail not-gray (2 parametrized). PASS pins: filter returns both states only, resolved-to-grabbed shows green, escaped detail tooltip.
- Post-change: 12 passed.

Plan-end gate: `uv run pytest tests/ -x -q` gave 3836 passed, 1 skipped; `uv run ruff check triggarr/ tests/` gave All checks passed. No existing test was modified. `| safe` count is 0 in all three templates. `triggarr/web/routes.py` untouched.

Not verified: the visual human-check (amber legibility on the dark background, hover tooltips in a browser) is carried to /bm:verify-work; it was not run here.

## Deviations from Plan

None - plan executed as written. The badge/tooltip tests are parametrized over both states, so the pre-change failure count (9) is higher than the plan's test-name count.

## Known Stubs

None.

## Threat Flags

None. T-91-18 (autoescape kept, `| e` on detail, escaped-tooltip test) and T-91-19 (existing `| urlencode`, constant chip value) are mitigated.

## Self-Check: PASSED

All six modified files exist; commits 64d0075e, 6701dd10, 239f27b9, 1fd03d2b exist on the phase branch.
