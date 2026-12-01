# Phase 93 Evidence

Owner decision D-07 accepts this phase on automated tests only, and requires that the same responsiveness test fails on the code as it was before the change and passes on the new code. This file is the record of the failing run; the passing run is added later (see the last section).

## Red run (pre-change handlers)

**Commit the tests were committed at (and run on):** `1d2d83ae5ec5303beb538ed5355aa8c590090df4` (`test(93-03): request-path tests for password offload and the login limit under bursts`). The working tree under `triggarr/` and `tests/` was clean at that commit.

**The sign-in, setup, password-change, password-reset and Basic-auth handlers are the unchanged ones:**
- `git diff ae769b32 --stat -- triggarr/web/middleware.py` prints nothing (the Basic-auth code is untouched).
- `git diff ae769b32 -- triggarr/web/routes.py | grep -c "login_post\|setup_post\|change_password\|reset_confirm_post"` prints 0 (none of the four route handlers changed).
- `grep -c "verify_password(" triggarr/web/routes.py triggarr/web/middleware.py` prints 2 and 1, and `grep -c "hash_password(" triggarr/web/routes.py` prints 3: all five paths still call the blocking functions directly.

**Command:**

```
uv run pytest tests/test_auth_hashing_async.py -q --tb=line -rf -k TestRequestPathOffload
```

How the tests detect the problem: bcrypt is held behind a gate that waits up to 3 seconds. If a handler runs bcrypt on the event loop, the whole server is stuck for that wait, the test cannot send its health request, and the gate records that the loop was blocked. Once the work runs in a worker thread the test releases the gate itself.

Failure reason for 15 of the 16 tests: "event loop was blocked while the password work ran".

| Test | What it checks | Failure observed |
|------|----------------|------------------|
| test_responsiveness_login_health_completes_while_check_in_flight | Health check answers while a sign-in password check is running | event loop was blocked while the password work ran |
| test_responsiveness_setup_health_completes_while_hash_in_flight | Health check answers while first-run setup hashes the new password | event loop was blocked while the password work ran |
| test_responsiveness_change_password_health_completes_during_verify_and_hash | Health check answers during both the current-password check and the new-password hash of a password change | event loop was blocked while the password work ran |
| test_responsiveness_reset_health_completes_while_hash_in_flight | Health check answers while a password reset hashes the new password | event loop was blocked while the password work ran |
| test_responsiveness_basic_auth_health_completes_while_check_in_flight | Health check answers while a Basic-auth password check is running | event loop was blocked while the password work ran |
| test_responsiveness_scheduled_job_runs_while_check_in_flight | A scheduled job (same scheduler class the app uses) runs while a sign-in check is running | event loop was blocked while the password work ran |
| test_responsiveness_real_cost12_login_heartbeat | With a real, ungated cost-12 sign-in, the longest pause of a 1 ms heartbeat stays under half the measured hash time | longest heartbeat pause 0.188 s against a 0.187 s hash: the loop was blocked for the whole check |
| test_responsiveness_basic_auth_flood_never_exceeds_hash_cap | Six simultaneous Basic requests run at most two checks at once while health still answers | event loop was blocked while the password work ran |
| test_login_burst_30_wrong_passwords_at_most_10_checks | 30 simultaneous wrong passwords: 20 are refused at once and only 10 checks run | event loop was blocked while the password work ran |
| test_login_reservation_refused_while_success_in_flight_then_unit_released | A correct sign-in in flight holds a unit of the allowance; others are refused; the unit is returned on success | event loop was blocked while the password work ran |
| test_login_reservation_kept_when_request_cancelled | A request cancelled while its check runs still counts as an attempt | event loop was blocked while the password work ran |
| test_login_burst_with_cancelled_requests_counts_all_and_restores_capacity | Cancelled requests in a burst still count, and capacity comes back afterwards | event loop was blocked while the password work ran |
| test_login_reservation_kept_when_client_disconnects_before_result | A client that disconnects before its correct-password check finishes still counts as an attempt and gets no session cookie | event loop was blocked while the password work ran |
| test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot | Same, for a client that disconnects while waiting for a free hash slot | event loop was blocked while the password work ran |
| test_login_reservation_kept_when_client_disconnects_under_production_middleware_stack | Same as the first disconnect test with the three production middleware layers | event loop was blocked while the password work ran |
| test_login_disconnect_watch_failure_does_not_fail_a_correct_sign_in | If watching for a disconnect fails, a correct sign-in still succeeds and the failure is logged without secrets | event loop was blocked while the password work ran |

Final line of the run: `16 failed, 53 deselected, 1 warning in 68.94s (0:01:08)`

## Pins at the same commit

Command: `uv run pytest tests/test_auth_hashing_async.py -q -k TestRequestPathPins`

Final line: `10 passed, 59 deselected, 1 warning in 6.51s`

These pin behavior that must not change (429 wording and Retry-After, old hashes, wrong passwords, passwords over 72 bytes, simultaneous password changes and resets, and the search-lock structure).

## How to reproduce

1. Export the commit into an empty directory outside the repository: `git archive 1d2d83ae5ec5303beb538ed5355aa8c590090df4 | tar -x -C <empty-directory>`
2. In that directory run `uv sync --extra dev`.
3. Run the command from the Red run section.

No branch switch and no extra git worktree is needed, and nothing is committed from that directory.

## Green run (new handlers)

Filled in by plan 93-05 after plan 93-04 changes the handlers.
