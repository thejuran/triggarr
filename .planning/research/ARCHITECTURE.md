# Architecture Patterns: v2.15 Authentication Safety & Responsiveness

**Domain:** Auth hardening on an existing single-process FastAPI + APScheduler app
**Researched:** 2026-11-30 (code read at branch milestone-v2.15-start, HEAD eacb4d21)
**Overall confidence:** HIGH for call sites and ordering (read directly from source); MEDIUM for uvicorn forwarded-header semantics (README and code agree, not re-verified against uvicorn docs this session)

## Recommended Architecture

No new components. Two small, surgical changes plus a verification pass:

1. An async wrapper pair in `triggarr/auth.py` (`hash_password_async`, `verify_password_async`) that run the existing synchronous bcrypt functions in a worker thread. The sync functions stay (tests and any sync caller use them).
2. A rate-limiter "reserve before await" change in `triggarr/web/routes.py` so the new await gap cannot be used to bypass the limit.

Everything else (middleware order, exempt prefixes, Origin check, cookie/CSP) is review-then-fix-only-if-reproduced. Nothing there needs a structural change.

### Component Boundaries

| Component | File:line | Change | Responsibility |
|-----------|-----------|--------|----------------|
| `hash_password` / `verify_password` | `triggarr/auth.py:13` / `:32` | Keep unchanged | Pure sync bcrypt (rounds=12, 72-byte guard) |
| `hash_password_async`, `verify_password_async` | `triggarr/auth.py` (NEW) | New | `await asyncio.to_thread(...)` wrappers; sole entry point for request handlers |
| `_login_failures`, `_check_rate_limit`, `_record_failure` | `routes.py:2019-2064` | Modified | Per-IP failure list; needs reserve/refund semantics |
| `login_post` | `routes.py:2066-2147` | Modified | Check (2080) -> verify (2103) -> record failure (2121) |
| `AuthMiddleware._handle_basic_auth` | `middleware.py:175-218` | Modified | Basic verify at 193; currently NOT rate-limited |
| `setup_post`, `change_password`, `reset_confirm` | `routes.py:1928`, `2186/2196`, `2597` | Modified | Swap to async wrappers |
| `is_secure_request` | `web/security.py:8` | Review only | Trusts only `request.url.scheme` (good) |
| uvicorn config | `__main__.py:76-84` | Review only | `proxy_headers=True`, `forwarded_allow_ips=get_trusted_proxy_ips()` (default `127.0.0.1`) |

### Complete call-site map

`hash_password` (all synchronous, all on the event loop today):

| Site | Line | Context |
|------|------|---------|
| `setup_post` | `routes.py:1928` | Before `search_lock`; state re-checked inside the lock at 1938-1942, so offloading is safe (two concurrent setups: loser gets the "setup=done" redirect) |
| `change_password` | `routes.py:2196` | INSIDE `search_lock`; `except ValueError` (72-byte) at 2197 must be preserved |
| `reset_confirm` | `routes.py:2597` | INSIDE `search_lock`; `except ValueError` must be preserved |

`verify_password`:

| Site | Line | Context |
|------|------|---------|
| `login_post` | `routes.py:2103` | After `_check_rate_limit` (2080); failure recorded at 2121 |
| `change_password` | `routes.py:2186` | INSIDE `search_lock`; no rate limit (session-authenticated only) |
| `AuthMiddleware._handle_basic_auth` | `middleware.py:193` | Runs for EVERY Basic-mode request that has no valid cookie/X-Api-Key; no rate limit; sets cookie on success so repeat hashing is limited to cookie-less clients |

Rate limiter users: `login_post` (routes.py:2080, 2121; `_login_failures`, 10 attempts / 300 s per IP, 10 000 IP cap) and a separate `last_reset_time` per-IP stamp for `reset_confirm` (routes.py:2539-2554, `confirm_<ip>`, checked before and again inside `search_lock`). Test hooks: `_reset_rate_limiter` imported by `tests/conftest.py:12` (autouse fixture).

### Rate-limit ordering and the race (the key integration risk)

Today, in `login_post`, `_check_rate_limit` -> `verify_password` -> `_record_failure` has NO `await` between them (the only awaits are `request.form()` earlier). Because bcrypt blocks the loop, the whole sequence is atomic with respect to other requests. So the current code is race-free by accident of being synchronous.

Offloading `verify_password` inserts an `await` between check and record. N concurrent bad guesses from one IP would all pass the check (count still below 10), each hash in a thread, and only then record failures. That lets a client exceed the 10-attempt budget by roughly the concurrency (bounded by the thread pool, default `min(32, cpu+4)`, plus request queue). This is a real regression risk the offload would introduce, not a pre-existing bug.

Recommended fix (opinionated): **reserve a slot before the await, refund on success.**

```python
# login_post, after the 429 check
_record_failure(client_ip)          # reserve: count the attempt BEFORE hashing
ok = bool(username and password and secrets.compare_digest(...)
          and await verify_password_async(password, hash))
if ok:
    _refund_failure(client_ip)      # pop the one timestamp we just added
    ...success path...
```

Why this over a per-IP lock: no new lock lifecycle, no head-of-line blocking, check+reserve stays synchronous (atomic on the single loop). Trade-off: a legitimate success must refund exactly its own reservation (remove the specific timestamp, not "last one", since other requests interleave). Implement `_check_and_reserve(ip) -> (limited, retry_after, token)` and `_release(ip, token)`. Also keep the existing semantics that a 429 is returned before any credential work, and that successes do not consume budget.

Alternative if refund bookkeeping feels fragile: an `asyncio.Semaphore(1)` around the verify for the login route only. Simpler to reason about but serialises all logins (about 250 ms each) and lets one attacker's queue delay the operator. Not recommended.

Other ordering notes:
- `reset_confirm` already stamps the rate window inside `search_lock` before hashing, and the token compare precedes the hash, so the offload there is safe. The stamp happens before any await-hash, so no new race.
- `change_password` verifies inside `search_lock` (TOCTOU guard WR-01). Offloading inside the lock is safe: the lock is an `asyncio.Lock`, held across an await is fine. Side effect to document: the lock (also used by search cycles) is held for about 250-500 ms of hashing (verify + hash = two bcrypt runs); scheduled cycles wait but the loop is no longer blocked. Do NOT move hashing outside the lock in this milestone (would reopen WR-01 semantic questions).
- Basic auth (`middleware.py:193`) has no limiter at all. Offload alone is behavior-preserving (requirement says "rate limiting unchanged"). Adding a limiter there is a boundary-review finding to reproduce first, not part of the offload. Note that `_handle_basic_auth` is a `@staticmethod` in a `BaseHTTPMiddleware`; awaiting `to_thread` there is fine.
- Thread-pool starvation: `asyncio.to_thread` uses the loop's default executor, which is also used by `run_in_executor(None, _atomic_toml_write, ...)` (routes.py:797, 913, 1065, 1966, 2217) for config writes. A burst of bcrypt calls (about 250 ms each, bcrypt releases the GIL) could queue config writes behind them. Recommended: a small dedicated `ThreadPoolExecutor(max_workers=2)` for hashing, created at module import in `auth.py` (bounded concurrency also bounds attacker CPU use). Confirm bcrypt releases the GIL (it does in the Rust-backed releases; verify in the phase with the "other requests progress" test below rather than assuming).

### Client IP derivation and proxy trust

- All code reads `request.client.host` (middleware.py:178, routes.py:2079, 2539). No code parses `X-Forwarded-For` itself; uvicorn does when `proxy_headers=True` and the immediate peer is in `forwarded_allow_ips`.
- `__main__.py:81-82`: `proxy_headers=True`, `forwarded_allow_ips=get_trusted_proxy_ips()`, default `"127.0.0.1"`; env `TRUSTED_PROXY_IPS`; `*` logs a warning (lines ~48-52). Binds `0.0.0.0:8484`.
- Consequences to verify (reproduce-first, not assumed defects):
  1. Default Docker deployment behind a proxy on another container: peer is the proxy's bridge IP, not in `127.0.0.1`, so forwarded headers are ignored and EVERY user shares one rate-limit bucket (one attacker can lock the operator out for 5 minutes; also the opposite, no per-client throttling). Documented behavior (README 278-284) but the lockout is worth a reproduction test.
  2. `TRUSTED_PROXY_IPS=*`: spoofable XFF bypasses the limiter (acknowledged in the comment at routes.py:2076-2078; README says do not use `*`).
  3. `X-Forwarded-Proto`: `is_secure_request` uses only `request.url.scheme`; existing tests already assert a spoofed header from an untrusted peer does not set `Secure` (`tests/test_auth_middleware.py:260`, `tests/test_auth_routes.py:382, 454, 558`). TestClient peer is `testclient`, never a trusted proxy, so a test with a TRUSTED peer needs a real uvicorn or a hand-built ASGI scope with `client=("127.0.0.1", ...)` run through uvicorn's `ProxyHeadersMiddleware`.
  4. `OriginCheckMiddleware` compares `Origin`/`Referer` netloc to the raw `Host` header, not to proxy-forwarded host. A proxy that rewrites `Host` (or an `X-Forwarded-Host` setup) would produce false 403s on same-origin POSTs. Verify in the compatibility phase against a real proxy config.
- Test gap: `tests/test_root_path.py:46-69` only asserts config values (flags and env default), not behavior. Behavioral proxy tests are missing.

### Auth-boundary review: hypotheses to reproduce

Middleware order (`__main__.py:63-65`): last-added runs first, so AuthMiddleware -> OriginCheckMiddleware -> SecurityHeadersMiddleware wrapping routes. Note unauthenticated POSTs are rejected by auth before Origin is evaluated; Origin only matters for authenticated/exempt POSTs (`/login`, `/setup`, `/reset/*`, plus Basic/session-cookie users).

| Hypothesis | Location | Initial read | How to reproduce |
|------------|----------|--------------|------------------|
| Missing Origin AND Referer allowed on POST | `middleware.py:~88-96` | By design, tested (`tests/test_middleware.py:70`). Modern browsers always send Origin on cross-site POST; risk is non-browser clients (not CSRF) and `Origin: null` (blocked, netloc empty). Likely RULED OUT for browsers; probe Basic-mode (credentials auto-attached) with referrer-stripped cross-site form post | Failing request test with `Origin: null`, no-Origin + Basic creds |
| Exempt prefixes are un-bounded `startswith` | `middleware.py:25, 118` (`/health`, `/static`, `/login`, `/setup`) | Latent only: routes today are exactly `/health`, `/setup`, `/login` (grep of routes.py shows no collisions; `/static` is a mount). `/healthz`, `/loginx`, `/setup/anything` would be exempt if ever added or if 404-handling differs. Reset already uses exact-or-`/reset/`. Low severity, cheap to tighten | Request `/loginfoo` and `/health/../x` unauthenticated; assert 401/302 not 404/200 |
| Also check `request.url.path` vs `root_path` and encoded slashes | `middleware.py:104, 118` | Path normalization differences (`//login`, `%2e`) | Parametrised path-variant test |
| Limiter key shared by all users behind an untrusted proxy | routes.py:2079 | See above; documented | Test with two simulated clients through an untrusted peer |
| Basic auth has no limiter | `middleware.py:193` | Reproducible by inspection: unlimited guesses at bcrypt cost; mitigated by the 250 ms hash cost. Decide: add limiter or document (do not add silently) | 12 bad Basic attempts, observe no 429 |
| Cookie flags | login/setup/pw-change/basic `set_cookie` | `httponly`, `samesite=lax`, `secure` from scheme, `max_age` 30 d. No `path` set (default `/`). Consistent across sites | Parametrised assertion over all five set_cookie sites |
| CSP | `middleware.py:60-74` | Nonce per request; `style-src 'unsafe-inline'` (accepted, noted). Streaming/error responses: confirm CSP is set on 4xx/5xx and middleware-generated 401/403 responses | Header assertion across response types |

Remember the milestone rule: fix only what reproduces; HX-Request alone is not CSRF proof; no new auth modes or CSRF tokens.

## Data Flow Changes

Login (after change):
`POST /login` -> form parse -> `_check_and_reserve(ip)` (sync, atomic) -> 429 if limited -> `await verify_password_async` (worker thread; loop serves other requests and scheduler jobs) -> success: refund reservation, set cookie, 303; failure: reservation stands, render error.

Setup / change-password / reset-confirm: same flow as today, with `await *_async` replacing the sync call; lock scopes unchanged.

Basic auth: `await verify_password_async` inside `_handle_basic_auth`; no limiter change in the offload phase.

## Patterns to Follow

### Pattern 1: Async wrapper, sync core
**What:** keep `hash_password`/`verify_password` pure and sync; add awaitable wrappers using a bounded executor.
**When:** every request-path call site (6 sites above).
**Example:**
```python
_HASH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bcrypt")

async def verify_password_async(plaintext: str, hashed: str) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_HASH_EXECUTOR, verify_password, plaintext, hashed)
```
Exceptions propagate through the await, so `except ValueError` around `hash_password_async` still works.

### Pattern 2: Reserve-then-refund limiter
See race section. Matches the existing in-lock "stamp before validation" discipline in `reset_confirm` (D-15).

### Pattern 3: Reproduce-then-fix
Each boundary hypothesis becomes a failing test first; if it passes (cannot reproduce) it is kept as a regression test and recorded as "ruled out" in the phase summary.

## Anti-Patterns to Avoid

### Anti-Pattern 1: Offloading without fixing the check/record gap
Makes the 10-attempt limit soft under concurrency. Always ship the reserve-before-await change in the same phase as the offload.

### Anti-Pattern 2: Using Starlette `run_in_threadpool` / `asyncio.to_thread` with the default executor for hashing
Shares the pool with atomic config writes; a hash burst delays settings saves. Use a dedicated bounded executor.

### Anti-Pattern 3: Hashing outside `search_lock` to "reduce lock time"
Changes TOCTOU guarantees (WR-01, D-08). Out of scope.

### Anti-Pattern 4: Reading `X-Forwarded-*` in app code
Existing rule; keep it. Only `request.client`/`request.url.scheme` after uvicorn processing.

### Anti-Pattern 5: Changing hash cost or algorithm in this milestone
Rounds=12 stays; existing stored hashes must keep verifying (compatibility requirement).

## How to prove "other requests progress during hashing"

Test layout today: unit/integration tests are flat in `tests/` (`test_auth_helpers.py`, `test_auth_routes.py`, `test_auth_middleware.py`, `test_auth_integration.py`, `test_middleware.py`, `test_reset.py`), using sync `fastapi.testclient.TestClient` (which cannot prove concurrency, as it drives the app serially). `pytest-asyncio` runs with `asyncio_mode=auto`. A browser suite exists in `tests/e2e/` (Playwright, collected only with `TRIGGARR_E2E_IMAGE`) and `tests/harness/` for the real-image stack.

Recommended proof, in a new `tests/test_auth_offload.py`:
1. **Heartbeat test (primary):** build the app, use `httpx.AsyncClient(transport=httpx.ASGITransport(app=app))` inside an async test. Start a background task that increments a counter every 10 ms with `asyncio.sleep(0.01)`. Concurrently `await client.post("/login", ...)` with a valid credential at real cost 12. Assert the heartbeat advanced many ticks (for example at least 10) during the hash. Pre-change this fails (loop blocked, counter about 0-1); that failing run is the reproduction. Use a generous threshold and a real cost-12 hash so timing is not flaky (hash is about 200-400 ms, 10 ms ticks).
2. **Concurrent request progress:** `asyncio.gather` a slow login with a `GET /health` and assert `/health` completes before the login (record completion order or timestamps).
3. **Race test for the limiter:** fire 30 concurrent bad logins from one fake IP (ASGITransport `client=("1.2.3.4", 1)`), then assert at most 10 were verified (patch `verify_password` with a counting stub that sleeps 50 ms, or count via monkeypatch) and the remainder got 429. This test fails if reservation is omitted.
4. **Success refunds reservation:** 9 failures, then 1 success, then 1 more failure is not limited.
5. **Behavior parity:** existing 109+ auth tests, `_check_rate_limit` unit tests (`test_auth_routes.py:1066-1200`) keep passing; adjust only if the helper signatures change (keep `_check_rate_limit` and `_record_failure` names; add new helpers rather than renaming, because `tests/conftest.py` and tests import them).
6. **Scheduler non-stall (optional):** with a real APScheduler job on the loop, assert a tick fires during a hash. The heartbeat test already proves the loop is free; scheduler test is belt and braces.
7. **Compatibility:** assert a hash produced by the OLD code path (fixture string, `$2b$12$`) verifies via `verify_password_async`; assert 72-byte boundary behavior unchanged (`hash_password_async` raises `ValueError`, `verify_password_async` returns False).

For proxy/IP behavior needing a real peer address, use a hand-built ASGI scope through uvicorn's `ProxyHeadersMiddleware`, or the existing `tests/harness` stack (real container) in the compatibility phase.

## Suggested Build Order and Phase Boundaries

Numbering continues from Phase 92 (so 93+). Three phases, each one PR per project convention (no docs-only PRs; planning files ride with the phase PR).

1. **Phase 93: Password hashing off the event loop (999.4).** Do first: highest user value, well-defined, and the later review phases benefit from stable async verify.
   - Plan A (test first): heartbeat, concurrent `/health`, limiter-race, refund, hash-compat tests (watch heartbeat and race tests fail/behave as expected pre-change).
   - Plan B: `auth.py` async wrappers + bounded executor; swap the 6 call sites; reserve/refund limiter in `login_post`. Preserve `ValueError` handling (2197, 2597) and lock scopes.
   - Risk class: sensitive auth code, expect high-risk checkpoint (vibe-check per project rules). Pitfall avoided: soft rate limit.
   - Dependency: none.
2. **Phase 94: Auth-boundary review, reproduce then fix (999.10 narrowed).** Plan 1: write the characterization/failing tests for every hypothesis in the table (no production edits), record each as REPRODUCED / RULED OUT with evidence. Plan 2: fix only reproduced items, one focused regression test each; document accepted behaviors (missing Origin allowed, Basic unlimited, shared bucket behind untrusted proxy) instead of changing them unless the owner decides otherwise (product decision). Depends on Phase 93 only for Basic-auth/limiter changes (if a Basic limiter is chosen it should build on the async verify). Can run after or in parallel with 93 on separate files, but one-PR-per-phase sequencing makes serial simpler. If a finding is an active exploitable bypass, pull the fix forward into its own early plan.
3. **Phase 95: Compatibility verification.** Last, against the built image: (a) real-container browser checks via the existing `tests/e2e` and `tests/harness` suites (setup, login, logout, password change, reset, with hashes created before the change), (b) deployed checks on the NAS behind the real proxy path: Secure cookie, Origin/Host behavior, client IP in rate-limit logs, (c) confirm an existing production `triggarr.toml` hash still logs in, and scheduled search cycles continue during a login burst. Deployed browser checks must follow the repo's live-sandbox rules (stop and ask on unlisted settings, no password leakage into transcripts).

**Ordering rationale:**
- Offload before review: the review may touch the same handlers; one change at a time keeps blame clear, and the limiter race fix is a prerequisite for any limiter conclusions.
- Reproduce before fix: the milestone requires evidence-backed changes; Plan 1/Plan 2 split enforces it.
- Compatibility last: needs the final code and a built image.

**Research flags:**
- Phase 93: standard patterns, no deeper research; do verify bcrypt GIL release empirically via the heartbeat test.
- Phase 94: needs hands-on reproduction (cannot be settled by reading); confirm uvicorn `ProxyHeadersMiddleware` semantics (rightmost-untrusted XFF handling, `*`) against current uvicorn docs before writing proxy tests.
- Phase 95: needs owner involvement for NAS/proxy access; exact proxy topology of the production deployment is unknown to this research (LOW confidence on how production is fronted).

## Scalability Considerations

| Concern | Single operator (target) | Burst of logins | Many users |
|---------|--------------------------|-----------------|------------|
| bcrypt CPU | Negligible | Bounded by 2-worker executor; others queue, loop stays free | Not a target (single-user app, single worker) |
| Limiter state | In-memory dict, cap 10 000 IPs | Reservation keeps count exact | Would need shared store if multi-worker (already noted at routes.py:2018) |
| `search_lock` hold time | About 250 ms (hash inside lock) | Serialises with cycles | Acceptable |

## Sources

- Direct source reads: `triggarr/auth.py`, `triggarr/web/middleware.py`, `triggarr/web/security.py`, `triggarr/__main__.py`, `triggarr/web/routes.py` (1896-2250, 2019-2147, 2514-2610), `tests/conftest.py`, `tests/test_auth_routes.py`, `tests/test_root_path.py`, `tests/test_middleware.py`, `README.md` 223-290 (HIGH)
- `.planning/PROJECT.md` v2.15 section (HIGH)
- uvicorn proxy-header semantics: from the code/README and prior knowledge only; not re-verified against uvicorn docs this session (MEDIUM, verify in Phase 94)
