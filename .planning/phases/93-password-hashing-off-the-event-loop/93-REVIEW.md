---
phase: 93-password-hashing-off-the-event-loop
reviewed: 2026-12-01T04:56:21Z
depth: standard
files_reviewed: 7
files_reviewed_list:
  - pyproject.toml
  - tests/test_auth_hashing_async.py
  - triggarr/auth.py
  - triggarr/web/disconnect.py
  - triggarr/web/middleware.py
  - triggarr/web/rate_limit.py
  - triggarr/web/routes.py
findings:
  critical: 0
  warning: 1
  info: 3
  total: 4
status: issues_found
---

# Phase 93: Code Review Report

**Reviewed:** 2026-12-01T04:56:21Z
**Depth:** standard
**Files Reviewed:** 7
**Status:** issues_found

## Summary

Reviewed `git diff b767dafd..HEAD` for the listed files. That covers the bcrypt offload (`_run_bounded` plus anyio `CapacityLimiter`), the new `AttemptLimiter` with reserve and refund, the client-disconnect watch, and the converted call sites (setup, login, password change, reset, Basic auth). `tests/test_auth_hashing_async.py` passes (69 tests) and ruff is clean.

The reserve/refund logic is correct on every exit path I traced:
- Refusal adds nothing to the window.
- A wrong username or empty fields count without running bcrypt.
- An exception, a cancellation or a disconnect keeps the unit.
- Only a delivered success releases, and it releases only its own entry.
- There is no `await` between the check and the append.

No password, hash or secret is logged. `_report_detached_failure` and the watch log the exception type name only. No internal error detail reaches users.

One real defect is in the slot cap's cancellation safety. Because of a bug in anyio, the slot can leak permanently when a native asyncio cancellation arrives during the uncontended acquire. I reproduced this. The current tests do not cover it because every cancellation test cancels only once the hash is already running or queued.

Convention rule packs are JS/TS-only. All changed files are Python or TOML, so the packs were skipped and produced no findings.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Hash slot leaks permanently when a native cancel lands on the uncontended acquire

**File:** `triggarr/auth.py:131` (`await limiter.acquire_on_behalf_of(token)`)
**Issue:** In anyio 4.15.1 (`anyio/_backends/_asyncio.py:2206-2211`), the success path of `CapacityLimiter.acquire_on_behalf_of` runs a shielded checkpoint. If that checkpoint raises, the cleanup calls `self.release()`, which releases on behalf of `current_task()` and not the `borrower` token. With a custom token, that call raises `RuntimeError("this borrower isn't holding any of this CapacityLimiter's tokens")`. The token then stays in `_borrowers` forever. anyio scope cancellations respect the shield, but a native `Task.cancel()` does not. Reproduced against this branch:

```
t = asyncio.create_task(auth._run_bounded(lambda: 1)); await asyncio.sleep(0); t.cancel()
-> caller got: RuntimeError this borrower isn't holding any of this CapacityLimiter's tokens
-> borrowed after: 1 of 2   (never returns to 0)
```

Effects:
1. One slot is lost for the life of the process. A second occurrence brings capacity to 0, and from then on every login, Basic-auth request, setup, password change and reset waits forever. Password change and reset do so while holding `search_lock`, which also stalls scheduled searches.
2. The caller receives `RuntimeError` instead of `CancelledError`, which breaks `asyncio.timeout`/`TaskGroup` semantics.

In today's request path only native cancellation can trigger it. uvicorn does not cancel handlers on disconnect, and Starlette uses anyio scopes. The likelihood is therefore low, but the effect is a total auth outage. It also defeats the phase's explicit "no leaked slot under cancellation" contract for a helper that Phase 94 will reuse. The tests (`test_cancel_*`, lines 216-286) cancel only once a hash is running or queued (the wait-queue branch, which anyio handles correctly), so this branch has no coverage.
**Fix:** Do not depend on anyio's token-acquire cleanup. The simplest robust option is an `asyncio.Semaphore` per loop. Its `acquire()` is cancellation-safe, and the existing done-callback still releases it:

```python
sem = _get_hash_semaphore()          # asyncio.Semaphore(_hash_concurrency()) per loop
await sem.acquire()
try:
    inner = asyncio.ensure_future(to_thread.run_sync(fn, *args))
except BaseException:
    sem.release()
    raise
inner.add_done_callback(lambda d: (sem.release(), None if d.cancelled() else d.exception()))
```

To keep `CapacityLimiter` instead, wrap the acquire and repair the leak:

```python
try:
    await limiter.acquire_on_behalf_of(token)
except BaseException:
    if token in limiter._borrowers:   # anyio released current_task() instead of token
        limiter.release_on_behalf_of(token)
    raise
```

The wrapper still surfaces anyio's `RuntimeError`, so it is the weaker option. Either way, add a regression test that cancels the task right after its first step (`create_task`, `await asyncio.sleep(0)`, `cancel()`) and then asserts `CancelledError` and `borrowed_tokens == 0`.

## Info

### IN-01: `ClientDisconnectWatch.aclose` can swallow the handler's own cancellation

**File:** `triggarr/web/disconnect.py:61-65`
**Issue:** `with contextlib.suppress(asyncio.CancelledError): await self._task` suppresses any `CancelledError` raised at that await. That includes a cancellation aimed at the calling handler task, not only the watch task's own end. If the handler is natively cancelled during this brief await, the cancellation is swallowed, the handler keeps running, and `Task.cancelling()` stays non-zero. anyio scopes re-deliver, so the practical impact is small.
**Fix:** After the await, re-raise when the caller itself is being cancelled. For example, `await asyncio.wait({self._task})` (which does not propagate the inner cancellation), or check `asyncio.current_task().cancelling()` before suppressing.

### IN-02: Responsiveness test uses a wall-clock threshold despite D-07

**File:** `tests/test_auth_hashing_async.py:991-1015` (`test_responsiveness_real_cost12_login_heartbeat`)
**Issue:** D-07 asks for heartbeat/event-ordering evidence, "not wall-clock thresholds". This test asserts `max_gap < 0.5 * hash_time` using `perf_counter`. The ratio is generous, but on a loaded CI runner (GC pause, CPU steal) it can still flake. It also measures the bcrypt baseline once, uncached, before the client warms up. The other request-path tests use the gate/event-ordering pattern, which is deterministic.
**Fix:** Keep it as a supplementary test only, and make sure the evidence recorded for D-07 cites a gate-based ordering test. Alternatively, widen the margin and document it as best-effort.

### IN-03: `rate_limit.py` module docstring states Basic auth already has its own instance

**File:** `triggarr/web/rate_limit.py:9-10`
**Issue:** The docstring says "Basic auth uses its own separate instance so the two counters never mix". In this phase Basic auth has no limiter instance at all (that is RLIM-02 in Phase 94, the reason for the D-01 merge hold). A reader could take this as evidence that the Basic path is already limited.
**Fix:** Change it to "Basic auth will use its own separate instance (Phase 94, RLIM-02)", or update it when Phase 94 lands.

## Set aside (needs ruling)

### SA-01: Disconnected clients still queue for and consume a hash slot

**Where:** `triggarr/web/routes.py:2101-2104`, `triggarr/web/middleware.py:193`, `triggarr/auth.py:131`
**Why excluded:** This is deliberate, tested behaviour (`test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot` expects the abandoned request to run its bcrypt check), and the queue-not-fail-fast decision comes from research.
**Effect if left as is:** A request whose client has already gone still waits for a slot and then runs a full cost-12 check for nobody. Login is bounded to 10 per address per window. Basic auth stays unbounded until Phase 94, and across many addresses even after it. A flood of abandoned requests therefore delays the owner's real sign-in and any password change or reset waiting in the same 2-slot queue under `search_lock`. Cancelling the check when the watch fires before a slot is taken would avoid this. WR-01 must be fixed first, since that relies on cancellation being safe.
**Needs:** Ruling. Accept as designed, or defer an "abort while still queued" improvement to Phase 94.

### SA-02: Non-ASCII or file-typed username returns 500 (pre-existing)

**Where:** `triggarr/web/routes.py:2101` and `triggarr/web/middleware.py:193` (`secrets.compare_digest(username, auth.username)`)
**Why excluded:** This existed before the phase and was not changed by it. `compare_digest` raises `TypeError` for non-ASCII `str`, and the form value can be an `UploadFile` on multipart posts. The middleware catches only `ValueError`/`UnicodeDecodeError`.
**Effect if left as is:** A user who types a username with an accented character gets a generic 500 page instead of "invalid credentials". No details leak, and the login reservation is kept, so this is not a bypass.
**Needs:** Ruling. Defer to backlog, or fold into Phase 94 (which touches both paths).

### SA-03: Setup with a password over 72 bytes returns 500 (pre-existing)

**Where:** `triggarr/web/routes.py:1930` (`await hash_password_async(password)` without a `ValueError` catch)
**Why excluded:** This behaviour was the same before the phase. Change-password and reset catch the error, but setup never did.
**Effect if left as is:** On first run, a long passphrase yields a generic 500 instead of the "72 characters or fewer" field error the other forms show.
**Needs:** Ruling. Defer to backlog, or fix alongside.

---

_Reviewed: 2026-12-01T04:56:21Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
