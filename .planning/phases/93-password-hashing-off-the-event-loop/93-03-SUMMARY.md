---
phase: 93-password-hashing-off-the-event-loop
plan: 03
subsystem: auth
tags: [tdd, red, request-level-tests, asyncio, rate-limiting]
requires: [93-01, 93-02]
provides:
  - tests/test_auth_hashing_async.py TestRequestPathOffload (16 tests, RED on the unchanged handlers)
  - tests/test_auth_hashing_async.py TestRequestPathPins (10 tests, pass before and after)
  - 93-EVIDENCE.md red run with commit and reproduction recipe
affects: [93-04, 93-05]
tech-stack:
  added: []
  patterns: [bcrypt gated by threading.Event to detect a blocked loop, raw ASGI call to deliver http.disconnect without cancelling]
key-files:
  created: [.planning/phases/93-password-hashing-off-the-event-loop/93-EVIDENCE.md]
  modified: [tests/test_auth_hashing_async.py]
key-decisions:
  - "Test files only; no production file or existing test file touched"
requirements-completed: []
duration: ~35 min
completed: 2026-11-30
---

# Phase 93 Plan 03: Request-path tests (RED) Summary

Request-level tests for all five password paths, the login limit under bursts, cancellation and client disconnect, committed alone and recorded failing on the unchanged handlers; plan 93-04 makes them pass. Requirement IDs (HASH-01..03, RLIM-01) are not marked complete here: the behavior lands in 93-04.

## Commits
- 1d2d83ae5ec5303beb538ed5355aa8c590090df4 test(93-03): request-path tests for password offload and the login limit under bursts
- 5912e4eb docs(93-03): record red run of request-path tests on pre-change handlers

## Results (observed)

- `uv run pytest tests/test_auth_hashing_async.py -q --tb=line -rf -k TestRequestPathOffload`: **16 failed** (68.9 s). 15 fail on the assertion "event loop was blocked while the password work ran" (the gate's wait froze the loop on today's handlers, which is the intended reason). `test_responsiveness_real_cost12_login_heartbeat` fails on the gap ratio: largest heartbeat gap 0.188 s against a 0.187 s hash.
- `-k TestRequestPathPins`: **10 passed** on the unchanged handlers (including the observed result for a 73-byte password on first-run setup: a 500 server error, pinned as it is today).
- Everything else: `uv run pytest tests/ -q --deselect tests/test_auth_hashing_async.py::TestRequestPathOffload` = 4142 passed, 1 skipped, 16 deselected. So all pre-existing tests (including plans 93-01 and 93-02) still pass.
- `uv run ruff check triggarr/ tests/`: clean.
- The full suite is intentionally not green at the end of this plan: exactly the 16 `TestRequestPathOffload` tests fail until plan 93-04.

## Checks against acceptance criteria
- Collect counts: 2 classes; 16 offload tests; 10 pins; 4 disconnect tests; 8 responsiveness tests; `TestClient(` count 0; `http.disconnect` appears in non-comment code.
- The four disconnect tests never call `.cancel(` (read the four functions and grepped the span: 0 matches); they deliver a real `http.disconnect` message and await the app task to its normal end.
- `git diff ae769b32 --stat -- tests/` lists only `tests/test_auth_hashing_async.py`; `git diff 1d2d83ae HEAD --stat -- triggarr/ tests/` is empty; `git status --porcelain -- triggarr/ tests/` empty after the commit; `middleware.py` and the four route handlers unchanged from ae769b32.
- 93-EVIDENCE.md: has the four required headings, 16 test names with reasons, first SHA is the `test(93-03)` commit, no `$2b$` text, tracked.

## Deviations from Plan

**1. [Minor] Hash literal convention**
- `_PRE_V215_HASH` is a literal `$2b$12$` hash of a fake test password. No existing test file uses a complete literal hash (only `$2b$12$dummy` stubs), so there was no convention to follow; no secret scanner flagged it (full suite passes).
- Cost if wrong: a stricter scanner later would require the constant to be generated at import instead.

**2. [Minor] Pin for 9 wrong logins uses real requests**
- Kept as written (11 real cost-12 checks, a few seconds). No behavior difference; noted only for runtime.

## Known Stubs
None.

## Threat Flags
None. Test code and an evidence file only.

## Self-Check: PASSED
Test file and EVIDENCE file exist; both commits exist; STATE.md and ROADMAP.md untouched; no production or existing test file modified.
