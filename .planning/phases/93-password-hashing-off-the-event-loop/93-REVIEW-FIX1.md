---
phase: 93-password-hashing-off-the-event-loop
reviewed: 2026-12-01T15:11:47Z
depth: standard
review_range: 2d36952df3b373a1f989f6e15467b551cace9335..20c6e8a123dcc1556ab18a2c5e7cdbcfadc28744
wr01_resolved: true
files_reviewed: 2
files_reviewed_list:
  - triggarr/auth.py
  - tests/test_auth_hashing_async.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 93: Code Review Report (review after fixes, pass 1)

**Scope:** This report reviews `2d36952d..20c6e8a1` only: fix commits `4456cc84` and `20c6e8a1` on branch `phase-93-password-hashing-off-event-loop`. I read the surrounding code for context.
**WR-01 (93-REVIEW.md): RESOLVED.** I reproduced the original leak against the pre-fix code, and the new code does not leak in the same scenario.

**Reviewed:** 2026-12-01T15:11:47Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (Info only; no blocker or warning)

## Summary

Commit `4456cc84` replaces anyio's `CapacityLimiter` with a private per-loop `_HashSlots` limiter. That limiter has a FIFO deque of futures, an await-free uncontended path, and handover-on-release. The commit also adds two regression tests. Commit `20c6e8a1` pins the handover test to 2 slots.

Each property the brief asked about was checked by reasoning and then reproduced with scratch scripts (in the session scratchpad: `stress.py`, `probes.py`).

| Property | Result | Evidence |
|---|---|---|
| Cap = `min(2, cpu_count)` | Holds | `_hash_concurrency()` is unchanged. A randomized stress run of 1,500 trials, using 1, 2 and 8 reported cores and random cancels (including double cancels) mixed with random yields, never saw more worker threads in flight than the cap. |
| FIFO order | Holds, no barging | The fast path requires an empty deque. Probe: 2 slots held, waiters 0-4 queued, waiter 2 cancelled, then a late arrival (99) joins while the cancelled waiter is still in the deque. Grant order was `[0, 1, 3, 4, 99]`. |
| Invariant | Holds | A live waiter exists only when `borrowed == total`. `release()` either hands the slot to a live waiter (count unchanged) or drains the dead entries and decrements, so a free slot can never coexist with a live waiter. |
| Cancel while queued | No leak | The waiter future is cancelled, `release()` skips it, and the except-branch removes it (a `ValueError` from `remove` is suppressed if `release()` already popped it). `borrowed` and `tasks_waiting` are both unchanged. |
| Handed over, then cancelled | No leak, no double release | `set_result` happens first, so `Task.cancel` sets `_must_cancel`. The except-branch sees `done() and not cancelled()` and calls `release()` exactly once, passing the slot on. Probe: `release(); a.cancel(); a.cancel(); b.cancel()` in the same tick ended with `borrowed=1, waiting=0`, which is correct with one slot still held by the test. |
| Uncontended acquire, then cancel at the first suspension (the WR-01 scenario) | No leak | There is no await in `acquire()` on this path, so the cancel lands on `await asyncio.shield(inner)`. The inner task's done-callback releases the slot. The caller now gets `CancelledError` (it was previously `RuntimeError`), and `borrowed` returns to 0. |
| `asyncio.timeout` and anyio `move_on_after` around a queued acquire | Clean | Both left `waiting=0` with the count unchanged. `asyncio.timeout` surfaced `TimeoutError` correctly. |
| Slot held until the worker thread finishes | Holds | Probe with a 1-slot limiter: cancelling the caller while `threading.Event.wait` blocks the thread left `borrowed=1`. Setting the event returned it to 0. |
| Regression tests detect WR-01 | Yes | Both new tests, run against the `2d36952d` source tree (via `git archive` into the scratchpad), fail with anyio's `RuntimeError: this borrower isn't holding any of this CapacityLimiter's tokens`. |
| Test suite and lint | Pass | `uv run pytest tests/test_auth_hashing_async.py`: 71 passed. `ruff check`: clean. |

No new defect was found in the changed logic. The two Info items below are a hardening gap and a test-portability gap that `20c6e8a1` fixed only partially.

The convention rule packs are JS/TS-only. Both changed files are Python, so the packs were skipped and produced no CONVENTION findings.

## Narrative Findings (AI reviewer)

## Info

### IN-01: `_HashSlots.release()` has no over-release guard

**File:** `triggarr/auth.py:114-122`
**Issue:** `release()` decrements `borrowed_tokens` unconditionally. Today, every call site is paired correctly:
- the done-callback runs once per inner task;
- the task-creation failure path runs only when no callback was attached;
- the handover-cancel path runs only when a slot was granted.

The guard matters if Phase 94 reuses `_run_bounded`/`_HashSlots` with a mis-paired release. A future mistake would drive the count negative, and from then on the fast path would silently admit more than `min(2, cores)` concurrent bcrypt threads. That breaks the DoS cap with no error and no log. anyio's `CapacityLimiter`, which this class replaced, raised on this misuse.
**Fix:**
```python
def release(self) -> None:
    if self.borrowed_tokens <= 0:
        raise RuntimeError("hash slot released more times than acquired")
    self.borrowed_tokens -= 1
    ...
```
Add a one-line test that a bare `release()` raises.

### IN-02: The 2-slot assumption that `20c6e8a1` fixed remains in 10 existing tests

**File:** `tests/test_auth_hashing_async.py` (for example lines 124-138, 190-200, 216-230, 233-286, plus three `TestRequestPathOffload` tests)
**Issue:** Commit `20c6e8a1` pins only the new handover test to 2 slots, because it "hangs on a single-core host". I re-ran the whole file with `os.cpu_count` forced to 1 (a plugin loaded with `-p`). Both new tests pass, but 10 existing tests fail because they assert `in_flight == 2` / `borrowed_tokens == 2` without pinning the core count:
- `test_hash_cap_never_exceeds_two_under_burst`
- `test_hash_cap_shared_by_hash_and_verify`
- `test_hash_cap_does_not_block_default_executor`
- `test_cancel_running_hash_keeps_slot_until_hash_finishes`
- `test_cancel_burst_never_exceeds_cap`
- `test_cancel_capacity_restored_after_burst_with_disconnects`
- `test_cancel_waiting_hash_holds_no_slot`
- `test_responsiveness_basic_auth_flood_never_exceeds_hash_cap`
- `test_login_burst_with_cancelled_requests_counts_all_and_restores_capacity`
- `test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot`

These failures predate the fix range. GitHub-hosted runners have 2 or more cores, so CI is not affected. The fix was justified as single-core portability, but it achieves that for only one test.
**Fix:** Add an autouse fixture in this module that sets `os.cpu_count` to 2 and calls `_reset_hash_limiters()`. `test_hash_cap_is_one_on_single_core` and the parametrized `_hash_concurrency` test override it explicitly. The per-test pin in `20c6e8a1` then becomes redundant.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-01T15:11:47Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
