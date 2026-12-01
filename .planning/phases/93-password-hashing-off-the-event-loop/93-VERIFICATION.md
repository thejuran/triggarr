---
phase: 93-password-hashing-off-the-event-loop
verified: 2026-12-01T17:53:26Z
status: passed
score: 15/15 must-haves verified
has_blocking_gaps: false
overrides_applied: 0
verified_head: 5e02c9deedcbe55dc78054b7ea63a4273946eab5
re_verification:
  previous_status: gaps_found
  previous_score: 14/15
  previous_verified_head: 20c6e8a123dcc1556ab18a2c5e7cdbcfadc28744
  gaps_closed:
    - "The acceptance evidence the owner asked for is in one file: for each of the four D-07 items it names the tests, shows the failing run on the old code where one is required, and shows the passing run on the final code with its commit (D-07)"
  gaps_remaining: []
  regressions: []
---

# Phase 93: Password Hashing Off the Event Loop Verification Report

**Phase Goal:** Checking or hashing a password no longer stalls other web requests or scheduled searches, sign-in results stay exactly as they are today, and the login form's failed-attempt limit still holds when many guesses arrive at once.
**Verified:** 2026-12-01T17:53:26Z
**Verified at:** branch `phase-93-password-hashing-off-event-loop`, HEAD `5e02c9deedcbe55dc78054b7ea63a4273946eab5`
**Status:** passed
**Re-verification:** Yes, after the evidence refresh. Previous run: gaps_found, 14/15, at `20c6e8a123dcc1556ab18a2c5e7cdbcfadc28744`

## Outcome in plain terms

The phase does what its goal says, and the written record now matches the code.

The previous verification found one gap, and it was paperwork: the acceptance evidence file (`93-EVIDENCE.md`) described an older commit. That file has been refreshed. Every result it records was run again for this report at HEAD and came out the same, number for number. The gap is closed.

Three more code fixes landed after the last verification. Each was checked against the 14 truths that already passed. None of them broke anything. Two of them close small items the previous report had listed as information:

- An extra release of a hash slot now raises an error instead of quietly raising the limit of 2 (`71f7de31`).
- The tests pin a two-core machine, so they pass on single-CPU machines too. Run with the CPU count forced to 1, the whole test file passes (73 of 73). Before this fix, 10 tests failed that way (`090d4b54`).
- A sign-in request that is itself cancelled while the disconnect watch shuts down now stays cancelled instead of the cancellation being swallowed (`2115e298`). This is stricter than before and keeps the rule that a cancelled attempt stays counted.

The code under `triggarr/` and `tests/` at HEAD is identical to `2115e298`, the commit the evidence file names as the final code. The commits after it change planning documents only.

## Goal Achievement

### Observable Truths

Roadmap success criteria (the contract) first, then the plan-specific truths that add detail. Truths 1 to 13 and 15 were checked for regressions against `git diff 20c6e8a1 HEAD -- triggarr/ tests/`. Truth 14 was the open gap and was checked in full.

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | While a password is checked or hashed on login, setup, change, reset or Basic auth, a concurrent `/health` request completes and scheduled searches keep running; the responsiveness test fails on the pre-change code and passes after | VERIFIED (no regression) | All five paths still await the async wrappers (`routes.py` 1930, 2103, 2197, 2207, 2608; `middleware.py` 193). No sync `hash_password(` / `verify_password(` call remains outside `triggarr/auth.py`. `-k responsiveness`: 8 passed at HEAD. The red run on `1d2d83ae` was reproduced in the previous verification. The test bodies it covers are unchanged since then (see truth 14) |
| 2 | Sign-in results unchanged: old hash verifies, same format and cost, over-72-byte behavior as today on every path, wrong passwords rejected everywhere, change and reset keep protection against two concurrent changes, existing auth suite passes unmodified | VERIFIED (no regression) | The changes since `20c6e8a1` do not touch `hash_password` / `verify_password` or any handler. `git diff b767dafd..HEAD --stat -- tests/` still lists only the new file `tests/test_auth_hashing_async.py`. Existing auth suites: 169 passed. Full suite: 4162 passed, 1 skipped |
| 3 | Never more than 2 checks at once (fewer on a single core); extra requests wait instead of being rejected; a cancelled or disconnected request keeps its slot until its hash finishes, then always releases it; full capacity is back after a burst with disconnects | VERIFIED (no regression, strengthened) | `71f7de31` adds a guard to `_HashSlots.release()`: it raises if no slot is taken. Every release is still paired with exactly one taken slot: the done-callback after `acquire()` succeeds, and the hand-over path in `acquire()`, where the slot was counted before `set_result`. So the guard does not fire in normal use, and it stops an extra release from raising the cap. `-k "cap or cancel"`: 23 passed, including both leak regression tests and the new `test_release_without_a_taken_slot_raises`. The whole file passes with the CPU count forced to 1 (cap 1) |
| 4 | 25-30 simultaneous wrong passwords from one address lead to at most 10 checks; the rest are refused at once with the existing "too many attempts" response without a check; a request that disconnects before its result is known still counts as a failure | VERIFIED (no regression, strengthened) | `login_post` (routes.py 2080) still reserves synchronously before any password work. `2115e298` changes `ClientDisconnectWatch.aclose()` from `suppress(CancelledError)` to `asyncio.wait` plus a result check. A cancellation of the handler during `aclose` now propagates, so a cancelled handler can no longer continue into the success branch and give back its unit. The watch task still catches its own `Exception`s, so `result()` raises nothing new. Rate, reserve, burst and disconnect selection: 51 passed. `test_disconnect_watch_aclose_propagates_outer_cancellation` passes |
| 5 | A successful login releases only its own reservation: 9 failures, a success, a failure is not refused; existing rate-limit unit tests pass | VERIFIED (no regression) | `_release_attempt(reservation)` is still the single call, at the start of the delivered-success branch (routes.py 2116). `test_login_reservation_success_refunds_only_its_own_unit` passes. `tests/test_auth_routes.py` is unmodified |
| 6 | Hash work does not use the shared default thread pool (93-01) | VERIFIED (no regression) | `_run_bounded` still uses `to_thread.run_sync`. `test_hash_cap_does_not_block_default_executor` passes |
| 7 | An unexpected hashing error is never lost: a waiting caller receives it; after cancellation it is logged once by error type name only (93-01) | VERIFIED (no regression) | `_report_detached_failure` is unchanged and still attached on the cancelled path |
| 8 | anyio is a direct dependency; lock stays 4.15.1; no new package (93-01) | VERIFIED (no regression) | `pyproject.toml` and `uv.lock` are unchanged since `20c6e8a1` |
| 9 | Existing limiter helpers keep names, signatures and results; the limiter is a reusable object with its own counter (93-02) | VERIFIED (no regression) | `rate_limit.py` changed in its module docstring only (`9d2aa511`) |
| 10 | Refusal keeps wording, status 429 and template; wait taken from the earliest-expiring unit and rounded up (93-02, 93-04) | VERIFIED (no regression) | Refusal branch unchanged (routes.py 2081-2096). Wait-time and wording tests pass in the 51-test selection |
| 11 | Request-level tests were committed alone before any handler change, and their failing run is recorded with commit and a way to reproduce it (93-03) | VERIFIED (no regression) | Commit history unchanged. The recipe in `93-EVIDENCE.md` still names `1d2d83ae` |
| 12 | A client that is still connected is never treated as gone; a correct sign-in still succeeds when the disconnect watch itself fails (93-04) | VERIFIED (no regression) | `_run` is unchanged: "gone" is set only on `http.disconnect`, and watch errors are caught and logged by type name. The new `aclose` does not raise for a watch that ended normally or by its own cancellation. `test_login_disconnect_watch_failure_does_not_fail_a_correct_sign_in` passes in the full run |
| 13 | The login form moved off the event loop and started reserving allowance in one and the same commit (93-04) | VERIFIED (no regression) | History unchanged (`2f7b79bd`) |
| 14 | Acceptance evidence in one file shows the passing run on the final code with its commit (93-05, D-07) | VERIFIED (gap closed) | `93-EVIDENCE.md` names `2115e298` as the final code. `git diff 2115e298 HEAD --stat -- triggarr/ tests/ pyproject.toml uv.lock` prints nothing, so that is the HEAD code. All nine recorded green commands were run again at HEAD with matching results (see Spot-Checks). Both items in the previous gap's `missing` list are done (see Gap Re-verification) |
| 15 | The planning record states the merge hold, its reason, the merge order, and ready-to-paste wording (93-05, D-01..D-03) | VERIFIED (no regression) | `93-MERGE-HOLD.md` is still present. The commits since then do not remove it |

**Score:** 15/15 truths verified

### Gap Re-verification

The previous gap was on `93-EVIDENCE.md`. Each item in its `missing` list, checked against the file at HEAD:

| Missing item | Status | Evidence |
|--------------|--------|----------|
| Re-run the green-run commands on HEAD and update the commit and the counts | DONE | The green run names `2115e298b02150d669e8a31c0d534ae2dfaa8ef3` in full. It records 4162 passed, 1 skipped; 23 cap/cancel; 8 responsiveness; 51 rate/burst; 169 existing auth; 1476-line new file. Every figure matched a fresh run at HEAD |
| Update the Cap row: name the limiter replacement from `4456cc84` and the two leak regression tests | DONE | The Cap row names `_HashSlots` replacing the anyio `CapacityLimiter` in `4456cc84`, names `test_cancel_right_after_first_checkpoint_does_not_leak_slots` and `test_cancel_after_slot_handed_to_waiter_passes_it_on`, and adds the `71f7de31` over-release test |
| Reword command 8: the 16 red-run tests are unchanged, the file gained later tests | DONE | Command 8 now reads `81 +++++-` (79 insertions, 2 deletions). The text explains that the 2 deleted lines are the fixture header and docstring. Checked: `git diff 1d2d83ae -- tests/` removes exactly `def _reset_request_path_state():` and its old docstring line, nothing else |

The stale-commit remark in the previous Key Link table (`93-EVIDENCE.md` green section → final code commit) is closed by the same evidence.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `triggarr/auth.py` | Async wrappers, bounded runner, per-loop slot limiter | VERIFIED | Over-release guard added; still imported by `routes.py` and `middleware.py` |
| `triggarr/web/rate_limit.py` | `AttemptLimiter` with reserve and own-entry release | VERIFIED | Docstring-only change |
| `triggarr/web/disconnect.py` | `watch_client_disconnect` | VERIFIED | `aclose` reworked; still used by `login_post` (routes.py 2102) |
| `triggarr/web/routes.py` | Login reserve / async check / release; setup, change, reset awaiting wrappers | VERIFIED | Unchanged since previous verification |
| `triggarr/web/middleware.py` | Basic auth awaiting `verify_password_async` | VERIFIED | Unchanged |
| `tests/test_auth_hashing_async.py` | Cap, cancel, limiter, request-path and pin tests | VERIFIED | 73 tests, all pass at HEAD, and all pass with the CPU count forced to 1 |
| `pyproject.toml` | `anyio>=4.15` | VERIFIED | Unchanged |
| `93-EVIDENCE.md` | Red run, green run, D-07 table | VERIFIED | Refreshed in `045f6561`; matches HEAD |
| `93-MERGE-HOLD.md` | Hold, reason, order, wording | VERIFIED | |

### Key Link Verification

Checked by hand, as in the previous verification (`bm-sdk query verify.key-links` cannot resolve the plans' `file::symbol` form). Only the links touched by the new commits are listed. All others are unchanged and still WIRED.

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `_run_bounded` | `_HashSlots` | `acquire()` in caller, `release()` in the inner task's done-callback | WIRED | Release still single and paired. The new guard cannot fire on this path |
| `login_post` | `watch_client_disconnect(request.receive)` | `async with` around the awaited check | WIRED | `aclose` in the context manager's `finally` now lets the handler's own cancellation through |
| `93-EVIDENCE.md` green section | final code commit | full SHA | WIRED | `2115e298`, code-identical to HEAD |

### Data-Flow Trace (Level 4)

Not applicable: the phase adds no component that renders dynamic data.

### Behavioral Spot-Checks

All run for this report at HEAD `5e02c9de` with a clean `triggarr/` and `tests/` tree (`git status --porcelain -- triggarr/ tests/` printed nothing).

| Behavior | Command | Final output line | Status |
|----------|---------|-------------------|--------|
| Whole suite (evidence cmd 1, run once) | `uv run pytest tests/ -x -q` | `4162 passed, 1 skipped, 38 warnings in 124.34s (0:02:04)` | PASS, matches evidence |
| Lint (cmd 2) | `uv run ruff check triggarr/ tests/` | `All checks passed!` | PASS, matches |
| Responsiveness (cmd 3) | `uv run pytest tests/test_auth_hashing_async.py -k responsiveness -q` | `8 passed, 65 deselected, 1 warning in 3.35s` | PASS, matches |
| Cap and cancel (cmd 4) | `uv run pytest tests/test_auth_hashing_async.py -k "cap or cancel" -q` | `23 passed, 50 deselected, 1 warning in 7.58s` | PASS, matches |
| Rate, reserve, burst, disconnect (cmd 5) | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_routes.py -k "rate or reserv or burst or disconnect" -q` | `51 passed, 96 deselected, 2 warnings in 17.92s` | PASS, matches |
| Existing auth suites (cmd 6) | `uv run pytest tests/test_auth_helpers.py tests/test_auth_routes.py tests/test_auth_middleware.py tests/test_auth_integration.py tests/test_reset.py -q` | `169 passed, 38 warnings in 27.34s` | PASS, matches |
| No existing test file edited (cmd 7) | `git diff ae769b32 --stat -- tests/` | `tests/test_auth_hashing_async.py \| 1476 +...`, `1 file changed, 1476 insertions(+)` | PASS, matches |
| Red-run tests unchanged (cmd 8) | `git diff 1d2d83ae --stat -- tests/`, plus the removed lines | `1 file changed, 79 insertions(+), 2 deletions(-)`; removed lines are the fixture `def` and its old docstring only | PASS, matches |
| Single-CPU host (cmd 9) | `timeout 120 .venv/bin/python -c "...os.cpu_count=lambda:1...pytest.main([... 'tests/test_auth_hashing_async.py'])"` | `73 passed, 1 warning in 19.59s` | PASS, matches |
| Code at HEAD equals the evidence commit | `git diff 2115e298 HEAD --stat -- triggarr/ tests/ pyproject.toml uv.lock` | (no output) | PASS |
| New regression tests by name | `uv run pytest tests/test_auth_hashing_async.py -q -k "<6 named tests>"` (both leak tests, over-release, aclose cancellation, own-unit refund, default executor) | `6 passed, 67 deselected, 1 warning in 3.23s` | PASS |

The in-process probes from the previous verification (cancel storm, cost-12 heartbeat, 30-request burst through the production middleware) were not repeated. The code they exercised changed only by the over-release guard and the `aclose` rework, and the named tests above cover both.

### Probe Execution

Step 7c: SKIPPED. The phase declares no `probe-*.sh` scripts and none exist under `scripts/`.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| HASH-01 | 93-03, 93-04, 93-05 | Other requests and scheduled searches keep running during password work | SATISFIED | Truth 1 |
| HASH-02 | 93-01, 93-03, 93-04, 93-05 | Sign-in results unchanged | SATISFIED | Truth 2 |
| HASH-03 | 93-01, 93-03, 93-04, 93-05 | At most 2 checks at once, queueing, slot held until the hash finishes, always released | SATISFIED | Truth 3, judged by behavior. Plan 93-01 still names the anyio limiter that `4456cc84` replaced |
| RLIM-01 | 93-02, 93-03, 93-04, 93-05 | Login form limit holds under simultaneous guesses | SATISFIED | Truths 4, 5, 10 |

No orphaned requirement: `.planning/REQUIREMENTS.md` maps exactly these four IDs to Phase 93.

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK` or placeholder text in the files changed since `20c6e8a1`. No stubs.

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `93-01-PLAN.md` | frontmatter and acceptance greps | Still names `CapacityLimiter`, `acquire_on_behalf_of`, `release_on_behalf_of` | Info | Stale on purpose after `4456cc84`; the evidence file says so and leaves the plan as history |
| `93-EVIDENCE.md` | "Review-driven changes" section | Says the final BM review, Codex pass and vibe-check on the final head "are still pending" | Info | True when it was written. Since then `53c5cfd6` recorded a Codex pass on `045f6561`. This is a process note, not D-07 evidence, and does not affect truth 14 |

Resolved since the previous report: the `rate_limit.py` docstring (IN-03; `9d2aa511`), the `aclose` cancellation swallowing (IN-01; `2115e298`), and the 10 tests that failed on a single-CPU host (`090d4b54`).

### Known and accepted (not gaps)

- Basic auth has no failed-attempt limit until Phase 94 (RLIM-02). Covered by the merge hold in `93-MERGE-HOLD.md`.
- First-run setup with a password over 72 bytes still returns a server error (HTTP 500). This is unchanged and pinned, as HASH-02 requires.
- Behavior on a real server and in the built image is Phase 95 (COMPAT-01, COMPAT-02), by owner decision D-07.
- Review item SA-01 (a request whose client has gone still waits for a slot; change and reset wait for a slot while holding the search lock) is noted as an owner decision in the review record. It does not affect any truth here.

### Human Verification Required

None for this phase. D-07 accepts the phase on automated tests, and real-server checks belong to Phase 95.

### Gaps Summary

No gaps. The one previous gap (stale acceptance evidence) is closed: `93-EVIDENCE.md` now records its passing run on `2115e298`, which has the same code as HEAD, and every figure in it was reproduced for this report. No regression was found in the 14 truths that passed before. The three code commits since then tighten the hash-slot accounting, test portability and cancellation handling without changing any sign-in outcome.

---

_Verified: 2026-12-01T17:53:26Z_
_Verifier: Claude (bm-verifier)_
