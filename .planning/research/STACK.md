# Technology Stack

**Project:** Triggarr v2.15 Authentication Safety & Responsiveness
**Researched:** 2026-11-30
**Confidence:** HIGH. Versions come from `uv.lock`. Behavior claims were checked against the installed source in `.venv/` (uvicorn, starlette, anyio) and by a local timing test of bcrypt.

## Verdict

**No new runtime or dev dependencies.** Everything this milestone needs is already installed. The work is a change to how existing libraries are called, plus a boundary review that needs only tests and code reading.

## Current Versions (from uv.lock)

| Package | Locked version | Relevance |
|---------|---------------|-----------|
| bcrypt | 5.0.0 | Hashing and checking; releases the GIL (verified below) |
| starlette | 1.10.0 | Provides `run_in_threadpool` and `BaseHTTPMiddleware` |
| anyio | 4.15.1 | Provides `to_thread.run_sync` and `CapacityLimiter` |
| uvicorn | 0.54.0 | `ProxyHeadersMiddleware` (trusted-proxy handling) |
| fastapi | 0.162.5 | Unchanged |
| itsdangerous | 2.2.0 | Unchanged (session signing is microseconds, stays inline) |
| Python | 3.13 in the image (local dev venv runs 3.14.5) | Unchanged |

## Recommended Approach: Offloading bcrypt

### Core decision

Use **`anyio.to_thread.run_sync(fn, *args, limiter=AUTH_HASH_LIMITER)`** with a **dedicated `anyio.CapacityLimiter`**, wrapped in two small async helpers in `triggarr/auth.py` (for example `hash_password_async` and `verify_password_async`). The sync `hash_password` and `verify_password` stay unchanged, so existing tests and the 72-byte `ValueError` behavior are preserved. Route and middleware call sites switch to the async helpers (routes.py ~1928, 2103, 2186, 2196, 2597 and middleware.py:193).

### Why bcrypt can be threaded (verified)

bcrypt 5.0.0 is a Rust extension and releases the GIL during `hashpw` and `checkpw`. I measured this locally on bcrypt 5.0.0 at cost 12:

- 4 `checkpw` calls in sequence took 0.861 s, about 215 ms each.
- The same 4 calls on 4 threads took 0.225 s, a speedup of about 3.8x.

Threads therefore give real parallelism and keep the event loop free. A process pool is unnecessary: it would cost startup time and pickling, and it would complicate a single-process daemon. The GIL release is MEDIUM-HIGH confidence. It rests on my measurement; the bcrypt changelog search found no explicit statement. Add a regression test that asserts the loop stays responsive during a hash, not one that depends on bcrypt internals.

### Option comparison

| Option | Verdict | Why |
|--------|---------|-----|
| `asyncio.to_thread` | Reject | It uses the loop's default executor (`min(32, cpu+4)` workers) with no cap you control. It also bypasses the anyio limiter that Starlette and FastAPI use. |
| `starlette.concurrency.run_in_threadpool` | Reject | It is a thin wrapper over `anyio.to_thread.run_sync(partial(...))` and takes no `limiter` argument (checked in the installed source). It would draw on the shared 40-token default limiter. |
| `anyio.to_thread.run_sync` with a dedicated limiter | **Use** | It is the same primitive Starlette uses, and it is already a transitive dependency. The `limiter=` argument caps concurrent hashes without touching the shared pool. |
| Custom `ThreadPoolExecutor` | Reject | It means lifecycle and shutdown code and gives no benefit over a limiter. |
| `ProcessPoolExecutor` | Reject | Needless complexity, since bcrypt already releases the GIL. |

### Concurrency cap (sizing)

- The default anyio limiter has 40 tokens and is shared by every sync endpoint, file response, and `run_in_threadpool` call. Hashes sharing it could starve those paths. Each hash is about 200 to 250 ms of pure CPU.
- Use a dedicated `CapacityLimiter(N)` with `N = min(4, os.cpu_count() or 1)`. Reasoning: more concurrent hashes than cores add no throughput, and 4 bounds worst-case CPU burn. On a 1-CPU NAS container N becomes 1, which is correct and still leaves the loop free.
- Excess logins queue on the limiter (an async wait, so the loop is not blocked). Throughput is about N / 0.22 s, roughly 18 hashes per second at N=4.
- **Order matters.** Keep the rate-limit check **before** the hash. The in-memory limiter then rejects floods cheaply, and the limiter queue only ever holds requests that passed rate limiting. Do not move the hash ahead of the rate limiter.
- Optional (for the roadmap to decide): put a short timeout around the limiter wait with `anyio.fail_after(...)`, returning a generic 503, or accept unbounded queueing. Given the rate limiter, queueing is acceptable.
- **Integration gotcha:** in anyio 4.x, create the `CapacityLimiter` lazily (module-level getter) or in the lifespan, not at import time. It needs a running event loop. Tests under `asyncio_mode=auto` need a fresh limiter per loop. The lazy getter must reset or key itself per loop (or tests must monkeypatch it).
- **Cancellation:** `run_sync` defaults to `abandon_on_cancel=False`. A disconnected client still lets the running hash finish. This is correct and safe. Do not set `abandon_on_cancel=True`, because it leaks threads that keep using a limiter slot.

### Basic-auth path in BaseHTTPMiddleware

`_handle_basic_auth` is already `async`, so `await verify_password_async(...)` drops in directly. This is the most important site, because it runs on every request that uses Basic credentials, and it would otherwise stall the whole loop for about 200 ms each time. Two things to preserve:

- The `secrets.compare_digest(username, ...) and verify_password(...)` short-circuit means a wrong username skips bcrypt (a possible username-timing signal). This is noted for the boundary review. It is not a stack concern.
- Basic-auth success sets the session cookie, so a client that keeps its cookie does not re-hash. Only cookie-less Basic clients pay the cost per request. The limiter plus the rate limiter bounds this.

## Boundary Review: libraries needed

**None.** The items under review are code-reading and test work:

| Review item | Tooling | Notes |
|-------------|---------|-------|
| Missing Origin/Referer on mutations | Existing pytest suite (`OriginCheckMiddleware` tests) | Behavior tests only; no CSRF library. The owner rejected cookie CSRF tokens. |
| `EXEMPT_PREFIXES` `startswith` matching | pytest parametrized path tests | Cover `/reset`-style prefix collisions, `//`, `/./`, and percent-encoded paths. Starlette routes on the decoded path, so compare against `scope["path"]`. |
| Trusted proxy and rate-limit key | Verified in uvicorn 0.54.0 source (below) | No library; the existing `forwarded_allow_ips` setting is enough. |
| Cookie and CSP | Existing tests, `httpx`/`TestClient` header assertions | The CSP nonce work shipped in v2.8. |

### uvicorn 0.54.0 proxy-header behavior (verified in the installed `ProxyHeadersMiddleware`)

- The app sets `proxy_headers=True` and `forwarded_allow_ips=TRUSTED_PROXY_IPS`, defaulting to `127.0.0.1` (`triggarr/__main__.py`).
- Headers are only honored when the **direct peer** is in the trusted set. `X-Forwarded-Proto` is accepted only if it is one of `http`, `https`, `ws`, `wss`.
- `X-Forwarded-For` is processed through `_TrustedHosts.get_trusted_client_address`, which resolves the right-most untrusted hop. A spoofed leftmost entry therefore does not become `request.client`.
- If `TRUSTED_PROXY_IPS` is set to `*`, every peer is trusted and rate-limit keys become spoofable. This is the main review item for the rate-limit key. `request.client.host` is already post-proxy, so no extra header parsing should be added.
- Behavior of the parsing helpers beyond this source read (IPv6, ports, CIDR) was not exhaustively tested. Add tests where the review depends on it.

## Alternatives Considered

| Category | Recommended | Alternative | Why Not |
|----------|-------------|-------------|---------|
| Offload mechanism | `anyio.to_thread.run_sync` with a limiter | `asyncio.to_thread` / `run_in_threadpool` | No cap control; shares or bypasses the pool |
| Hash library | Keep `bcrypt` 5.0.0 | `argon2-cffi`, `passlib` | A new dependency and a hash-format migration; out of scope, since the goal is responsiveness, not a new algorithm |
| Rate limiting | Keep the in-memory limiter | slowapi / Redis | Rejected by the owner; single process |
| CSRF | Keep Origin/Referer check | Cookie CSRF tokens | Rejected by the owner |
| Cost factor | Keep 12 rounds | Lower cost to speed up | Weakens security; the fix is offloading, not weaker hashing |

## Installation

```bash
# Nothing to install. anyio is already present transitively via starlette/httpx.
# Optional hygiene: declare anyio explicitly in pyproject.toml, since triggarr/auth.py would now import it directly.
uv add "anyio>=4.15"   # only if the project lists direct imports; it does not change the lockfile's resolved version
```

Note for the roadmap: importing `anyio` directly from `triggarr/auth.py` makes it a direct dependency. Declaring it in `pyproject.toml` is hygiene and adds no new package, but it would change `pyproject.toml`. The owner can decide whether to declare it or to rely on the transitive install.

## What NOT to add

- slowapi, Redis, cookie CSRF tokens (owner rejected).
- A process pool or a custom executor.
- A password-hashing library swap or a lower bcrypt cost.
- Any proxy-header library (uvicorn's middleware already covers this).
- Any security-scanning tool for the boundary review; reading code and parametrized tests are enough.

## Sources

- `uv.lock` (versions listed above): HIGH
- Installed `starlette.concurrency.run_in_threadpool` source (it wraps `anyio.to_thread.run_sync` with no limiter argument): HIGH
- Installed `uvicorn.middleware.proxy_headers` source: HIGH
- Local timing test of bcrypt 5.0.0, 4 serial vs 4 threaded checks, 2026-11-30: MEDIUM-HIGH (empirical, hardware dependent)
- anyio default limiter of 40 tokens and `CapacityLimiter` creation needing a running loop: MEDIUM (from anyio documentation knowledge; the 40 figure was not re-read from the installed source in this pass)
- `triggarr/auth.py`, `triggarr/web/middleware.py`, `triggarr/__main__.py` (existing integration points): HIGH
