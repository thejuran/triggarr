---
phase: 93-password-hashing-off-the-event-loop
plan: 04
subsystem: auth
tags: [tdd, green, asyncio, rate-limiting, disconnect-watch]
requires: [93-01, 93-02, 93-03]
provides:
  - triggarr/web/disconnect.py (ClientDisconnectWatch, watch_client_disconnect)
  - login_post reserving allowance before an off-loop check
  - setup, change, reset and Basic auth awaiting the async wrappers
affects: [93-05, 94]
tech-stack:
  added: []
  patterns: [reserve-then-release-on-delivered-success, background receive() watch for disconnect]
key-files:
  created: [triggarr/web/disconnect.py]
  modified: [triggarr/web/routes.py, triggarr/web/middleware.py]
key-decisions:
  - "A failed disconnect watch counts as client-not-gone; logged once with the leaf exception type name only"
  - "Disconnected-but-correct login returns an empty 400, keeps its unit, issues no cookie"
requirements-completed: [HASH-01, HASH-02, HASH-03, RLIM-01]
duration: ~25 min
completed: 2026-11-30
---

# Phase 93 Plan 04: Five password paths off the event loop Summary

Login, first-run setup, password change, password reset and Basic auth now await the bounded bcrypt offload, and the login form reserves its attempt before the check and refunds only a delivered success.

## Commits
- 2f7b79bd feat(93-04): login reserves its attempt before an off-loop password check (routes.py, disconnect.py)
- 676eaa17 feat(93-04): setup, password change, reset and Basic auth hash off the event loop (routes.py, middleware.py)

## Results (observed)
- Start state (from 93-03 / 93-EVIDENCE.md): 16 `TestRequestPathOffload` failing. After: all 16 pass; `TestRequestPathPins` 10 pass.
- Task 1 gate: 22 selected tests pass; `test_auth_routes.py`, `test_reset.py`, `test_auth_integration.py` 109 passed, unmodified.
- Intermediate observation (uncommitted state, success branch refunding whenever the password was correct): the three `..._kept_when_client_disconnects_...` tests failed on the allowance count (`assert 0 == 1`); the watch-failure test passed. After adding the disconnected branch all four pass.
- Task 2 gate: 239 passed across the auth, middleware, reset and lock-coverage tests; `tests/audit_lock_coverage.py` exits 0 (8/8 covered).
- Plan-end gate: `uv run pytest tests/ -x -q` = 4158 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.
- No sync `verify_password(` / `hash_password(` call remains in routes.py or middleware.py. No test file changed in this plan.

## Deviations from Plan
None. Plan executed as written. The new "result not delivered" info line is the one the plan specified.

## Known limit (T-93-34, accepted)
The server only acts on a disconnect it has been told about. A disconnect arriving at the same instant as the result, or held open by a reverse proxy, can still refund a correct-password attempt, but that client never receives the result or cookie, so no extra guess is gained.

## Known Stubs
None.

## Threat Flags
None beyond the plan's threat model. Basic auth still has no failed-attempt limit (RLIM-02, Phase 94; merge hold D-01..D-03).

## Self-Check: PASSED
disconnect.py exists; both commits exist; STATE.md and ROADMAP.md untouched.
