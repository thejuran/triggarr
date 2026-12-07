---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 03
subsystem: testing
tags: [auth, cookies, rate-limit, basic-auth, origin-check]

requires: []
provides:
  - "tests/test_boundary_cookies.py: cookie flags at all six set/clear sites over HTTP and HTTPS and under a sub-path (R5)"
  - "tests/test_boundary_login.py: wrong-username counting, non-ASCII 500 (R9), reset-confirm limiter (R10)"
  - "tests/test_boundary_eviction.py: observations of what the limiter drops at capacity (supports R4c)"
  - "tests/test_boundary_basic.py: unthrottled Basic auth (R8), non-ASCII Basic 500 (R9)"
  - "tests/test_boundary_sec_fetch.py: cross-site POST with no Origin/Referer in four auth modes (R1b)"
affects: [94-05, 94-06, 94-07, 94-08]

key-files:
  created:
    - tests/test_boundary_cookies.py
    - tests/test_boundary_login.py
    - tests/test_boundary_eviction.py
    - tests/test_boundary_basic.py
    - tests/test_boundary_sec_fetch.py
  modified: []

key-decisions:
  - "Reset-confirm limiter (R10) is characterized as documented-not-aligned, per the plan: a 43-character random token makes guessing infeasible and a lockout would block recovery"

requirements-completed: []

duration: 25min
completed: 2026-12-01
---

# Phase 94 Plan 03: Cookie, login, Basic and cross-site characterization Summary

**Five test-only files: cookie flags confirmed correct at all six sites; R8 (unthrottled Basic), R9 (non-ASCII username 500 on both paths) and R1b (cross-site POST without Origin/Referer accepted in all four modes) reproduced as strict-xfail tests. No production change.**

## Per-row results

| Row | Tests | Marked? | Observed today |
|-----|-------|---------|----------------|
| R5 cookies | `test_setup_cookie_flags`, `test_login_cookie_flags`, `test_password_change_cookie_flags`, `test_reset_confirm_cookie_flags`, `test_basic_signin_cookie_flags`, `test_logout_clears_cookie` (each HTTP and HTTPS), `test_basic_signin_ignores_spoofed_forwarded_proto`, `test_sub_path_logout_clears_cookie_set_at_root`, `test_sub_path_basic_signin_cookie_path_is_root` | No (15 pass) | HttpOnly, SameSite=lax, path=/, Max-Age=COOKIE_MAX_AGE; Secure only over HTTPS; spoofed forwarded-proto adds no Secure; logout clears with the same path. Not reproduced: no cookie defect found. |
| RLIM-03 baseline | `test_wrong_username_uses_up_allowance_like_wrong_password`, `test_mixed_wrong_usernames_and_passwords_share_one_allowance` | No | Wrong usernames count (one entry each), 11th is 429 with Retry-After, no password check runs for a wrong username. |
| R9 login | `test_non_ascii_username_is_a_normal_failure` | strict xfail | 500 today. |
| R9 Basic | `test_non_ascii_username_is_a_normal_rejection` | strict xfail | 500 today. |
| R8 | `test_wrong_username_attempts_are_limited` | strict xfail | No limit: the 11th request is still 401. |
| R1b | `test_cross_site_post_without_origin_or_referer_is_rejected[Forms/Basic/External/Disabled]` | strict xfail (4) | 200 in all four modes. |
| R1b correct | header-less POST, same-origin POST with matching Origin, cross-site GET (each x4 modes) | No | 200. |
| R10 | `test_reset_confirm_limiter_is_one_per_interval_per_address` | No | One request per 5 seconds per address (key `confirm_<ip>`), no window; documented, not aligned. |
| R4c mechanism | `test_full_table_drops_the_address_with_the_oldest_first_entry`, `test_used_up_address_gets_a_new_allowance_after_being_dropped` | No, no verdict | Fourth address drops the one with the oldest first entry; a used-up address that is dropped gets a fresh allowance on its next `reserve`. Whether this is reachable in a supported deployment is plan 94-01 Group F. |
| Basic accepted paths | no header, malformed base64, valid credentials (sets cookie), valid API key, non-ASCII password | No | 401 with challenge / 200 as expected. |

## Verification (observed)

- `uv run pytest tests/test_boundary_cookies.py tests/test_boundary_login.py tests/test_boundary_eviction.py -q`: 20 passed, 1 xfailed (R9).
- `uv run pytest tests/test_boundary_basic.py tests/test_boundary_sec_fetch.py -q -rx`: 17 passed, 6 xfailed (R8, R9, R1b x4).
- `--runxfail`: login file 1 failed (non-ASCII), 3 passed; Basic and sec-fetch files 6 failed, 17 passed.
- `uv run ruff check` on the five files: all checks passed.
- `git diff 51c951d5 --stat -- triggarr/`: empty.
- The full suite was not run (plan 94-05 owns it).

## Task Commits

1. Cookie flags and login-form characterization: `4490d219`
2. Basic-auth and cross-site characterization: `183ddebe`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Disabled mode needs credentials configured**
- **Found during:** Task 2
- **Issue:** `AuthConfig(method="Disabled")` has no username, so `needs_setup` returns 401 before the disabled branch.
- **Fix:** All four modes use `_configured_auth(method=mode)`.
- **Cost if wrong:** None; test-only.
- **Commit:** 183ddebe

**2. [Plan wording] Password-check counting patches `routes.verify_password_async`**
- **Issue:** The plan suggested patching `triggarr.auth.bcrypt.checkpw`; the login route calls `verify_password_async`, so that is patched at its point of use. Same observable (zero checks for a wrong username).
- **Cost if wrong:** None; test-only.
- **Commit:** 4490d219

No "not reproduced" results among tests expected to be reproduced.

## Known Stubs

None.

## Self-Check: PASSED

The five test files exist; commits 4490d219 and 183ddebe exist.
