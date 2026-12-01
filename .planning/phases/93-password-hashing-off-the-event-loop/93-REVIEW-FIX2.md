---
phase: 93-password-hashing-off-the-event-loop
reviewed: 2026-12-01T15:26:56Z
depth: standard
review_range: dff2828a666ddd594e6109208eea3f29bf36de5c..2115e298b02150d669e8a31c0d534ae2dfaa8ef3
fix1_in01_resolved: true
fix1_in02_resolved: true
files_reviewed: 4
files_reviewed_list:
  - triggarr/auth.py
  - triggarr/web/disconnect.py
  - triggarr/web/rate_limit.py
  - tests/test_auth_hashing_async.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 93: Code Review Report (review after fixes, pass 2)

**Reviewed range:** `dff2828a..2115e298` only, on branch `phase-93-password-hashing-off-event-loop`. It covers four commits: `9d2aa511`, `71f7de31`, `090d4b54` and `2115e298`. I read the surrounding code for context only.
**93-REVIEW-FIX1 IN-01 (no over-release guard): RESOLVED** by `71f7de31`.
**93-REVIEW-FIX1 IN-02 (2-slot assumption in 10 tests): RESOLVED** by `090d4b54`. The whole file now passes on a simulated 1-CPU host.

**Reviewed:** 2026-12-01T15:26:56Z
**Depth:** standard
**Files Reviewed:** 4
**Status:** issues_found (Info only; no blocker or warning)

## Summary

All four commits are correct for what they set out to do. I found no blocker or warning. The two Info items are both about `ClientDisconnectWatch.aclose()` after `2115e298`:
- its docstring and the module's guarantee now overstate what it does on the outer-cancel path;
- the rewritten failure-surfacing branch has no test.

| Check | Result | Evidence |
|---|---|---|
| `9d2aa511` docstring accuracy | Correct | `routes.py` has only one `AttemptLimiter` (`_login_limiter`), so Basic auth really is unlimited today. ROADMAP and REQUIREMENTS place the Basic-auth limit in Phase 94 as RLIM-02. |
| `71f7de31`: can a correct path hit the new `RuntimeError`? | No | (1) The done-callback `_release` runs once per inner task, and only after `acquire()` has incremented the count. (2) The task-creation failure path releases only when no callback was attached. (3) The handover-cancel branch in `acquire()` releases only when `waiter.done() and not waiter.cancelled()`, which happens only after `release()` has handed the slot over and incremented the count. `_run_bounded` captures `limiter` locally, so `_reset_hash_limiters()` during a call cannot pair a release with the wrong object. Scratch probes: same-tick `release(); a.cancel(); a.cancel(); b.cancel()` ended with `borrowed=0, waiting=0` and no loop exception. Calling reset mid-flight and then cancelling released cleanly. A randomized stress run (1,500 trials, cores 1/2/8, random single and double cancels, loop exception handler capturing callback errors) gave 0 `RuntimeError`s, 0 leaks and 0 stuck waiters. |
| `71f7de31` test detects the old bug | Yes | `test_release_without_a_taken_slot_raises` fails against `dff2828a`'s `auth.py` and passes on HEAD. |
| `090d4b54` test isolation | Holds | The autouse fixture requests `monkeypatch`, so the `cpu_count` pin is undone after the fixture's own teardown, and that teardown resets the limiters while the pin is still active. `test_hash_cap_is_one_on_single_core` overrides the pin and resets the limiter itself. The parametrized `_hash_concurrency` test overrides it too. `test_hash_cap_limiter_is_per_event_loop` makes fresh limiters under the pin. Results: `uv run pytest tests/test_auth_hashing_async.py` gives 73 passed. The 1-CPU run from the brief gives 73 passed (it failed 10 tests before this fix). `ruff check triggarr/ tests/` is clean. |
| `2115e298`: outer cancellation propagates | Yes | `test_disconnect_watch_aclose_propagates_outer_cancellation` fails against `dff2828a`'s `disconnect.py` and passes on HEAD. Probe: `asyncio.timeout(0.05)` around an `aclose()` whose watch is slow to cancel now raises `TimeoutError`, and `cancelling()` is back to 0 afterwards. The old code swallowed the cancellation, which also broke `asyncio.timeout`. In `login()`, a propagated cancel skips `_release_attempt` and session issue, so the attempt stays counted. That fails closed, as RLIM-01 intends. |
| `2115e298`: a non-cancellation watch failure is still re-raised | Yes | Probe: `receive()` raising a custom `BaseException` that is not an `Exception` re-raises out of `aclose()`. An ordinary `Exception` is still logged by `_run` by type name only and not re-raised, as before. An already-finished watch (disconnect seen) returns cleanly. |
| `2115e298`: watch task not leaked | Holds in practice, with a caveat | Normal path: the task is done when `aclose()` returns. With an anyio level-triggered cancel scope active during the `finally`, `aclose()` raises `CancelledError` and the cancelled watch task is done one loop tick later. The caveat is in IN-01. |

The convention rule packs are JS/TS-only. All changed files are Python, so the packs were skipped and produced no CONVENTION findings.

## Narrative Findings (AI reviewer)

## Info

### IN-01: On the outer-cancel path `aclose()` no longer waits for the watch task, but its docstring still says it does

**File:** `triggarr/web/disconnect.py:61-72`
**Issue:**
- **Old behaviour:** `await self._task` handled an outer cancel by forwarding it to the watch task and then waiting for that task to finish before resuming the caller.
- **New behaviour:** `asyncio.wait` cancels only its internal waiter future, so `aclose()` raises at once and the watch task may still be running.
- **Docstring:** the first line still says "Cancel the watching task and wait for it to end". The new test deliberately builds this case: its final `asyncio.wait({watch._task})` is needed because the watch outlives `aclose()`.
- **Today's effect:** harmless. The task is already cancelled, the loop holds a reference to it, and Starlette's `receive` honours cancellation at once (probe: done one tick later).
- **Future risk:** if a `receive` delays or swallows cancellation, the watch can keep calling `receive()` after the handler has returned. A non-`Exception` failure it raises then would never be retrieved, and asyncio would log it as "Task exception was never retrieved" with a full traceback. That would bypass the module's type-name-only logging rule.

**Fix:** Correct the docstring. Optionally, also make sure a late outcome is always retrieved:
```python
self._task.cancel()
try:
    await asyncio.wait({self._task})
except asyncio.CancelledError:
    self._task.add_done_callback(_discard_outcome)  # retrieves any late failure; logs type name only
    raise
if not self._task.cancelled():
    self._task.result()
```
Here `_discard_outcome` would log `_leaf_type_name(task.exception())` when the task ended with a non-cancellation failure.

### IN-02: No test covers the rewritten `self._task.result()` re-raise branch

**File:** `triggarr/web/disconnect.py:71-72`, `tests/test_auth_hashing_async.py:1450-1476`
**Issue:** `2115e298` replaced `await self._task` with an explicit `cancelled()`/`result()` check, which is what keeps non-cancellation failures surfacing. No test in the suite checks that branch: grep finds no test where `receive` raises a non-`Exception` `BaseException` through `aclose()`. A scratch probe confirms the branch works today. Without a test, a later change such as dropping the `result()` line would pass the suite while silently swallowing such failures.
**Fix:** Add a test in which `receive()` raises a custom `class _Boom(BaseException)` after one loop tick. Assert that `await watch.aclose()` raises `_Boom`. Also assert the branch where the task is cancelled before it starts: `aclose()` returns without raising.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-01T15:26:56Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
