---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 06
subsystem: auth
tags: [basic-auth, rate-limit, disconnect, eviction, tdd]

requires:
  - phase: 94-05
    provides: verdict table (R4c, R8, R9 reproduced) and owner decisions OD-4, OD-5
  - phase: 93
    provides: AttemptLimiter reserve/release, verify_password_async, watch_client_disconnect
provides:
  - basic_auth_limiter, WarningThrottle, three throttle instances, reset_boundary_state (consumed by 94-08 and 94-10)
  - Basic auth failed-attempt limit with reserve-before-check, 429 refusal and body-safe disconnect watch
  - least-loaded eviction in AttemptLimiter
affects: [94-07, 94-08, 94-10, 94-11, 94-12]

tech-stack:
  added: []
  patterns: [reserve-before-check on a second limiter instance, disconnect watch only after the body was cached]

key-files:
  created: [tests/test_basic_rate_limit.py]
  modified:
    - triggarr/web/rate_limit.py
    - triggarr/web/middleware.py
    - tests/conftest.py
    - tests/test_boundary_basic.py
    - tests/test_boundary_eviction.py
    - tests/test_boundary_realserver.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md

key-decisions:
  - "A request without a Basic header is a plain, never-counted 401 challenge; the 429 carries Retry-After and no WWW-Authenticate"
  - "Disconnect watch starts only after request.body() cached a bounded body (no Transfer-Encoding, Content-Length 0..65536)"

patterns-established:
  - "WarningThrottle: once per key per 300 s, 20 per interval, 1024 keys"

requirements-completed: [RLIM-02]

duration: 55min
completed: 2026-12-01
---

# Phase 94 Plan 06: Basic-auth limiter Summary

**R4c eviction change BUILT (row R4c was `reproduced`; OD-5 exercised). Disconnect mechanism SHIPPED, not the R12 fallback; OD-4 exception applies to chunked bodies and bodies over 64 KiB.**

Basic auth now allows 10 failed attempts per 5 minutes per address on its own counter, counts wrong usernames, answers a non-ASCII username with a counted 401, keeps the unit when the client disconnects before the result, and logs one rate-limited lockout warning.

## Commits

| Commit | Message |
| ------ | ------- |
| dfa020e4 | test(94-06): Basic-auth limit, disconnect rule, body safety and lockout warning (RED) |
| c0ae769c | feat(94-06): Basic-auth limiter instance and warning throttle; keep exhausted records under table pressure |
| f3190bf0 | feat(94-06): Basic auth reserves a failed-attempt unit before its password check |

## RED then GREEN (observed)

RED (`uv run pytest tests/test_basic_rate_limit.py tests/test_boundary_basic.py`): 35 failed, 17 passed, no collection error. Representative failures:
- `test_wrong_username_attempts_are_limited`: `assert 401 == 429`
- `test_non_ascii_username_is_a_normal_rejection`: `assert 500 == 401`
- limiter tests: `ImportError: cannot import name 'basic_auth_limiter' from 'triggarr.web.rate_limit'`; throttle tests: `no attribute 'WarningThrottle'`; spy tests: `assert [] == [1]`.

Passing at RED (characterization, safety net): header-less 401, body-over-cap and chunked body-safety (handler already received bodies), the real-server body tests, eviction tests of unchanged behavior, and the `residual` capacity test (today's rule also drops the oldest equal-load record). `tests/test_boundary_verdicts.py::test_r4c_verdict_agrees_with_its_markers` also failed at RED, as expected, until the R4c resolution was written in the Task 2 commit.

GREEN: after Task 2, throttle/reset/evict/capacity tests (13), eviction and verdict tests (16) and Group F real-server evict tests (10, 0 xfailed) pass; after Task 3, `test_basic_rate_limit.py` + `test_boundary_basic.py`: 52 passed, 0 failed/skipped/xfailed.

## Verification (observed)

- Full suite `uv run pytest tests/ -x -q`: 4401 passed, 1 skipped, 41 xfailed (164 s).
- `uv run ruff check triggarr/ tests/`: All checks passed.
- Task gates: `test_auth_hashing_async/test_auth_routes/test_boundary_login`: 150 passed, 1 xfailed (another row); `test_auth_hashing_async/test_auth_integration/test_middleware/test_boundary_verdicts`: 107 passed.
- `git diff 51c951d5 --stat -- triggarr/` lists only `triggarr/web/rate_limit.py` and `triggarr/web/middleware.py`; `disconnect.py` untouched.

Not verified: nothing skipped. The OD-4 pins hold against the shipped mechanism (watch never started, body byte for byte, unit given back).

## Verdict rows changed (94-VERDICTS.md, Resolution cell only)

- R4c: `fixed (mitigated; residual owner-accepted per OD-5) (plan 94-06)`
- R8: `fixed (plan 94-06); owner-accepted exception per OD-4: no disconnect check for a chunked body or a body over 64 KiB`
- R9: left `pending` (login-form half belongs to 94-07); the Basic half is fixed and tested (`test_non_ascii_username_is_a_normal_rejection`).

Verdict cells and the fail-before evidence were not touched. No R12 row was needed.

## Escalations for 94-11

None. The disconnect mechanism worked body-safely on the raw driver and on a real server with both parsers.

## Deviations from Plan

**1. [Rule 1 - Test bug] Cookie-bypass test expected zero password checks**
- **Found during:** Task 3
- **Issue:** `test_session_cookie_bypasses_the_basic_counter` asserted `gate.started == 0`, but the test's own first, cookie-less correct sign-in legitimately runs one password check.
- **Fix:** assertion changed to `== 1` with a comment; the behavior asserted (cookie requests run no check and are not counted) is unchanged. Included in the Task 3 commit, so the strict "RED tests untouched" diff check shows this one edit.
- **Cost if wrong:** a cookie request that did run a check would not be caught by this line, but `_entries() == 10` and the 200 status still pin it.
- **Commit:** f3190bf0

**2. [Rule 3 - Harness] Form POST over a real server uses a test-only route**
- **Issue:** no real route reads a form without writing configuration.
- **Fix:** `/echo-form` test route on the app instance; real-server body tests cover 2 KiB, 70,000 bytes, generator (chunked) and a form body on h11 and httptools.
- **Cost if wrong:** low; the bodies and parsers are the point, not the route.

## Planner decisions kept
No-header requests are never counted; 429 has Retry-After and no challenge header; warning throttle 1 per address per 300 s, 20 per interval, 1024 keys; more than 10 simultaneous Basic requests from one address can see 429 (to be stated in docs by 94-12).

## Known Stubs
None.

## Threat Flags
None beyond the plan's threat register.

## Self-Check: PASSED
Files and commits dfa020e4, c0ae769c, f3190bf0 exist on `phase-94-auth-boundary-review`.
