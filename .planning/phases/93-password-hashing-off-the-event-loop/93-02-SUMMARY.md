---
phase: 93-password-hashing-off-the-event-loop
plan: 02
subsystem: auth
tags: [rate-limiting, reservation, asyncio]
requires: [93-01]
provides:
  - triggarr/web/rate_limit.py AttemptLimiter and AttemptReservation
  - routes._login_limiter, _reserve_attempt, _release_attempt
affects: [93-04, 94]
tech-stack:
  added: []
  patterns: [synchronous reserve (check plus append in one step), own-entry release]
key-files:
  created: [triggarr/web/rate_limit.py]
  modified: [triggarr/web/routes.py, tests/test_auth_hashing_async.py]
key-decisions:
  - "Limiter lives in a neutral module so Phase 94 middleware can reuse it with a separate instance without importing routes"
  - "No unique-timestamp tiebreak; equal-timestamp entries are interchangeable"
requirements-completed: [RLIM-01]
duration: ~20 min
completed: 2026-11-30
---

# Phase 93 Plan 02: Reservation limiter Summary

A reusable `AttemptLimiter` whose `reserve` checks the allowance and takes a unit in one synchronous step, with `release` refunding only the caller's own unit; the existing login limiter helpers now delegate to one instance.

## Commits
- 7cf631c1 test(93-02): reservation limiter unit tests (RED)
- 55dd8ed5 feat(93-02): attempt limiter with atomic reserve and own-entry release
- d7fe78cf test(93-02): login limiter delegation tests (RED)
- 6590052c feat(93-02): login limiter helpers delegate to AttemptLimiter

## Test classes (before -> after)
- Task 1: all 19 cases (15 tests, one parametrized x5) RED (ModuleNotFoundError) -> pass. The 20 tests from plan 93-01 passed throughout.
- Task 2: 4 new tests RED (AttributeError) -> pass. PASS pins (test_auth_routes.py, test_reset.py: 106 tests) green before and after, unmodified.

Final gate: `uv run pytest tests/ -x -q` = 4132 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.

## Deviations from Plan

**1. [Minor] Constructor assignment grep**
- The acceptance grep `self.failures = ` expects a plain assignment; the code uses an annotated one (`self.failures: dict[...] = {}`), still assigned once and never rebound.
- Cost if wrong: none; check is cosmetic.

## Known Stubs
None.

## Threat Flags
None. `login_post` is unchanged; the new helpers are not yet called by it (plan 93-04).

## Self-Check: PASSED
rate_limit.py exists; four commits exist; STATE.md and ROADMAP.md untouched; no existing test file modified; neither rate_limit.py nor middleware.py imports routes.
