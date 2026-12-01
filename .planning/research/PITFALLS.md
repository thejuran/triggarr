# Domain Pitfalls

**Domain:** Auth hardening and event-loop offloading on an existing single-process FastAPI + htmx app (Triggarr v2.15)
**Researched:** 2026-11-30
**Overall confidence:** MEDIUM-HIGH. Code-specific findings were read from the source and checked against the installed versions (Starlette 1.10.0, uvicorn 0.54.0, bcrypt 5.0.0). General asyncio and browser claims come from training knowledge and are marked where unverified.

## Codebase facts that drive the pitfalls

Read from the source (HIGH confidence):

- `verify_password` is called synchronously on the event loop in four places.
  - `routes.py` `login_post` (~L2103).
  - `routes.py` `change_password` (~L2186), **inside `search_lock`**.
  - `middleware.py` `_handle_basic_auth` (~L193). It runs on **every** request that sends Basic credentials without a valid cookie.
  - `hash_password` is called in setup (~L1928), change-password and reset-confirm (~L2597). The reset path holds `search_lock`.
- `login_post` does `_check_rate_limit` and then `verify_password`, then `_record_failure`. No `await` sits between these steps today, so the check-then-record sequence is atomic. **Offloading bcrypt adds an `await` in the middle.**
- The Basic-auth path has **no rate limit at all**. It shares neither `_login_failures` nor any other throttle.
- `_login_failures` is a module-level dict. Its comment says it is "safe under single-worker asyncio".
- `EXEMPT_PREFIXES = ("/health", "/static", "/login", "/setup")` is matched with `startswith` against `request.url.path`.
- uvicorn 0.54 sets `scope["path"] = root_path + path` (verified in `h11_impl.py`). Starlette 1.10 `request.url.path` returns `scope["path"]` as-is (verified).
- `OriginCheckMiddleware` compares `urlparse(origin).netloc` to the raw `Host` header. A request with neither Origin nor Referer is allowed.
- `uvicorn.Config(proxy_headers=True, forwarded_allow_ips=TRUSTED_PROXY_IPS)`. The default is 127.0.0.1. `*` is allowed.
- Middleware order is Auth (outermost), then Origin, then SecurityHeaders. The comment in `__main__.py` says Auth runs first. That is correct for Starlette, where the last `add_middleware` call is outermost.

---

## Critical Pitfalls

### Pitfall 1: Rate-limit bypass opened by the offload itself (check-then-await-then-record race)
**What goes wrong:** Once bcrypt moves to a thread, `login_post` awaits between `_check_rate_limit` and `_record_failure`. A flood of N parallel wrong-password requests from one IP all pass the check before any failure is recorded. The 10-attempts-per-5-minutes limit becomes N attempts per burst. Today the synchronous bcrypt call makes the sequence atomic, so this is a **new regression class that only appears with the fix**.
**Why it happens:** The limiter was written for cooperative single-threaded code with no yield points. Offloading adds one.
**Consequences:** Password guessing is faster than the documented limit, and no existing test catches it because tests send requests serially.
**Prevention:**
- Reserve before verifying. Call `_record_failure(ip)` (or a pending-attempt counter) **before** the awaited verify. On success, remove that entry.
- Alternatively, hold a per-IP in-flight counter that counts toward the limit.
- Do not add an `asyncio.Lock` around the whole verify. That serialises all logins and recreates the stall.
- Keep `_check_rate_limit` and the reservation in one synchronous block with no `await` between them.
- Add a regression test that fires 25 concurrent wrong-password logins via `asyncio.gather` and asserts at most 10 reach bcrypt and the rest get 429.
**Detection:** The concurrent-burst test above. If it passes only when requests are serial, the race is present.
**Phase:** Offload phase. It must ship in the same change as the offload.

### Pitfall 2: Thread-pool exhaustion and shared default executor
**What goes wrong:** `run_in_executor(None, ...)` and `asyncio.to_thread` use the loop's default executor, which has `min(32, cpu+4)` workers. A NAS with 2 to 4 cores gets about 6 to 8. The same executor already serves `_atomic_toml_write` (routes.py) and possibly DB or other `run_in_executor` calls. An unauthenticated flood of Basic or login requests, each taking about 250 ms of bcrypt at 12 rounds, fills the pool and queues config writes and other work behind it. Event-loop stalls are replaced by a different stall.
**Why it happens:** bcrypt at cost 12 is slow by design, and an attacker needs no valid credentials to trigger it.
**Prevention:**
- Use a **dedicated small `ThreadPoolExecutor`** for password hashing, sized 2 (or `min(2, cpu)`), so other work is never starved.
- Add an `asyncio.Semaphore` (or bounded queue) in front of it so excess requests fail fast. Return 429 or 503 rather than queueing unboundedly.
- Pending queued requests also hold open connections and memory.
- The rate limiter (Pitfall 1) is the first line of defence. The semaphore is the second.
- Keep one helper in `auth.py` (e.g. `async def verify_password_async`) so all four call sites share the pool. Do not sprinkle `to_thread` at call sites.
**Detection:** A test that saturates the hash pool while asserting an unrelated `GET /health` still answers within a bound. Warning sign in production: login latency growing linearly under bad-password load.
**Phase:** Offload phase.

### Pitfall 3: Basic auth is an unthrottled bcrypt oracle and will now burn threads
**What goes wrong:** `_handle_basic_auth` runs `verify_password` per request for any client sending an `Authorization: Basic` header without a session cookie. curl-style and script clients never keep cookies, so every request pays bcrypt. There is no rate limit. After the offload this saturates the hash pool, which also starves legitimate browser logins that use the same pool.
**Why it happens:** The Basic path was never wired to `_login_failures`. The exposure was bounded before only because the event loop was serial.
**Prevention:**
- Apply the same per-IP failure accounting to Basic failures. Use the same reservation pattern as Pitfall 1.
- Decide explicitly whether a successful Basic request should keep setting a session cookie. It does today, and cookie-keeping clients avoid repeated bcrypt.
- Do not change the response shape. Existing clients depend on `401` plus `WWW-Authenticate: Basic realm="Triggarr"`.
- This is an **evidence-backed finding to reproduce first**, not a speculative one: flood Basic with wrong creds and observe no 429.
**Detection:** Reproduction test of repeated wrong Basic credentials, expecting a limit that does not exist today.
**Phase:** Offload phase, or the boundary review phase if scoped separately. It must come before or with the offload.

### Pitfall 4: Offloading inside `search_lock` and holding the lock across a thread
**What goes wrong:** `change_password` and reset-confirm do bcrypt inside `async with search_lock`. `search_lock` is the global lock that scheduled search cycles also take. Moving bcrypt to a thread inside the lock still holds the lock for about 250 ms or more. If the pool is saturated by a login flood, the lock is held much longer, **blocking scheduled searches** and defeating the "scheduled searches do not stall" goal.
**Why it happens:** The lock scope was chosen for a TOCTOU guard (WR-01, D-08), not for performance.
**Prevention:**
- Hash the **new** password before taking the lock. It does not depend on locked state.
- Verify the **current** password inside the lock only if the hash it checks against could change. Alternative: snapshot the stored hash, verify outside the lock, then re-check inside the lock that the stored hash is unchanged (compare-and-swap style). This preserves the TOCTOU guard.
- Do not weaken the TOCTOU guard to get speed. Reset-confirm token validation (D-08) must remain inside the lock.
- Put the dedicated pool and semaphore (Pitfall 2) between attackers and this path.
**Detection:** A test that holds the hash pool busy and asserts a scheduler job still acquires `search_lock` promptly.
**Phase:** Offload phase. Needs a design note for the lock scope; the reset path is the riskiest.

### Pitfall 5: `ROOT_PATH` makes exempt-path matching fail (candidate real defect, needs reproduction)
**What goes wrong:** uvicorn sets `scope["path"] = root_path + path`, and `request.url.path` returns it unchanged. With `ROOT_PATH=/triggarr`, `AuthMiddleware` sees `/triggarr/login`, `/triggarr/static/...` and `/triggarr/health`. None match `EXEMPT_PREFIXES`, and none match the `/reset` exact test. The result could be a redirect loop on `/login`, unreachable static assets and failing health checks. The `next` value is also built from `request.url.path`, so it would contain the prefix.
**Why it happens:** Middleware compares against unprefixed literals. Starlette's router uses `get_route_path()` to strip `root_path`. The middleware does not.
**Consequences:** Subpath deployments (documented in README, with a compose example) would be broken for unauthenticated flows, or would work only if tests never exercised `root_path` with real uvicorn. `tests/test_root_path.py` only inspects source and config strings, not request behaviour.
**Prevention:**
- **Reproduce first** with a real uvicorn instance started with `root_path`. ASGITransport tests can set `root_path` in scope but will not mimic uvicorn's path prefixing unless the test sets `scope["path"]` the same way.
- If it reproduces, fix with `starlette._utils.get_route_path(scope)` (or strip `scope["root_path"]` manually). Use the same stripped path for exempt matching **and** for building `next`.
- Do not "fix" it by adding prefixed literals to `EXEMPT_PREFIXES`.
- Confidence MEDIUM: the uvicorn behaviour is verified in source, but the end-to-end failure has not been observed.
**Detection:** Real-server test with `ROOT_PATH` set: `GET /triggarr/login` must return 200 and `GET /triggarr/` unauthenticated must redirect to `/triggarr/login`, not loop.
**Phase:** Boundary review phase. If it reproduces it is a promptly fixable defect, per the milestone's own rule.

---

## Moderate Pitfalls

### Pitfall 6: Exempt-prefix over-matching and its naive fixes
**What goes wrong:** `startswith("/login")` also exempts `/loginfoo`, `/health` exempts `/healthz` and `/health/anything`, `/setup` exempts `/setup-anything`, and `/static` exempts `/staticfoo`. Today the router has no such routes, so this is latent. Actual exposure appears only when a route is added later.
**Fix traps:**
- Switching to exact-or-`prefix + "/"` matching can break `/static/...` (fine) and, with trailing-slash handling, `/login/` versus `/login`. Starlette redirects `/login/` to `/login` or vice versa depending on `redirect_slashes`. Verify both forms are still reachable and still exempt.
- Do not match on the raw, un-normalised path. Starlette routes on the decoded path, so `/%6Cogin` decodes to `/login` at the router but would not equal the literal in a naive comparison. That fails closed (gated), which is safe. The unsafe direction is the reverse: an exempt match on a path the router resolves to a protected route. Normalise `//` and `/./` cases through the same function the router uses.
- `/setup` is exempt even after setup completes. The handler must itself refuse once `needs_setup` is false. Check that, because the fix may tempt people to gate `/setup` in middleware and break first-run.
- `/health` exempt means the health response must not leak instance names, URLs or versions beyond what is intended. Verify its payload, which is out of scope to redesign.
**Prevention:** A parameterised test of probe paths (`/loginx`, `/login/`, `/login/../settings`, `//login`, `/%6Cogin`, `/static/../settings`, `/healthz`, `/reset`, `/resetx`, `/reset/`) against an app that has a protected route at each, asserting gated versus exempt. This is the focused regression test for "only fix what reproduces".
**Phase:** Boundary review phase.

### Pitfall 7: Tightening the Origin check breaks legitimate non-browser clients
**What goes wrong:** Requiring Origin or Referer on mutating requests makes curl, scripts, Home Assistant-style automations, and any `X-Api-Key` or Basic client get 403, because they send neither header. The current "allow when absent" rule is the compatibility contract for those clients.
**Why it happens:** The check can't distinguish a browser with a session cookie from a script with an API key.
**Prevention:**
- Make the check **conditional on credential type**, not global. Require Origin or Referer (or accept `Sec-Fetch-Site: same-origin`/`none`) only when the request is authenticated **solely by the session cookie** and carries no `X-Api-Key` or `Authorization` header. CSRF only matters for ambient credentials (cookies). Header-based credentials are not ambient.
- Be careful with ordering. Origin runs inside Auth, so by the time it executes the request is already authenticated, but the middleware does not know how. Pass the auth method via `request.state` from `AuthMiddleware`. Do not re-derive it.
- Basic auth is partly ambient: browsers cache Basic credentials and re-send them. A browser hitting Basic mode is a cross-site risk, so Basic-with-browser should count as ambient.
- The unauthenticated `/login` and `/setup` POSTs are exempt from auth but not from Origin. A login-CSRF fix would be conditional on a cookie-less request, which is undefined. Scope carefully.
- HX-Request alone is not evidence of CSRF protection. A cross-site form can forge that header with a plain `fetch` only under CORS preflight. Do not use it as a bypass or as the fix.
- Modern browsers send Origin on all cross-origin POSTs and on same-origin POSTs in Chrome and Firefox, but not always on same-origin requests in older browsers. SameSite=Lax already blocks cross-site cookie-bearing POSTs. So the real residual risk is narrow (same-site, subdomain, or Lax+POST 2-minute window). That argues for reproduce-then-decide, not a blanket tightening.
**Detection:** Existing `OriginCheckMiddleware` CSRF suite plus new cases: API-key POST without Origin (must pass), Basic POST without Origin (must pass), cookie POST without Origin (decision), cookie POST with a foreign Origin (403).
**Phase:** Boundary review phase. Compatibility phase verifies it against API/Basic clients.

### Pitfall 8: Host/Origin comparison fails behind proxies (ports, rewritten Host, X-Forwarded-Host)
**What goes wrong:** The comparison is `urlparse(origin).netloc != Host`.
- Many proxies (nginx default `proxy_pass`, some Traefik configs) rewrite `Host` to the upstream (`triggarr:8484`) while the browser sends `Origin: https://triggarr.example.com`. This produces 403 on every POST. It is the single most common reverse-proxy breakage, and it fails closed, so it looks like an app bug.
- Default ports: `Origin: https://host` versus `Host: host:443` can differ when a client or proxy includes the default port in one and not the other.
- IDN or mixed-case hosts: netloc comparison is case-sensitive. Hostnames are case-insensitive.
- IPv6 literals and userinfo in netloc (`urlparse(...).netloc` includes `user:pass@`). Compare `hostname` plus normalised port instead.
**Fix traps:**
- Do **not** start trusting `X-Forwarded-Host` unconditionally. It is client-controlled unless the proxy overwrites it. Honour it only from `forwarded_allow_ips` peers. Uvicorn's `ProxyHeadersMiddleware` handles `X-Forwarded-For` and `-Proto` only, **not** `-Host`, so there is no built-in trusted-host rewrite to lean on. (Training knowledge, MEDIUM.)
- Do not add a user setting for allowed origins. The milestone forbids speculative security settings.
- Any change that makes the check more lenient is also a security change. Compare against `request.url`'s host and the trusted forwarded values only.
**Prevention:** Test matrix: Host with and without port, default-port equality, uppercase host, Origin `null`, Referer with path and query, `Origin` with trailing slash, rewritten Host (documented as unsupported or fixed explicitly). Record the supported proxy recipes (nginx, Traefik, Caddy, NPM) in the compatibility phase, verified against the real configurations from the README.
**Phase:** Boundary review (decide) and compatibility verification (prove).

### Pitfall 9: Trusting X-Forwarded-For turns the rate limiter into a spoofing target
**What goes wrong:** `request.client.host` is the IP the limiter keys on. With `TRUSTED_PROXY_IPS=*`, any client can send `X-Forwarded-For: <random>` and get a fresh bucket every attempt, which defeats the limit completely. The code comment already acknowledges this. The default `127.0.0.1` is safe for direct exposure, but a Docker bridge network puts the proxy at e.g. `172.18.0.x`, not 127.0.0.1. So users either get all clients keyed as the proxy IP, meaning **one shared bucket and one attacker locks everyone out**, or they set `*`, which is spoofable.
**Why it happens:** Docker NAS deployments cannot easily name the proxy IP.
**Prevention:**
- Do not parse `X-Forwarded-For` in app code. Keep trusting uvicorn's result and make the failure modes visible instead.
- Evidence to gather first: with the default config behind a proxy on a different IP, does `client.host` equal the proxy for every user? If so, the lockout-everyone DoS is the demonstrable defect, and it is a **documentation and startup-warning** fix, not a code redesign.
- Bounded-memory check: `_MAX_TRACKED_IPS` eviction with spoofed IPs lets an attacker flush a victim's failure record, since `min(...)` evicts the oldest. Test it.
- Per-IP limits are bypassed anyway with a botnet. Consider a global failure ceiling only if reproduction shows a need. Do not add one speculatively.
- Reset-confirm uses a different, simpler limiter (`last_reset_time` keyed by IP). Make any change consistent across both.
**Phase:** Boundary review (evidence) and compatibility (proxy matrix).

### Pitfall 10: Cookie `Secure` flag depends on the proxy sending the right headers
**What goes wrong:** `Secure` comes from `request.url.scheme`. Behind a TLS-terminating proxy, the scheme is `https` only if the proxy sends `X-Forwarded-Proto: https` **and** its IP is in `forwarded_allow_ips`. Otherwise the cookie is set without `Secure` while the user is on HTTPS. Over plain HTTP LAN access (common on NAS), setting `Secure` would make the browser drop the cookie and login silently fails.
**Fix traps:**
- Do not hard-set `secure=True`. That breaks LAN HTTP deployments, which are the primary use case.
- Do not read `X-Forwarded-Proto` in app code. The module docstring in `security.py` forbids it for good reason: it is spoofable.
- Mixed access (LAN HTTP and proxied HTTPS to the same instance) means the cookie flag differs per request. That is correct behaviour. Do not "unify" it.
- Cookie `Path` and root_path: cookies set without `path` default to `/`, which is fine, and under a subpath still works.
- `SameSite=Lax` with a proxied different-site setup (embedding in a dashboard iframe) fails anyway because `X-Frame-Options: DENY` and `frame-ancestors 'none'`. Treat that as unsupported, not as a bug.
**Prevention:** Test `Secure` on and off against simulated trusted-proxy `X-Forwarded-Proto` (run uvicorn with `forwarded_allow_ips` and send real headers), plus an untrusted-peer case where the header must be ignored.
**Phase:** Compatibility verification.

### Pitfall 11: CSP changes break htmx (and the nonce is per-request)
**What goes wrong:** The current policy is `script-src 'self' 'nonce-...'`, `style-src 'self' 'unsafe-inline'`, `connect-src 'self'`. Typical regressions when tightening:
- **htmx injects styles** (`htmx-indicator` styles) and, in some versions, evaluates inline `hx-on` attributes and `hx-vals` with `js:` via `eval`/`new Function`. Neither is permitted without `'unsafe-eval'`. htmx 2 config `allowEval`/`inlineScriptNonce` and `includeIndicatorStyles` matter. If htmx is not already configured with the nonce via `htmx-config` meta (`inlineScriptNonce`), swapped-in partials that contain `<script>` will be blocked.
- Removing `style-src 'unsafe-inline'` breaks Tailwind-generated inline styles, htmx indicator styles and any `style=` attributes.
- Swapped partials do not receive a new nonce because the nonce is fixed to the original page response. Partial responses carry their own CSP header, so a stale nonce in the header and the page differ. Check that partials do not rely on inline scripts.
- `form-action` is **not** covered by `default-src`. Adding `form-action 'self'` would block login redirects through some proxies that rewrite the host. Test before adding.
- `frame-ancestors 'none'` plus `X-Frame-Options: DENY` is already strict. Changing either breaks nothing now, but loosening it for a reverse-proxy "embed" request is unsupported.
**Prevention:** Do not change the CSP unless reproduction shows a defect. If changed, run the existing browser regression suite (the v2.13 Playwright login/setup and connection-pill suite) and check the browser console for CSP violation reports. Unit tests on header strings are not sufficient.
**Phase:** Boundary review (decide) and compatibility (browser suite).

### Pitfall 12: Cancellation leaves bcrypt running, and the result is silently dropped
**What goes wrong:** If the client disconnects, the awaiting task is cancelled, but a thread already running bcrypt cannot be interrupted and runs to completion. Queued but unstarted work is cancelled only if the future cancels in time. The work wasted per disconnect is up to a full bcrypt, so a client that sends and disconnects repeatedly keeps threads busy. Also a failure that was **reserved** (Pitfall 1) before the await must still count if the task is cancelled. Otherwise cancel-after-send gives free guesses.
**Prevention:**
- Record the reservation before the await, so cancellation cannot erase it.
- Wrap the awaited call in `asyncio.shield` only if the post-await work must complete. For login it need not, because the reservation already counted.
- Bound concurrency with the semaphore (Pitfall 2), acquired before submitting so queued-but-cancelled work does not pile up.
**Phase:** Offload phase.

---

## Minor Pitfalls

### Pitfall 13: Timing-attack regressions from short-circuiting
**What goes wrong:** Both the login route and Basic auth do `compare_digest(username, ...) and verify_password(...)`. A wrong username skips bcrypt, so the response time reveals whether the username is valid (about 250 ms vs about 1 ms). This exists today, and the offload will not worsen it. But a refactor that "only offload when username matches" would make it more visible, and a semaphore rejection or 429 path leaks different timing again.
**Prevention:** Decide explicitly whether to fix it. For a single-user app with a known-by-owner username, the exposure is small. If fixing, always verify against a dummy hash when the username is wrong, and do it in the same helper. Do not make an unrequested change that affects response timing without a test.
**Phase:** Offload phase (note and decide).

### Pitfall 14: Loguru context and `contextvars` in threads
**What goes wrong:** `asyncio.to_thread` copies the current context into the worker. `run_in_executor` does **not**. Any `logger.contextualize` values or contextvars-based redaction state would be missing in a plain `run_in_executor` call. bcrypt code itself does not log, so this matters only if the helper logs. The project's redacting sink is installed globally, so it is thread-safe, but the **log sink refresh** after secret rotation (D-11) runs on the loop. Keep logging in the async wrapper, not in the thread function.
**Prevention:** Pure function in the thread (bytes in, bool out), with no logging or `app.state` access inside it. Never pass `SecretStr` objects into the thread. Pass the raw string extracted at the call boundary, consistent with the project's "call `get_secret_value()` only at init" rule. Some exceptions to that rule already exist at the verify call sites, so keep the exposure there and add no new ones.
**Phase:** Offload phase.

### Pitfall 15: Exceptions and `ValueError` handling lost across the thread boundary
**What goes wrong:** `hash_password` raises `ValueError` for passwords over 72 bytes. Callers catch it. `to_thread` propagates exceptions, so behaviour is the same, but a helper that wraps and re-raises as a different type breaks the three `except ValueError` handlers. bcrypt 5.0 also **raises** `ValueError` for inputs over 72 bytes in `hashpw`, so the pre-check in `auth.py` must remain. Do not rely on library behaviour here. Verify against bcrypt 5.0.
**Prevention:** Keep the length check on the loop before submitting to the pool (cheap, avoids a thread hop), and keep the exception types identical. Existing auth helper tests should pass untouched.
**Phase:** Offload phase.

### Pitfall 16: GIL release is assumed, not verified
**What goes wrong:** If bcrypt did not release the GIL, a thread would still stall the loop and the whole fix would be cosmetic. pyca/bcrypt's Rust implementation is documented to release the GIL during `hashpw` and `checkpw` (training knowledge, MEDIUM). I did not confirm it against 5.0.0 docs.
**Prevention:** Measure it, don't assume. Run a loop-lag probe (a coroutine sleeping 10 ms and recording the max drift) while bcrypt runs in a thread, and assert drift stays well below one bcrypt duration. This test doubles as the milestone's proof of non-blocking (see testing section).
**Phase:** Offload phase, first task.

---

## Testing Pitfalls

### Pitfall 17: httpx `ASGITransport` does not prove non-blocking, and can hide the stall
**What goes wrong:** `ASGITransport` calls the app in the **same event loop** as the test. Without offloading, concurrent requests are serialised by the blocking call, but the test's own timing code is also blocked, so it is easy to write a test that "passes" by measuring the wrong thing. With offloading, the threadpool does run, since `to_thread` works under pytest-asyncio, but `ASGITransport` buffers whole request and response bodies, and does not reproduce uvicorn's connection handling, `root_path` prefixing, proxy headers or client IP (`request.client` is `("127.0.0.1", 123)` by default, which matters for the rate limit tests).
**Prevention:**
- To prove non-blocking, use a **loop-lag probe** (Pitfall 16): a background task `await asyncio.sleep(0.01)` in a loop recording the worst gap while N concurrent bcrypt logins run. Assert max gap is far below one bcrypt duration (for example under 50 ms against about 250 ms).
- Alternatively assert that a cheap request (`GET /health`) **completes before** the slow login finishes, using `asyncio.gather` and completion ordering. This is ordering-based, not wall-clock.
- Better again, make the proof deterministic. Patch the password helper with a function that blocks on a `threading.Event`. Start a login, then show a second request completes while the event is unset. That shows the loop is free with no timing at all.
- For anything involving `root_path`, proxy headers, or client IP, run a **real uvicorn server on an ephemeral port** in a fixture. The repo has e2e and CI harness stacks, so reuse that approach for a small number of tests.
**Phase:** All phases that add tests. Establish the pattern in the offload phase.

### Pitfall 18: Flaky wall-clock timing assertions
**What goes wrong:** Assertions like "login takes under 300 ms" or "stall under 50 ms" fail on loaded CI runners and a busy NAS-class machine. bcrypt cost 12 itself varies 2 to 4 times across hosts.
**Prevention:**
- Prefer ordering and event-based assertions (Pitfall 17).
- Where a duration is unavoidable, compare **relative** to a measured baseline on the same machine (bcrypt time measured in the test), with a wide margin, and never assert absolute milliseconds.
- Lower bcrypt rounds in tests only via a fixture that does not change production code paths. Do not add a production setting for it. The helper tests already use real hashes, so keep at least one test at real cost 12.
- Reset module-level state between tests. `_reset_rate_limiter()` exists. Add a fixture that also resets any new in-flight counters or pool state so tests do not leak into each other.
- Run the new timing tests repeatedly (e.g. `pytest --count` or a loop locally) before merging, since 4087 tests exist and a flaky addition is expensive.
**Phase:** All.

### Pitfall 19: Testing the middleware ordering and `BaseHTTPMiddleware` quirks
**What goes wrong:** `BaseHTTPMiddleware` runs `call_next` in a separate task. The Basic path calls `call_next` **then** sets the cookie on the returned response. If the helper is awaited around it, task-cancellation semantics on client disconnect differ from a plain ASGI middleware. A fix that restructures the Basic flow (for example verify first, then call `call_next`) is fine, but converting the middleware to pure ASGI is a large, unrequested change. Do not do it.
Another trap: streaming and background tasks. `BaseHTTPMiddleware` has known issues with background tasks and contextvars propagation. The offload helper must not depend on contextvars set in a route and read in the middleware.
**Prevention:** Keep the middleware class. Change only the single `verify_password` call to the awaited helper, and keep response construction identical.
**Phase:** Offload phase.

---

## Phase-Specific Warnings

| Phase topic | Likely pitfall | Mitigation |
|-------------|----------------|------------|
| Offload bcrypt (all 4 verify and 3 hash sites) | Rate-limit race (1), pool exhaustion (2), lock held across thread (4), cancellation (12) | One shared async helper with dedicated pool and semaphore. Reserve the failure before the await. Hash outside `search_lock`. Concurrent-burst test. |
| Offload bcrypt, Basic path | Unthrottled oracle (3), `BaseHTTPMiddleware` quirks (19) | Add per-IP failure accounting to Basic. Keep the class. Preserve 401 and `WWW-Authenticate`. |
| Offload tests | ASGITransport illusion (17), flaky timing (18), GIL assumption (16) | Loop-lag probe plus event-based ordering test. Verify GIL release first. |
| Auth boundary review: Origin/Referer | Breaking API-key and Basic clients (7), proxy Host rewriting (8) | Condition on credential type. Normalise host and port. Reproduce before changing. Prefer documenting over loosening. |
| Auth boundary review: exempt paths | Prefix over-matching (6), `ROOT_PATH` path mismatch (5) | Parameterised probe-path test. Use the router-stripped path. Reproduce with real uvicorn. |
| Auth boundary review: proxy and rate limit | XFF spoofing, shared-bucket lockout (9) | Do not parse XFF. Document and warn. Test eviction behaviour. |
| Cookie and CSP | `Secure` on LAN HTTP (10), htmx CSP breakage (11) | Never hard-set `Secure`. Run the browser suite for any CSP change. |
| Compatibility verification | Proxy matrix gaps, browser versus API clients | Real-server tests for nginx-style Host rewriting, subpath, trusted and untrusted `X-Forwarded-Proto`. Check each against README recipes. |

## Research flags for phases

- **Offload phase:** Needs a short design note on lock scope and reservation semantics before coding. Pitfalls 1, 3 and 4 are the likeliest to produce a subtly wrong first implementation.
- **Boundary review phase:** Each suspected defect (missing Origin, exempt prefixes, `ROOT_PATH`, XFF/shared bucket, Secure, CSP) should start with a failing reproduction. The `ROOT_PATH` candidate (5) is the most likely to turn out real and should be tried first.
- **Compatibility phase:** Needs real-server and browser tests. Standard patterns exist in the repo's e2e harness, so deeper research is unlikely, but the proxy configuration matrix needs hands-on verification.

## Sources

- Repository source read directly: `triggarr/web/middleware.py`, `triggarr/web/security.py`, `triggarr/auth.py`, `triggarr/web/routes.py` (login, setup, change-password, reset-confirm, rate limiter), `triggarr/__main__.py`, `tests/test_root_path.py`, `.planning/PROJECT.md` (HIGH).
- Installed package behaviour checked in the project venv: uvicorn 0.54.0 `h11_impl.py` prepends `root_path` to `scope["path"]`. Starlette 1.10.0 `Request.url.path` returns `scope["path"]` unchanged (HIGH, verified by running code).
- General asyncio, bcrypt GIL release, htmx CSP and proxy header behaviour come from training knowledge and were not re-verified against current docs (LOW to MEDIUM, flagged inline).
