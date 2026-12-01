---
phase: 93-password-hashing-off-the-event-loop
verified: 2026-12-01T15:13:00Z
status: gaps_found
score: 14/15 must-haves verified
has_blocking_gaps: false
overrides_applied: 0
verified_head: 20c6e8a123dcc1556ab18a2c5e7cdbcfadc28744
gaps:
  - truth: "The acceptance evidence the owner asked for is in one file: for each of the four D-07 items it names the tests, shows the failing run on the old code where one is required, and shows the passing run on the final code with its commit (D-07)"
    status: partial
    severity: minor
    reason: "93-EVIDENCE.md records its passing run on a882e6de (code identical to 676eaa17). Two later commits changed the code and the tests (4456cc84 replaced the hash-slot limiter in triggarr/auth.py and added two regression tests; 20c6e8a1 adjusted one of them), so the file no longer describes the final code. The behavior itself passes at HEAD (verified independently below); only the written record is behind."
    artifacts:
      - path: ".planning/phases/93-password-hashing-off-the-event-loop/93-EVIDENCE.md"
        issue: "Green run names commit a882e6de and 4158 passed; HEAD 20c6e8a1 gives 4160 passed. Command 4 says 20 cap/cancel tests; there are now 22. Command 7 says the new test file has 1399 lines; it has 1430. Command 8 states `git diff 1d2d83ae --stat -- tests/` prints nothing and calls the tests byte-for-byte those of the red run; at HEAD that diff shows 31 added lines (two new tests; the 16 red-run tests themselves are unchanged). The Cap row describes the slot-lifetime form that 4456cc84 replaced and does not name the leak fix or its two regression tests."
    missing:
      - "Re-run the green-run commands on HEAD and update the commit, the counts and the Cap row (name the limiter replacement from 4456cc84 and the tests test_cancel_right_after_first_checkpoint_does_not_leak_slots and test_cancel_after_slot_handed_to_waiter_passes_it_on)"
      - "Reword command 8: the 16 red-run tests are unchanged, the file gained two later regression tests"
---

# Phase 93: Password Hashing Off the Event Loop Verification Report

**Phase Goal:** Checking or hashing a password no longer stalls other web requests or scheduled searches, sign-in results stay exactly as they are today, and the login form's failed-attempt limit still holds when many guesses arrive at once.
**Verified:** 2026-12-01T15:13:00Z
**Verified at:** branch `phase-93-password-hashing-off-event-loop`, HEAD `20c6e8a123dcc1556ab18a2c5e7cdbcfadc28744`
**Status:** gaps_found (one minor, documentation-only gap; no blocking gap)
**Re-verification:** No, initial verification

## Outcome in plain terms

The code does what the phase goal says. All five roadmap success criteria hold at HEAD, checked against the code and by runs made for this report, not taken from the summaries. All four requirements (HASH-01, HASH-02, HASH-03, RLIM-01) are met.

One item is open and it is paperwork: the acceptance evidence file was written before the two review-fix commits and now describes an earlier commit. It needs a refresh before the PR is opened, because owner decision D-07 asks for the passing run on the final code.

## Goal Achievement

### Observable Truths

Roadmap success criteria (the contract) first, then plan-specific truths that add detail.

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | While a password is checked or hashed on login, setup, change, reset or Basic auth, a concurrent `/health` request completes and scheduled searches keep running; the responsiveness test fails on the pre-change code and passes after | VERIFIED | All five paths await `hash_password_async` / `verify_password_async` (`routes.py` 1930, 2103, 2197, 2207, 2608; `middleware.py` 193). No sync `hash_password(` / `verify_password(` call remains outside `triggarr/auth.py`. Red reproduced for this report: commit `1d2d83ae` exported to a scratch directory, 7 selected tests (five paths, scheduled job, 30-burst) all FAILED. Same tests pass at HEAD. Own probe: a real cost-12 check pauses the loop 205 ms when run directly, 1.2 ms through the async wrapper |
| 2 | Sign-in results unchanged: old hash verifies, same format and cost, over-72-byte behavior as today on every path, wrong passwords rejected everywhere, change and reset keep protection against two concurrent changes, existing auth suite passes unmodified | VERIFIED | Sync `hash_password` / `verify_password` are untouched and are the only place bcrypt is called; wrappers pass through to them. `git diff b767dafd..HEAD --stat -- tests/` lists only the new file `tests/test_auth_hashing_async.py`. Hashing in change and reset stays inside `async with request.app.state.search_lock` (read in code; pinned by an AST test). Full suite 4160 passed, 1 skipped |
| 3 | Never more than 2 checks at once (fewer on a single core); extra requests wait instead of being rejected; a cancelled or disconnected request keeps its slot until its hash finishes, then always releases it; full capacity is back after a burst with disconnects | VERIFIED | `_HashSlots` in `triggarr/auth.py` (cap `max(1, min(2, cpu_count))`, FIFO queue). The slot is released only in the worker task's done-callback, after the thread returns; the caller waits through `asyncio.shield`. Own probes: 400 tasks with 229 random cancellations gave max 2 running, 0 slots held and 0 waiters afterwards; the reviewed leak case (cancel right after start) gives `CancelledError` and 0 slots held, six times in a row; simulated single core gave cap 1, max 1 running, all 8 finished |
| 4 | 25-30 simultaneous wrong passwords from one address lead to at most 10 checks; the rest are refused at once with the existing "too many attempts" response without a check; a request that disconnects before its result is known still counts as a failure | VERIFIED | `login_post` calls `_reserve_attempt(client_ip)` synchronously before any password work; `AttemptLimiter.reserve` checks and appends with no `await` between. Own probe through the three production middleware layers: 30 wrong passwords gave 20 x 429 and 10 x 200, exactly 10 bcrypt calls, 10 units counted, `Retry-After: 300`. The unit is given back only in the delivered-success branch; cancelled and disconnected requests keep it (code read; 6 request-level tests) |
| 5 | A successful login releases only its own reservation: 9 failures, a success, a failure is not refused; existing rate-limit unit tests pass | VERIFIED | `AttemptLimiter.release` removes one entry matching the reservation's own timestamp. `test_login_reservation_success_refunds_only_its_own_unit` passes; `tests/test_auth_routes.py` unmodified and passing in the full run |
| 6 | Hash work does not use the shared default thread pool, so a settings write is never queued behind password hashes (93-01) | VERIFIED | Uses `anyio.to_thread.run_sync`; settings writes use `run_in_executor(None, ...)`, a separate pool. `test_hash_cap_does_not_block_default_executor` passes |
| 7 | An unexpected hashing error is never lost: a waiting caller receives it; after cancellation it is logged once by error type name only (93-01) | VERIFIED | `_report_detached_failure` logs `type(exc).__name__` only; attached on the cancelled path. Three tests pass |
| 8 | anyio is a direct dependency; lock stays 4.15.1; no new package (93-01) | VERIFIED | `pyproject.toml` `anyio>=4.15`; `uv.lock` diff is the two dependency-list lines only; version 4.15.1 |
| 9 | Existing limiter helpers keep names, signatures and results; the limiter is a reusable object with its own counter (93-02) | VERIFIED | `_check_rate_limit`, `_record_failure`, `_reset_rate_limiter` delegate to `_login_limiter`; `_login_failures` is the same dict; `rate_limit.py` imports nothing from routes |
| 10 | Refusal keeps wording, status 429 and template; wait taken from the earliest-expiring unit and rounded up (93-02, 93-04) | VERIFIED | Refusal branch text and template unchanged in the diff; `_limited_at` uses `min(timestamps)` and `int(...) + 1`; pin test passes |
| 11 | Request-level tests were committed alone before any handler change, and their failing run is recorded with commit and a way to reproduce it (93-03) | VERIFIED | `1d2d83ae` touches only the test file; the recorded reproduction recipe was followed for this report and the failures reproduced |
| 12 | A client that is still connected is never treated as gone; a correct sign-in still succeeds when the disconnect watch itself fails (93-04) | VERIFIED | `ClientDisconnectWatch` sets "gone" only on an `http.disconnect` message; other messages and watch errors do not. Own probe: normal login through the three middleware layers gave 303, session cookie, 0 units held |
| 13 | The login form moved off the event loop and started reserving allowance in one and the same commit (93-04) | VERIFIED | `2f7b79bd` adds both `_reserve_attempt(client_ip)` and `await verify_password_async` to `login_post` |
| 14 | Acceptance evidence in one file shows the passing run on the final code with its commit (93-05, D-07) | PARTIAL | The file exists with red run, green run and D-07 table, but its green run is on `a882e6de`, before the two fix commits. See Gaps Summary |
| 15 | The planning record states the merge hold, its reason, the merge order, and ready-to-paste wording (93-05, D-01..D-03) | VERIFIED | `93-MERGE-HOLD.md` present with all three wordings; `STATE.md` has the hold in Blockers and Operator Next Steps with the link; `ROADMAP.md` Phase 93 and 94 entries carry the hold |

**Score:** 14/15 truths verified (1 partial, minor)

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `triggarr/auth.py` | Async wrappers, bounded runner, per-loop slot limiter | VERIFIED | Substantive; imported by `routes.py` and `middleware.py` |
| `triggarr/web/rate_limit.py` | `AttemptLimiter` with reserve and own-entry release | VERIFIED | 115 lines, all synchronous; used by `routes.py` |
| `triggarr/web/disconnect.py` | `watch_client_disconnect` | VERIFIED | Used by `login_post` |
| `triggarr/web/routes.py` | Login reserve / async check / release; setup, change, reset awaiting wrappers | VERIFIED | See truths 1, 4, 5 |
| `triggarr/web/middleware.py` | Basic auth awaiting `verify_password_async` | VERIFIED | Line 193 |
| `tests/test_auth_hashing_async.py` | Cap, cancel, limiter, request-path and pin tests | VERIFIED | 71 tests collected, all pass at HEAD on this 10-core host |
| `pyproject.toml` | `anyio>=4.15` | VERIFIED | |
| `93-EVIDENCE.md` | Red run, green run, D-07 table | STALE | Present and well formed, but describes `a882e6de`, not HEAD |
| `93-MERGE-HOLD.md` | Hold, reason, order, wording | VERIFIED | |
| `.planning/STATE.md`, `.planning/ROADMAP.md` | Merge-hold notes | VERIFIED | Read only; not edited by this verification |

`bm-sdk query verify.artifacts` reports all artifacts passed for all five plans (3/3, 3/3, 2/2, 3/3, 4/4).

### Key Link Verification

`bm-sdk query verify.key-links` could not resolve any link ("Source file not found") because the plans write the source as `file::symbol`. Every link was checked by hand instead.

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `_run_bounded` | per-loop slot limiter | acquire in the caller, release in the worker task's done-callback | WIRED (plan text stale) | Plan 93-01 names anyio `CapacityLimiter`, `acquire_on_behalf_of`, `release_on_behalf_of`. Those were removed on purpose by `4456cc84`; `_HashSlots.acquire()` / `.release()` give the same behavior. Documentation drift, not a code gap |
| `_run_bounded` | `anyio.to_thread.run_sync` | inner task awaited through `asyncio.shield` | WIRED | 1 match |
| `_run_bounded` cancelled path | `_report_detached_failure` | done-callback | WIRED | 1 match |
| async wrappers | sync `hash_password` / `verify_password` | `_run_bounded(...)` | WIRED | 2 matches |
| `_login_failures` | `_login_limiter.failures` | module alias | WIRED | |
| `_reset_rate_limiter` | `AttemptLimiter.reset` | delegation; used by `tests/conftest.py` | WIRED | |
| `login_post` | `_reserve_attempt` | one synchronous call before password work | WIRED | |
| `login_post` success branch | `_release_attempt` | first statement of the delivered-success branch; no release elsewhere | WIRED | single call site |
| `login_post` | `watch_client_disconnect(request.receive)` | `async with` around the awaited check | WIRED | |
| `change_password` / `reset_confirm_post` | async wrappers | awaited inside the existing `search_lock` blocks | WIRED | |
| `AuthMiddleware._handle_basic_auth` | `verify_password_async` | awaited in the `compare_digest` short-circuit | WIRED | |
| `STATE.md` Operator Next Steps | `93-MERGE-HOLD.md` | relative link | WIRED | |
| `93-EVIDENCE.md` green section | final code commit | full SHA | STALE | Names `a882e6de`; final code is `20c6e8a1` |

### Data-Flow Trace (Level 4)

Not applicable: the phase adds no component that renders dynamic data. The equivalent check here is that the handlers use the real results of the wrappers, which truths 1 to 5 cover.

### Behavioral Spot-Checks

All run for this report at HEAD `20c6e8a1` on a 10-core macOS host.

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Whole suite | `uv run pytest tests/ -x -q` (run once) | 4160 passed, 1 skipped | PASS |
| Lint | `uv run ruff check triggarr/ tests/` | All checks passed | PASS |
| Red on the old handlers | commit `1d2d83ae` exported to a scratch directory; 7 responsiveness and burst tests | 7 failed | PASS (fails as required) |
| Leak case from the review | own script: start, one loop step, cancel, six times | `CancelledError` each time; 0 of 2 slots held | PASS |
| Cap under a cancel storm | own script: 400 tasks, 229 cancelled at random points | max 2 running; 0 held and 0 waiting afterwards; a real check then succeeds | PASS |
| Loop stays free on a real cost-12 check | own script: 1 ms heartbeat | direct call pauses the loop 205 ms; async verify 1.2 ms; async hash 1.2 ms | PASS |
| Burst through the production middleware stack | own script: 30 wrong passwords at once | 20 refused (429), 10 checked, exactly 10 bcrypt calls, `/health` 200, another address still signs in | PASS |
| Normal sign-in through the production middleware stack | own script | 303 with session cookie, no unit kept | PASS |
| Single-core cap | own script with `os.cpu_count` forced to 1 | cap 1, max 1 running, all 8 finished | PASS |

### Probe Execution

Step 7c: SKIPPED. The phase declares no `probe-*.sh` scripts and none exist under `scripts/`.

### Requirements Coverage

All four IDs given for the phase appear in plan frontmatter and in `.planning/REQUIREMENTS.md`, which maps exactly these four to Phase 93. No orphaned requirement.

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| HASH-01 | 93-03, 93-04, 93-05 | Other requests and scheduled searches keep running during password work | SATISFIED | Truth 1 |
| HASH-02 | 93-01, 93-03, 93-04, 93-05 | Sign-in results unchanged | SATISFIED | Truth 2 |
| HASH-03 | 93-01, 93-03, 93-04, 93-05 | At most 2 checks at once, queueing, slot held until the hash finishes, always released | SATISFIED | Truth 3. Judged by behavior: the limiter named in plan 93-01 was replaced by `4456cc84` |
| RLIM-01 | 93-02, 93-03, 93-04, 93-05 | Login form limit holds under simultaneous guesses | SATISFIED | Truths 4, 5, 10 |

`REQUIREMENTS.md` still shows all four as Pending. That is expected: this verification does not edit planning status files.

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK` or placeholder text in any file changed by the phase. No stubs, no empty handlers, no hardcoded results.

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `triggarr/web/rate_limit.py` | 9-10 | Docstring says Basic auth "uses its own separate instance"; it has none until Phase 94 (review IN-03, still open) | Info | Could be read as "Basic auth is already limited". Wording only |
| `triggarr/web/disconnect.py` | 61-65 | `aclose` suppresses any `CancelledError` at that await, including one aimed at the handler (review IN-01, still open) | Info | Small; anyio scopes re-deliver the cancellation |
| `tests/test_auth_hashing_async.py` | several | 10 tests assume 2 hash slots | Info | With `os.cpu_count` forced to 1 for this report, 10 of 71 tests failed quickly (55 s for the file, no hang). The number is 10, not the "about 7" noted earlier. Test portability only: the product's single-core cap works (spot-check above). It would matter if CI ever ran on a 1-CPU runner |
| `93-01-PLAN.md` | frontmatter and acceptance greps | Names `CapacityLimiter`, `acquire_on_behalf_of`, `release_on_behalf_of` | Info | Stale by design after `4456cc84`; documentation drift |

### Known and accepted (not gaps)

- Basic auth has no failed-attempt limit until Phase 94 (RLIM-02). Covered by the merge hold in `93-MERGE-HOLD.md`; Phase 94 success criterion 2 addresses it.
- First-run setup with a password over 72 bytes still returns a server error (HTTP 500). Unchanged from before the phase and pinned by a test, as HASH-02 requires; changing it is an owner decision (review SA-03).
- Behavior on a real server and the built image is not checked in this phase by owner decision D-07; it is Phase 95 (COMPAT-01, COMPAT-02). Every check here is in-process.
- Review item SA-01 has no recorded ruling yet: a request whose client has gone still waits for a slot and runs its check, and password change and reset wait for a slot while holding the search lock. Under a flood of Basic-auth requests (unlimited until Phase 94) a password change in progress could delay scheduled searches for the length of the queue. This is still better than before the phase, when every check froze everything, and it does not fail success criterion 1, but it is an open owner decision.

### Human Verification Required

None for this phase. D-07 accepts the phase on automated tests, and real-server checks belong to Phase 95.

### Gaps Summary

One gap, minor, documentation only.

`93-EVIDENCE.md` is the acceptance record the owner asked for in D-07, and it must show the passing run on the final code. It was written at `a882e6de`. After that, the phase-end review found a real defect (a hash slot could be lost for good when a request was cancelled at one specific moment), commit `4456cc84` fixed it by replacing the limiter, and `20c6e8a1` made one of the new tests independent of the host's core count. The evidence file was not updated, so its commit, its counts (4158 passed, 20 cap and cancel tests, 1399 lines) and its statement that the test file is byte-for-byte the one from the failing run are no longer true at HEAD. The 16 tests from the failing run are themselves unchanged; the file gained two regression tests.

The behavior is not in doubt: the suite passes at HEAD (4160 passed, 1 skipped), the failing run on the old handlers was reproduced for this report, and the leak case was exercised directly. What is needed is a refresh of the evidence file on HEAD before the PR is opened.

Not a gap, for the record: plan 93-01's text still names the anyio limiter that the fix removed. HASH-03 was judged by behavior and passes.

Process note, outside this verification's scope: the phase directory holds a review report and a Codex record for `924123aa` only. No review record for the two later fix commits was found in the phase directory.

---

_Verified: 2026-12-01T15:13:00Z_
_Verifier: Claude (bm-verifier)_
