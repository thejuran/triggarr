---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 07
subsystem: auth
tags: [hash-slots, disconnect, login, tdd, sa-01]

requires:
  - phase: 94-06
    provides: Basic-auth limiter; R9 Basic half fixed, login half left pending
  - phase: 93
    provides: _HashSlots, verify_password_async, watch_client_disconnect
provides:
  - PasswordCheckAborted and the abort_if hook on verify_password_async / _run_bounded
  - login_post that skips the password check for a client that left while queued (SA-01), and compares usernames as bytes (R9)
affects: [94-11, 94-12]

key-files:
  modified:
    - triggarr/auth.py
    - triggarr/web/routes.py
    - tests/test_auth_hashing_async.py
    - tests/test_boundary_login.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md

key-decisions:
  - "abort_if is evaluated once, after the slot is obtained and before the thread starts; the slot is released before PasswordCheckAborted is raised (and when abort_if itself raises)"
  - "The aborted login keeps its reservation (no release, no finally) and returns 400 with one fixed info log line"

requirements-completed: []
completed: 2026-12-01
---

# Phase 94 Plan 07: SA-01 login abort and non-ASCII username Summary

**A login whose client disconnected while queued for a hash slot now runs no bcrypt check, hands its slot straight on, and stays counted as a failed attempt; a non-ASCII username on the login form is an ordinary counted failure instead of a 500.**

## Commits

| Commit | Message |
| ------ | ------- |
| a7273d16 | test(94-07): abort a disconnected login before its password check; non-ASCII username (RED) |
| b554cd5e | test(94-07): fix racy slot-count assertion in the abort_if queue test |
| 4388c6df | feat(94-07): skip the password check for a login whose client left while queued (SA-01) |

## RED then GREEN (observed)

Baseline before edits: `tests/test_auth_hashing_async.py` 73 passed.

RED (`pytest tests/test_auth_hashing_async.py tests/test_boundary_login.py`): 8 failed, 76 passed, no collection error.
- `test_abort_if_true_raises_...`, `test_abort_if_is_evaluated_only_after_a_slot_is_handed_over`: `ImportError: cannot import name 'PasswordCheckAborted'`
- `test_abort_if_false_matches_no_abort_if`, `test_abort_if_error_propagates_...`: `TypeError: verify_password_async() got an unexpected keyword argument 'abort_if'`
- `test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot`: `assert 3 == 2` (a third check started)
- `test_login_aborted_request_hands_its_slot_to_the_next_waiter`: `assert 4 == 3`
- `test_non_ascii_username_is_a_normal_failure`, `test_non_ascii_username_never_reaches_the_password_check`: `assert 500 == 200`

The connected-client test (`test_login_queued_client_still_connected_is_checked_as_before`) passed at RED, as expected (characterization of unchanged behavior).

GREEN: both files 84 passed; task-end gate (`test_auth_routes`, `test_reset`, `test_auth_integration`, `test_basic_rate_limit`, `test_boundary_verdicts`) 168 passed.

Plan-end: `uv run pytest tests/ -x -q` 4409 passed, 1 skipped, 40 xfailed (160 s); `uv run ruff check triggarr/ tests/` all checks passed; `tests/audit_lock_coverage.py` exit 0; `disconnect.py` diff vs 51c951d5 empty.

## Verdict rows changed

R9: Resolution `pending` -> `fixed (plans 94-06 and 94-07)` (Verdict cell stays `reproduced`).

## Deviations from Plan

**1. [Rule 1 - Test bug] RED test edited after the RED commit**
- **Found during:** Task 2 plan-end gate (one full-suite run failed once, passed on rerun and in 5 repeated file runs)
- **Issue:** `test_abort_if_is_evaluated_only_after_a_slot_is_handed_over` asserted `calls == [2]`; the other holder can finish before the third task runs, so the count may be 1. The test was wrong, not the implementation.
- **Fix:** assert one call and `borrowed_tokens >= 1` (separate `test(94-07)` commit b554cd5e, before the feat commit). The plan's check that no test diff follows the latest `test(94-07)` commit still holds.
- **Cost if wrong:** a racy assertion would flake the suite; relaxed assertion still proves the hook ran only after a slot was handed over.

**2. Tests landed in the test files of the plan as named; the acceptance count "at least 6 failed" was met (8).**

## Notes

- RLIM-03 not marked complete: its text also requires the wrong-username timing difference to be documented, which plan 94-12 does. Behavior is delivered on both the login form (this plan) and Basic auth (94-06).
- Follow-up for the owner (94-12): passing `abort_if` on the Basic path is not built; Basic keeps its unit when a result cannot be delivered (94-06).
- Escalations for 94-11: none.

## Known Stubs

None.

## Threat Flags

None. The new log line is fixed text with no address, username or password.

## Self-Check: PASSED

Commits a7273d16, b554cd5e, 4388c6df exist; modified files present; full suite and lint green as above.
