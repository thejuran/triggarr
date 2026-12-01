# Phase 93 Evidence

Owner decision D-07 accepts this phase on automated tests only, and requires that the same responsiveness test fails on the code as it was before the change and passes on the new code. This file is the record of the failing run; the passing run on the final code is in the green section below, followed by the D-07 evidence table.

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

**Commit the commands were run on:** `2115e298b02150d669e8a31c0d534ae2dfaa8ef3` (the final code at the time of writing). The working tree under `triggarr/` and `tests/` was clean (`git status --porcelain -- triggarr/ tests/` printed nothing). The last handler commits are `2f7b79bd0b29d84fc66d5bbc3f663108a57c368a` and `676eaa17fbe5cc6685e736a0699fde9038fa5937`; the review-driven commits listed in the section below changed `triggarr/auth.py`, `triggarr/web/rate_limit.py`, `triggarr/web/disconnect.py` and the new test file after them. An earlier version of this file recorded the run on `a882e6de` (4158 passed); that run no longer describes the code.

| # | Command | Final line |
|---|---------|-----------|
| 1 | `uv run pytest tests/ -x -q` | `4162 passed, 1 skipped, 38 warnings in 133.20s (0:02:13)` |
| 2 | `uv run ruff check triggarr/ tests/` | `All checks passed!` |
| 3 | `uv run pytest tests/test_auth_hashing_async.py -k responsiveness -q` | `8 passed, 65 deselected, 1 warning in 4.32s` |
| 4 | `uv run pytest tests/test_auth_hashing_async.py -k "cap or cancel" -q` | `23 passed, 50 deselected, 1 warning in 7.95s` |
| 5 | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_routes.py -k "rate or reserv or burst or disconnect" -q` | `51 passed, 96 deselected, 2 warnings in 19.00s` |
| 6 | `uv run pytest tests/test_auth_helpers.py tests/test_auth_routes.py tests/test_auth_middleware.py tests/test_auth_integration.py tests/test_reset.py -q` | `169 passed, 38 warnings in 28.46s` |
| 7 | `git diff ae769b32 --stat -- tests/` | one file: `tests/test_auth_hashing_async.py | 1476 +` (new file, insertions only) |
| 8 | `git diff 1d2d83ae --stat -- tests/` (the commit the red run used) | one file: `tests/test_auth_hashing_async.py | 81 +++++-` (79 insertions, 2 deletions) |
| 9 | `timeout 120 .venv/bin/python -c "import os,sys; os.cpu_count=lambda:1; import pytest; sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/test_auth_hashing_async.py']))"` (host reported as 1 CPU) | `73 passed, 1 warning in 22.72s` |

Command 8 is not empty any more. The only two deleted lines are the module's autouse reset fixture header and docstring, which were rewritten (it now also pins a two-core host, see commit `090d4b54`); no line of the 16 red-run request tests was removed or changed, and the added lines are the later regression tests and the fixture. So the 16 tests recorded failing in the red section are the same tests that now pass, running under a fixture that sets the CPU count. Command 7 shows no existing test file was edited in this phase. Command 9 shows the whole file also passes when the host reports one CPU (the cap is then 1; the 2-slot tests pin two cores themselves).

Result of each `TestRequestPathOffload` test now (red table above for the same tests on the old handlers):

| Test | Red (pre-change) | Green (final) |
|------|------------------|---------------|
| test_responsiveness_login_health_completes_while_check_in_flight | failed | passed |
| test_responsiveness_setup_health_completes_while_hash_in_flight | failed | passed |
| test_responsiveness_change_password_health_completes_during_verify_and_hash | failed | passed |
| test_responsiveness_reset_health_completes_while_hash_in_flight | failed | passed |
| test_responsiveness_basic_auth_health_completes_while_check_in_flight | failed | passed |
| test_responsiveness_scheduled_job_runs_while_check_in_flight | failed | passed |
| test_responsiveness_real_cost12_login_heartbeat | failed | passed |
| test_responsiveness_basic_auth_flood_never_exceeds_hash_cap | failed | passed |
| test_login_burst_30_wrong_passwords_at_most_10_checks | failed | passed |
| test_login_reservation_refused_while_success_in_flight_then_unit_released | failed | passed |
| test_login_reservation_kept_when_request_cancelled | failed | passed |
| test_login_burst_with_cancelled_requests_counts_all_and_restores_capacity | failed | passed |
| test_login_reservation_kept_when_client_disconnects_before_result | failed | passed |
| test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot | failed | passed |
| test_login_reservation_kept_when_client_disconnects_under_production_middleware_stack | failed | passed |
| test_login_disconnect_watch_failure_does_not_fail_a_correct_sign_in | failed | passed |

All 16 pass inside commands 1 and 3 to 5 and in command 9 (the offload class is in `tests/test_auth_hashing_async.py`); the 10 `TestRequestPathPins` tests pass in the full suite as well.

## Review-driven changes after execution

The phase-end review found and fixed issues after the plans were executed. The code is final at `2115e298`; the final BM review, Codex pass and vibe-check on this final head are still pending and are not claimed here. Earlier records: `93-REVIEW.md` (BM, on `924123aa`), Codex pass `codex/924123aa9937-phase-a1.*` (complete, one low finding on a plan grep), `93-REVIEW-FIX1.md` (BM on `2d36952d..20c6e8a1`, WR-01 resolved), and vibe-check deep-review passes 1-3 (pass 1 found the slot leak, reproduced; pass 2 confirmed it resolved and found the single-core test hang, reproduced; pass 3 clean, Codex approve).

- `4456cc84`: hash-slot leak on cancellation fixed by replacing the anyio `CapacityLimiter` with a private per-loop `_HashSlots` in `triggarr/auth.py`, plus regression tests.
- `20c6e8a1`: one test pinned to two slots so it no longer hangs on a single-core host.
- `9d2aa511`: `rate_limit.py` docstring reworded: the Basic-auth limiter arrives in Phase 94.
- `71f7de31`: `_HashSlots.release()` raises on over-release instead of silently raising the cap, with a test.
- `090d4b54`: module autouse fixture pins a two-core host so the 2-slot tests do not depend on the machine.
- `2115e298`: `ClientDisconnectWatch.aclose()` lets an outer cancellation propagate, with a test.

Plan 93-01's must-haves that name the anyio `CapacityLimiter` and `acquire_on_behalf_of` were superseded by `_HashSlots` in `4456cc84` for correctness; HASH-03 (a bounded number of simultaneous password checks) still holds. The plan file is left unedited as history.

## D-07 evidence table

| Item | Tests | Failed on the old code | Passes on the final commit |
|------|-------|------------------------|----------------------------|
| Responsiveness | The eight `test_responsiveness_*` tests (sign-in, setup, password change, password reset, Basic auth, a scheduled job, a real cost-12 sign-in heartbeat, and the Basic-auth flood). They use event ordering and a heartbeat ratio measured in the same run on a real cost-12 check, with no fixed time limit. | Yes: all eight failed on the unchanged handlers at `1d2d83ae5ec5303beb538ed5355aa8c590090df4` (red section above). | Yes (command 3: 8 passed; also in command 1). |
| Cap | `test_hash_cap_*` (never more than 2 at once, shared by hash and verify, 1 on a single core, per event loop, default thread pool unaffected), `test_cancel_*` (a cancelled request keeps its slot until its hash returns; capacity fully restored after a burst with cancellations), and `test_responsiveness_basic_auth_flood_never_exceeds_hash_cap` (six simultaneous Basic requests, at most two checks at once, health still answers). The cap is 2, or 1 on a single core. The cap is enforced by a private per-event-loop `_HashSlots` in `triggarr/auth.py` (it replaced the anyio `CapacityLimiter`, commit `4456cc84`): a slot is taken by the caller, handed to the worker, and returned only when the hash call returns, so a cancelled request keeps its slot until its hash is finished. The first form, which gave the limiter to the thread call, was observed failing the three slot-lifetime tests (test commit `92ded700ba20ff003ee45959da4e2ccabdb6eea5`, observed in the 93-01 summary: slot count 1 instead of 2, 4 checks at once instead of 2). The phase-end review then found that a cancellation arriving during slot acquisition could leak a slot for good (reproduced); `4456cc84` fixes it and adds `test_cancel_right_after_first_checkpoint_does_not_leak_slots` and `test_cancel_after_slot_handed_to_waiter_passes_it_on`, which fail without the fix. `71f7de31` makes `_HashSlots.release()` raise on over-release instead of raising the cap, with its own test. The final tests pass on the final form. | Yes for the slot-lifetime tests (against the first form) and the two leak regression tests (against the unfixed limiter); the Basic-auth flood test failed on the unchanged handlers. | Yes (command 4: 23 passed; the flood test is in command 3). |
| Burst | `test_login_burst_30_wrong_passwords_at_most_10_checks` (30 at once, 10 checks run, 20 refused before any check finished); `test_login_reservation_success_refunds_only_its_own_unit` (9 failures, a success, then a failure is not refused); `test_login_reservation_refused_while_success_in_flight_then_unit_released`; the cancelled-request tests (`..._kept_when_request_cancelled`, `..._with_cancelled_requests_counts_all_and_restores_capacity`); the disconnect tests (`..._kept_when_client_disconnects_before_result`, `..._while_queued_for_a_slot`, `..._under_production_middleware_stack`): the client goes away during a correct-password check, the request is not cancelled, the attempt stays counted and the hash slots are all free afterwards. These were also observed failing on the allowance count before the disconnect handling was added (93-04 summary). The wait-time tests for D-04 and D-05: `test_reservation_retry_after_from_earliest_entry_when_inflight_is_oldest`, `..._when_failure_is_oldest`, `test_reservation_retry_after_never_understates`, and `test_rate_limit_response_wording_and_retry_after_round_up`. | Yes for the request-level tests (red section); the success-refund pin passed before and after by design. | Yes (command 5: 51 passed; also in command 1). |
| Compatibility | Command 6 (the existing auth suites) passes with those files unmodified (command 7). The `TestRequestPathPins` `test_compat_*` pins (pre-change hash still signs in, wrong passwords rejected on every path, over-72-byte behavior on every path, concurrent password changes and resets only one wins, password work stays inside the search lock). The two 429 assertions in `tests/test_auth_routes.py` named in D-06 pass unmodified. | Not applicable: the pins passed on the old handlers and still pass (10 passed in the red section's pin run). | Yes (commands 1 and 6). |

## Not covered by this phase's evidence

- Built-image verification is Phase 95 (COMPAT-01, COMPAT-02), by owner decision D-07.
- Failed-attempt limiting of Basic-auth requests is Phase 94 (RLIM-02). Until then the Basic path is faster to answer but has no failure limit, which is why the Phase 93 PR is held from merging (see 93-MERGE-HOLD.md).

## Known limits

A disconnect is only acted on when the server is told about it. If it arrives in the same instant as the result, or a reverse proxy keeps its connection to the app open after its own client has left, the attempt is treated as delivered. It is refunded only when the password was correct, and the party that left receives neither the result nor a session (threat T-93-34 in plan 93-04, accepted).

## Known behavior kept as it was

- First-run setup with a password over 72 bytes ends in a server error (HTTP 500) today, as observed and pinned in plan 93-03 (`test_compat_over_72_bytes_behaves_as_today_on_every_path`). HASH-02 requires this to stay unchanged in this phase; changing it to a friendly message is an owner decision, not part of this phase.
- On the other paths a password over 72 bytes is handled as before: sign-in and Basic auth reject it as wrong, password change reports the current password as incorrect (or the new one as too long), and reset reports it as too long.
