# Phase 93: Password Hashing Off the Event Loop - Research

**Researched:** 2026-11-30
**Domain:** asyncio/anyio thread offload of bcrypt, bounded concurrency with cancellation-safe slots, atomic reserve/refund rate limiting (FastAPI/Starlette, single uvicorn worker)
**Confidence:** HIGH (call sites and anyio behavior read from source and probed locally)

## Summary

All five call sites are mapped and are small, mechanical swaps from sync `hash_password`/`verify_password` to async wrappers. The one design point that the milestone research (`SUMMARY.md`) got wrong, and the planner must not repeat, is the cancellation guarantee. `anyio.to_thread.run_sync(..., limiter=L)` with the default `abandon_on_cancel=False` does NOT keep the slot when the host task is cancelled by a plain `asyncio.Task.cancel()`: I probed it on the locked anyio 4.15.1 and the cancelled task finished at once and its limiter token was released while the worker thread was still running (shield only protects against anyio CancelScope cancellation, not native task cancellation). HASH-03 ("a cancelled or disconnected request keeps its slot until its hash has actually finished") therefore needs the slot lifetime decoupled from the request task: acquire the slot in the request task (cancellable wait), start the thread in an inner task, release the slot in a done-callback of the inner task, and await it through `asyncio.shield`. I probed that pattern too: cancelling a running request and a queued request left 2 borrowed tokens until the thread event was set, then 0.

The rate limiter needs a small change, not a rewrite. If a reservation is simply a failure entry written at arrival (before any await), and only a success removes its own entry, then cancellation, disconnect, wrong username, empty fields and exceptions all count as failures automatically with no `finally` bookkeeping, `Retry-After` already comes from the earliest-expiring entry (D-04), and the existing `int(300 - age) + 1` formula already rounds up (D-05). The existing helper names and unit tests stay valid.

**Primary recommendation:** Add `hash_password_async` / `verify_password_async` in `triggarr/auth.py` (per-event-loop `CapacityLimiter(min(2, cpu_count))` used as a slot counter via `acquire_on_behalf_of`, thread run in a shielded inner task, release in a done-callback); add `_reserve_attempt` / `_release_attempt` next to the existing limiter helpers in `routes.py` (reservation = timestamp entry added atomically with the check; success removes its own entry); swap the five call sites; write the tests first and record them failing.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Password hash/verify offload and concurrency cap | API / Backend (`triggarr/auth.py`) | -- | CPU-bound work must leave the event loop; one shared entry point |
| Failed-attempt limiting with reserve/refund | API / Backend (`routes.py` limiter helpers) | Middleware (Phase 94 reuse) | Per-IP in-memory state in the single worker |
| Basic-auth verify offload | API / Backend (`AuthMiddleware`) | -- | Same wrapper; limiting is Phase 94 |
| Lock scope for change/reset | API / Backend (`search_lock`) | -- | Unchanged (locked) |

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Phase 93 is NOT merged to `main` on its own. Production follows the `:main` image, so merging 93 alone would expose the offloaded-but-unlimited Basic path to production even without a version release, and direct-only access (milestone D-04) is not treated as sufficient restriction on guessing.
- **D-02:** Sequence: open the Phase 93 PR, complete its review/acceptance as normal; build Phase 94 on top of the Phase 93 branch; merge 93 then 94 in order only once BOTH have passed their checks; redeploy production only after both are merged. This pairs Basic's responsiveness improvement with its failure limit.
- **D-03:** Accepting Phase 93 does not lift the merge hold. The Phase 93 PR, STATE.md and the PR's checkpoint record must state the hold explicitly ("accepted, merge held for Phase 94") so no one merges it early. Phase 93 still offloads the Basic path as HASH-01 requires; the hold, not a scope change, closes the gap.
- **D-04:** Each in-flight reservation counts in the window from the moment it was made (its arrival), exactly like a recorded failure. When refused, `Retry-After` is the time until the earliest-expiring entry among everything currently consuming allowance (recorded failures plus in-flight reservations) leaves the 5-minute window.
- **D-05:** Round up: the `Retry-After` header seconds are rounded up, and the displayed minutes are rounded up from that. This is a conservative estimate, not an exact prediction: pending attempts may succeed and release their reservations sooner.
- **D-06:** Keep today's wording and response unchanged: "Too many login attempts, try again in N minute(s)" with status 429 and the existing template. The two assertions in `tests/test_auth_routes.py` (lines ~1162, ~1204) stay unmodified (HASH-02).
- **D-07:** Phase 93 is accepted on automated tests only; no built-image demo in this phase (built-image verification stays in Phase 95, COMPAT-01/02). Required evidence: responsiveness test (heartbeat/event-ordering, not wall-clock thresholds, real cost-12 hash) fails on pre-change code and passes on new code; cap test (never more than 2 concurrent hash operations, fewer on single-core, including cancellation/disconnect with no leaked slot and no slot released before its hash finishes; full capacity after a burst with disconnects); burst test (25-30 concurrent wrong passwords from one address cause at most 10 checks, rest refused; success refunds only its own reservation: 9 failures, success, failure not refused; retry timing follows D-04/D-05); compatibility (existing auth suite and rate-limit unit tests pass unmodified; concurrent password-change and reset protections hold).

### Claude's Discretion
- Offload mechanics, limiter lifecycle per event loop, reservation-token design, test fixtures, and log lines, within the research recommendations (`anyio.to_thread.run_sync` with a dedicated `CapacityLimiter`; keep existing helper names `_check_rate_limit`, `_record_failure`, `_reset_rate_limiter` because `tests/conftest.py` imports `_reset_rate_limiter`).
- How "fails on pre-change code" is demonstrated and recorded, as long as it is reproducible.

### Deferred Ideas (OUT OF SCOPE)
None. Basic-auth failure limit (RLIM-02) and wrong-username counting (RLIM-03) are Phase 94; lock scope for password change and reset is unchanged.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| HASH-01 | Hash/verify never block the loop on any of the 5 paths | Async wrappers + 5 call-site swaps (table below); heartbeat and gate-event tests |
| HASH-02 | Sign-in results unchanged (old hashes, same format/cost, 72-byte, wrong passwords, lock protections, existing suite) | Sync core untouched; wrapper preserves `ValueError` / `False` semantics; lock scopes untouched |
| HASH-03 | At most 2 concurrent checks (fewer on 1 core), queue not reject, slot held until hash finishes even on cancel | Per-loop limiter + shielded inner task + done-callback release (probed) |
| RLIM-01 | Burst of wrong guesses leads to at most 10 checks; success refunds only its own reservation; disconnect counts as failure | Reservation-as-failure-entry design below |
</phase_requirements>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| bcrypt | 5.0.0 (uv.lock) | Existing hashing, cost 12, unchanged | Releases the GIL (milestone STACK measured 3.8x on 4 threads) [CITED: .planning/research/SUMMARY.md] |
| anyio | 4.15.1 (uv.lock, transitive today) | `to_thread.run_sync`, `CapacityLimiter` | Primitive Starlette already uses; no new package [VERIFIED: uv.lock + installed source] |

No new packages. Declare `anyio` in `pyproject.toml` dependencies (e.g. `anyio>=4.5`, floor [ASSUMED]; lock will resolve to 4.15.1) and re-lock (`uv lock`); `uv.lock` project metadata changes only. Package legitimacy: not applicable beyond this (anyio is already locked and imported by starlette/httpx; slopcheck not run, no new install).

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| anyio limiter held by request task (`run_sync(..., limiter=L)` directly) | -- | REJECTED: slot released on native `Task.cancel()` while thread still runs (probed) |
| `asyncio.to_thread` / `run_in_executor(None)` | -- | Shared default executor would queue behind/ahead of config writes; no cap |
| Dedicated `ThreadPoolExecutor(2)` | -- | Works, but needs shutdown lifecycle; anyio path needs none |

**Version verification:** `uv.lock` pins anyio 4.15.1, bcrypt 5.0.0, starlette 1.10.0 [VERIFIED: uv.lock]. `CapacityLimiter(n)` constructs without a running loop on 4.15.1 (returns an adapter), but waiters are loop-bound, hence per-loop creation below.

## Architecture Patterns

### Flow
```
POST /login -> parse form -> _reserve_attempt(ip)  [sync, no await between check and append]
   |-- limited -> 429 (existing template), no hash, no slot
   `-- reserved (entry already counts as a failure, timestamp = arrival)
        -> username/password prechecks (short-circuit as today)
        -> await verify_password_async  -> acquire slot (queue, cancellable)
                                           -> inner task: anyio thread runs sync verify_password
                                              (slot released by inner-task done-callback)
        -> success AND client still connected: _release_attempt(token) (removes only own entry) + cookie
        -> success but client disconnected before the result (handler NOT cancelled): entry stays, no cookie
        -> anything else (wrong pw, cancel, exception): entry stays = counted failure
```
A disconnect does not cancel the handler (A2), so "never refund on cancel" is not enough on its own: the success branch must also know that the client has gone. See Pattern 3 and Open Questions (RESOLVED) item 3.
Basic auth: `await verify_password_async` only (no limiter this phase). Setup/change/reset: `await hash_password_async` / `await verify_password_async` in place, inside existing `search_lock`.

### Pattern 1: bounded, cancellation-safe offload (put in `triggarr/auth.py`)
**What:** slot lifetime tied to the thread, not the request task.
```python
# Source: probed locally against anyio 4.15.1 (scratchpad probe2.py); API per anyio docs
_limiters: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, CapacityLimiter]" = weakref.WeakKeyDictionary()
HASH_CONCURRENCY = max(1, min(2, os.cpu_count() or 1))   # read lazily so tests can patch os.cpu_count

def _get_limiter() -> CapacityLimiter:
    loop = asyncio.get_running_loop()
    lim = _limiters.get(loop)
    if lim is None:
        lim = _limiters[loop] = CapacityLimiter(_hash_concurrency())
    return lim

async def _run_bounded(fn, *args):
    lim, token = _get_limiter(), object()
    await lim.acquire_on_behalf_of(token)          # cancellable queue wait; nothing held if cancelled here
    try:
        inner = asyncio.ensure_future(to_thread.run_sync(fn, *args))   # default anyio limiter (40) for the thread itself
    except BaseException:
        lim.release_on_behalf_of(token); raise
    def _done(t):                                   # runs only when the thread has finished
        lim.release_on_behalf_of(token)
        if not t.cancelled():
            t.exception()                           # mark retrieved; avoids "never retrieved" noise
    inner.add_done_callback(_done)
    return await asyncio.shield(inner)              # request may be cancelled; inner (and slot) keep going
```
`hash_password_async(plaintext)` = `await _run_bounded(hash_password, plaintext)`; `verify_password_async` likewise. Exceptions (`ValueError` for >72-byte hashing) propagate unchanged through anyio and the shield, so existing `except ValueError` handlers keep working. The wrappers add no 72-byte check of their own: the sync core is the only source of truth (an earlier draft offered an optional early return in `verify_password_async`; not adopted, see Open Questions (RESOLVED) item 1).

Worker errors after caller cancellation (added at plan revision): the `_done` callback above only releases the slot and marks the exception retrieved. So that a failure is never lost silently, `_run_bounded` wraps `await asyncio.shield(inner)` in `except asyncio.CancelledError`, attaches a second done-callback there that logs one Loguru error line with `type(exc).__name__` only (no message, arguments or traceback), and re-raises. A done-callback runs on the event loop, never in the worker thread. An error with a caller still waiting propagates to that caller and is not logged here.

Rules: keep logging, `SecretStr`, and `app.state` out of the worker thread (pass `str`, get `bool`/`str`); the one log line described above runs on the event loop. Do not set `abandon_on_cancel=True`. `get_secret_value()` is called by the caller at the call site as today (project SecretStr rule).

### Pattern 2: reservation-as-failure-entry (in `routes.py`, beside existing helpers)
- `_reserve_attempt(ip) -> tuple[token | None, int]`: one synchronous block: run existing `_check_rate_limit` logic; if limited return `(None, retry_after)`; else append `now` (same eviction code as `_record_failure`) and return a token `(ip, now)`. No `await` inside.
- `_release_attempt(token)`: remove one occurrence of `token.ts` from `_login_failures[ip]` if the list/key still exist (no-op if pruned or evicted; delete empty list). Equal float timestamps are state-equivalent, so removing "one equal entry" is exactly "its own". No unique-counter tiebreak is used (Open Questions (RESOLVED) item 2).
- Keep `_check_rate_limit`, `_record_failure`, `_reset_rate_limiter` signatures; `_check_rate_limit` already counts all entries, so in-flight reservations count with arrival time and `Retry-After` is earliest-expiring (D-04) and rounded up (D-05). Nothing else needs to change in the 429 branch (D-06).
- Make the helper reusable for Phase 94 by keeping the dict as a parameter or a tiny class (`AttemptLimiter` with its own dict, max-IPs, window; module-level `_login_*` helpers delegate to a `_login_limiter` instance). If a class is used, `_reset_rate_limiter` must still clear it (conftest) and `_login_failures` must remain importable if any test uses it (none does today; only a comment mentions it).
- `login_post` order stays: form parse, reserve (replaces check), prechecks, `await verify_password_async`, success with the client still connected -> `_release_attempt` then cookie (Pattern 3 decides "still connected"); failure falls through to the existing re-render. Replace the trailing `_record_failure(client_ip)` call with nothing (entry already recorded); keep `_record_failure` for `test_reset.py` seeding and the unit tests.

### Pattern 3: client-disconnect watch (added at plan revision; in `triggarr/web/disconnect.py`)
**What:** a background task that awaits the request's `receive()` while the handler awaits the password check, and ends when `http.disconnect` arrives. After the check returns, the handler asks the watch whether the client has gone; if so it keeps the reservation and issues no cookie. The watch is an async context manager so its task is cancelled and awaited on every exit path.

**Why not `request.is_disconnected()`:** probed on the locked Starlette 1.10.0 / uvicorn 0.54.0 (scratchpad `probe_disc.py`, `probe_watch.py`). With no middleware it returns True after a disconnect. Under one or three `BaseHTTPMiddleware` layers (this app has three) it returns False even after the client has gone, with a raw ASGI disconnect and with a real uvicorn socket closed mid-request: it polls `receive` inside an already-cancelled scope, and the middleware's receive wrapper opens a task group that cannot complete there.

**Probe results for the watch (0 and 3 middleware layers, identical):** raw ASGI disconnect during the check -> seen; real uvicorn socket closed during the check -> seen; raw ASGI with no disconnect, `httpx` `ASGITransport`, Starlette `TestClient`, uvicorn with the client connected -> not seen (normal sign-in unaffected); native cancel of the handler during the check -> watch cleaned up, no pending task, no warning.

**Preconditions and limits:** start the watch only after the body is fully read (`await request.form()` has returned), so the only message left is `http.disconnect`. A disconnect that reaches the server in the same instant as the result, or one a reverse proxy does not pass on, is not seen; the refund then happens only for a correct password, and the party that left gets neither result nor cookie. A watch whose `receive()` raises is logged (type name only) and treated as "not gone". The type name logged is the leaf's: probed at plan revision 2 (Starlette 1.10.0, anyio 4.15.1, Python 3.11; scratchpad `probe_wrap.py`), each `BaseHTTPMiddleware` layer wraps an exception raised by the raw `receive` in one more single-member `ExceptionGroup` (0 layers: `RuntimeError`; 1: `ExceptionGroup[RuntimeError]`; 3: three nested groups), the response is still delivered and the app call raises nothing. The watch therefore steps through single-member groups before taking the type name, otherwise the log would always say "ExceptionGroup" in this app.

**Testing:** `httpx` cannot disconnect without cancelling the app task. Call the app directly with a `receive` callable that returns the body once and then, when a test event is set, `{"type": "http.disconnect"}`; await the app task to its normal end. Do not use `Task.cancel()` for these tests.

### Anti-Patterns to Avoid
- Treating a client disconnect as the same thing as task cancellation (a disconnect does not cancel the handler, so a correct-password attempt would be refunded after its client left).
- Using `request.is_disconnected()` behind `BaseHTTPMiddleware` (always False in this stack; probed).
- Holding the anyio limiter in the request task (slot freed on native cancel).
- Awaiting anything between the limit check and the reservation append.
- Releasing a reservation on exception/cancel paths (that would hand out free guesses by disconnecting).
- One module-global limiter shared across loops (loop-bound waiters; TestClient without `with` makes a fresh loop per request).
- Moving the new-password hash out of `search_lock` or changing lock scope (locked).

## Don't Hand-Roll
| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Thread dispatch | Own thread pool/executor lifecycle | `anyio.to_thread.run_sync` | Worker reuse, shutdown handled |
| Slot counting | Own semaphore with manual FIFO | `anyio.CapacityLimiter` with `acquire_on_behalf_of` | FIFO queue, cancel-safe wait, `statistics()` for tests |
| Password hashing | Anything new | existing sync `hash_password`/`verify_password` | Format/cost/72-byte parity (HASH-02) |

## Call Sites (verified in source)
| Site | Location | Change | Notes |
|------|----------|--------|-------|
| Login verify | `routes.py` ~2103, inside `if username and password and compare_digest(...) and verify_password(...)` | `await verify_password_async` in same short-circuit | plus reserve/release |
| Setup hash | `routes.py` 1928 | `await hash_password_async(password)` | not in try today; `ValueError` propagates same as before |
| Change verify | `routes.py` 2186, inside `search_lock` | await wrapper | keep lock, WR-01 comment |
| Change hash | `routes.py` 2196, inside lock, `except ValueError` | await wrapper | handler unchanged |
| Reset hash | `routes.py` 2597, inside lock after stamp/token check | await wrapper | rate window stamped before; no limiter change |
| Basic verify | `middleware.py` 193 in `_handle_basic_auth` (BaseHTTPMiddleware) | await wrapper | keep BaseHTTPMiddleware; imports at `middleware.py:15` and `routes.py:41,44` updated |

Tests build hashes at import with sync `hash_password` (`test_auth_routes.py:60` etc.); no test patches `verify_password`/`hash_password` in routes or middleware [VERIFIED: grep], so renaming the imported symbols is safe. Import `hash_password`/`verify_password` can stay for any other uses; ruff F401 will flag leftovers.

## Common Pitfalls
1. **Native cancel frees the anyio slot early.** See Summary. Guard test: cancel a running hash task with `task.cancel()` while the worker blocks on a `threading.Event`; assert `limiter.borrowed_tokens` stays at the cap until the event is set. This test fails against the naive `run_sync(limiter=L)` implementation, which makes it the proof the shield pattern is needed.
2. **Orphaned inner-task exception.** If the request was cancelled and the thread later raises, the exception must be retrieved (done-callback above).
3. **Per-loop limiter under tests.** `asyncio_mode=auto` gives each test its own loop; `TestClient` without a context manager creates a loop per request. A WeakKeyDictionary keyed by the running loop avoids stale loop-bound waiters; add `_reset_hash_limiters()` only for tests that patch `os.cpu_count`.
4. **cpu_count in containers.** `os.cpu_count()` ignores cgroup CPU limits; accepted (still bounded by 2). Handle `None` with `or 1`.
5. **Reservation vs existing semantic.** 10 recorded failures still block the 11th; 9 then a request is allowed (reserve makes 10 in flight; if it fails, 10 failures; next blocked). A success must remove its entry so 9F, S, F is not refused: verify in the integration test.
6. **Wrong-username/empty-field logins** never reach bcrypt but already count as failures; reservation preserves that (entry simply stays).
7. **Eviction at `_MAX_TRACKED_IPS`** may drop an IP whose reservation is in flight; `_release_attempt` must tolerate a missing key.
8. **Timing flake.** Never assert wall-clock thresholds; use event gating, relative gaps, and borrowed-token counts.
9. **Responsiveness via TestClient is invalid.** `TestClient` runs its own portal loop and serializes calls; use `httpx.AsyncClient(transport=ASGITransport(app))` in an async test so `/health` and `/login` share one loop (precedent: `tests/test_web.py:25,1621`).
10. **Disconnect is not cancellation.** See Pattern 3. A test that only calls `task.cancel()` does not cover a client that disconnects, and `request.is_disconnected()` is blind behind `BaseHTTPMiddleware`.

## Code Examples

### Deterministic responsiveness (gate-event, no timing)
```python
# Pre-change code runs the gated function ON the loop, so the loop can never set `gate` -> wait times out -> fail.
def gated_verify(plain, hashed):
    assert gate.wait(timeout=3), "event loop was blocked: gate never set"   # False on pre-change
    return True
async def test_health_completes_while_verify_in_flight(monkeypatch):
    monkeypatch.setattr("triggarr.auth.verify_password", gated_verify)
    task = asyncio.create_task(verify_password_async("x", "h"))
    await asyncio.sleep(0)               # let it reach the thread
    r = await client.get("/health")      # ASGITransport on same loop
    assert r.status_code == 200
    gate.set(); assert await task is True
```
For the pre-change failure, the test must exercise the real call path (e.g. POST `/login` via `AsyncClient` with the module attribute patched at the symbol the handler resolves) so the same test file runs red on the old handlers. Use `timeout` 2-3 s so red fails fast.

### Real cost-12 heartbeat (D-07)
Run a heartbeat `while not done: await asyncio.sleep(0.001); stamp times`; start one real `verify_password` of a cost-12 hash via the code path under test; assert `max_gap < 0.5 * hash_duration` (relative, measured in the same run). Pre-change max gap approximately equals the whole hash duration.

### Burst test
Under `ASGITransport`, fire 30 concurrent wrong-password POSTs from one `client=("9.9.9.9", 1)` transport; patch the sync verify with a counting wrapper; assert count <= 10, count of 429 >= 20, all non-429 are the 200 "Invalid username or password" page. Use `ASGITransport(app, client=("9.9.9.9", 123))` to set `request.client.host`.

## State of the Art / Evidence
| Old | Current | Impact |
|-----|---------|--------|
| Sync bcrypt on loop; limiter safe only because loop blocked | Offloaded hash; limiter must reserve before the await | Reservation required in same change |

## Assumptions Log
| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `anyio>=4.5` is an adequate declared floor | Standard Stack | SUPERSEDED: plan 93-01 declares `anyio>=4.15`, because the cancellation behavior was probed on 4.15.1 only |
| A2 | Uvicorn/Starlette do not natively cancel handler tasks on disconnect for plain endpoints, so cancellation matters mainly for `BaseHTTPMiddleware` task groups, shutdown, and tests | Pitfalls | CONFIRMED by probe at plan revision (handler ran to its end after a real socket close). The earlier "design is safe either way" was wrong for RLIM-01: because the handler is not cancelled, a correct-password attempt would be refunded after its client left. Handled by Pattern 3 |

## Open Questions (RESOLVED)

All questions are closed. Resolutions were made at planning (2026-11-30) and are final for this phase.

1. **Should `verify_password_async` short-circuit >72-byte passwords before queueing?** RESOLVED: no (plan 93-01, planner decision 1). The sync `verify_password` already returns `False` for them before any bcrypt work, so the offloaded call costs microseconds and a slot is held only for that long; keeping the 72-byte rule in exactly one place (the sync core) matters more for HASH-02 than the saving. This replaces the research recommendation ("yes, cheaper"); Pattern 1 above is updated to match. No product impact either way: results are identical.
2. **`_release_attempt` strictness on equal timestamps.** RESOLVED: no unique-counter tiebreak (plan 93-02, planner decision on question 2). A reservation is identified by client address plus arrival timestamp; entries with equal timestamps are interchangeable, so removing one equal entry is exactly releasing its own. `release` is call-at-most-once, and `test_reserve_release_with_equal_timestamps_removes_exactly_one` pins the behavior. Pattern 2 above is updated to match.
3. **Does "never refund on cancel" cover a client disconnect?** (raised by the plan check, not in the original research) RESOLVED: no; handled by Pattern 3 (plans 93-03 and 93-04). A disconnect does not cancel the handler, so the login handler watches for `http.disconnect` while the check runs and refunds only when the password was correct and the client was not seen to disconnect. `request.is_disconnected()` was probed and rejected (False behind `BaseHTTPMiddleware`). Tested with a raw ASGI disconnect and no `Task.cancel()`.

## Environment Availability
| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| uv / Python 3.11+ | tests | yes | uv run works | -- |
| anyio | offload | yes | 4.15.1 | -- |
| CPU cores | cap test | 10 here | -- | test patches `os.cpu_count` |

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9 + pytest-asyncio (`asyncio_mode = "auto"`), httpx `ASGITransport` for single-loop tests |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` |
| Quick run command | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_helpers.py tests/test_auth_routes.py -x -q` |
| Full suite command | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| HASH-01 | `/health` + heartbeat progress during login, setup, change, reset, Basic verify (gate-event + real cost-12 heartbeat) | async integration | `uv run pytest tests/test_auth_hashing_async.py -k responsiveness -x` | Wave 0 |
| HASH-02 | Pre-change `$2b$12$` hash verifies; new hash prefix/cost same; >72 bytes: hash raises `ValueError`, verify `False` on every path; wrong passwords rejected on Forms/Basic/change; existing suite unmodified; change/reset lock protections | unit + existing | `uv run pytest tests/test_auth_helpers.py tests/test_auth_routes.py tests/test_auth_middleware.py tests/test_auth_integration.py tests/test_reset.py -x -q` | existing + Wave 0 |
| HASH-03 | Max concurrency == cap (2; 1 when `cpu_count` patched to 1); queued not rejected; cancel running keeps slot until gate set; cancel queued holds none; capacity restored after burst with disconnects | async unit | `uv run pytest tests/test_auth_hashing_async.py -k "cap or cancel" -x` | Wave 0 |
| RLIM-01 | 30 concurrent wrong passwords -> <=10 checks, rest 429; 9F, S, F not refused; cancelled request counts as failure; client disconnect during a correct-password check with the request NOT cancelled counts as failure (raw ASGI `http.disconnect`); Retry-After from earliest entry, rounded up; existing unit tests pass | async integration + unit | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_routes.py -k "rate or reserv or burst or disconnect" -x` | Wave 0 + existing |

### Sampling Rate
- **Per task commit:** quick run command
- **Per wave merge:** full suite command
- **Phase gate:** full suite green; red-run evidence of new tests recorded (see below)

### Red evidence (D-07)
Plan A commits tests only and records the failing run output (heartbeat/gate/cap/burst tests red against the unchanged handlers; the gate test fails by its 3 s timeout). Plan B implements; green run recorded. Reproducible alternative: `git stash`-free check by running the new test file at the Plan A commit (`git checkout <planA-sha> -- ` is unnecessary; just run at that commit). No worktree commits (project rule).

### Wave 0 Gaps
- [ ] `tests/test_auth_hashing_async.py` -- covers HASH-01/03, RLIM-01 (new)
- [ ] Extend `_reset_rate_limiter` to clear any new limiter state (conftest already calls it)
- [ ] Add `anyio` to `pyproject.toml` and re-lock

## Security Domain

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | bcrypt cost 12 unchanged; rate limit holds under concurrency |
| V3 Session Management | no change | cookie code untouched |
| V4 Access Control | no change | -- |
| V5 Input Validation | yes | 72-byte check preserved in sync core |
| V6 Cryptography | yes | never hand-roll; reuse bcrypt |

### Known Threat Patterns
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Concurrent guess burst bypassing limiter | Elevation | reserve-before-await |
| Free guesses by disconnecting | Elevation | reservation refunded only on a success delivered to a client that is still connected (never on cancel, exception or disconnect) |
| CPU exhaustion via hash flood | DoS | cap 2 + limiter in front (Basic gap closed in Phase 94, merge held per D-01..D-03) |
| Secrets in logs/worker thread | Info disclosure | pass only str/bool through the thread; no logging in worker |

## Project Constraints (from CLAUDE.md)
- Python 3.11+, ruff (E,F,I,UP,B,SIM), line length 120; Loguru only; SecretStr `.get_secret_value()` at the call boundary only.
- pytest-asyncio auto mode; atomic writes untouched.
- One PR per phase, commit on the phase branch (no worktree commits), no docs-only PRs; offer `/deep-review` before pushing; after BM review run the paired Codex pass; high-risk checkpoint expected (auth code) needing vibe-check; state the merge hold (D-03) in the PR, STATE.md and checkpoint record, following `docs/PLANNING-FORMAT.md`.
- Existing auth tests must pass unmodified; `.planning/` files need `git add -f`.

## Sources
### Primary (HIGH)
- Repo source: `triggarr/auth.py`, `triggarr/web/routes.py` (1928, 2018-2133, 2160-2230, 2540-2630), `triggarr/web/middleware.py` (173-218), `tests/conftest.py`, `tests/test_auth_routes.py` (1066-1215), `pyproject.toml`, `uv.lock`
- Installed anyio 4.15.1 `_backends/_asyncio.py` (`run_sync_in_worker_thread`, `CapacityLimiter`) and local probes (cancellation releases native-cancelled slot early; shielded inner-task pattern holds it)
- Installed Starlette 1.10.0 `requests.py` (`is_disconnected`) and `middleware/base.py` (`receive_or_disconnect`, `wrapped_receive`), uvicorn 0.54.0, and local probes at plan revision (disconnect watch seen / `is_disconnected` blind behind `BaseHTTPMiddleware`)
### Secondary (MEDIUM)
- `.planning/research/SUMMARY.md` (bcrypt GIL measurement, hardware dependent)
### Tertiary (LOW)
- None

## Metadata
**Confidence breakdown:** Standard stack HIGH (no new deps); Architecture HIGH (probed); Pitfalls HIGH.
**Research date:** 2026-11-30
**Valid until:** 2026-12-30
