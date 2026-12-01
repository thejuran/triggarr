# Phase 94: Auth-Boundary Review, Reproduce Then Fix - Research

**Researched:** 2026-12-01
**Domain:** FastAPI/Starlette auth middleware boundaries, uvicorn proxy/root_path behavior, in-memory attempt limiting, Fetch Metadata CSRF defence
**Confidence:** HIGH for code facts and the probe results below (run against the installed uvicorn 0.54.0 / Starlette 1.10.0 on this branch); MEDIUM for cross-browser behavior (not yet run in Firefox/WebKit; only Chromium is installed locally)

Provenance tags: `[VERIFIED: probe]` = observed by running code in this session (scripts were throwaway, kept in the session scratchpad, not in the repo); `[VERIFIED: code]` = read directly from the repo or installed packages; `[CITED: url]` = official docs; `[ASSUMED]` = training knowledge, needs confirmation.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Carried forward (already decided, not re-discussed)**
- **D-01 (milestone):** Basic auth gets its own limit: 10 failures per 5 minutes per client address, separate from the login form's counter. A limited client gets 429 with `Retry-After`; an ordinary wrong credential still gets 401 with `WWW-Authenticate: Basic realm="Triggarr"`. Requests refused while limited run no password check and do not extend the lockout (RLIM-02).
- **D-02 (milestone):** The response-time difference between a wrong username and a wrong password is accepted and documented, not equalized. Wrong usernames still use up the allowance exactly like wrong passwords on both paths (RLIM-03; equal timing is FUT-15).
- **D-03 (milestone):** Mutating requests with `Sec-Fetch-Site: cross-site` are rejected with 403 now, in Forms, Basic, External and Disabled modes, including when Origin and Referer are absent. Header-less clients keep working, User-Agent is never used to identify browsers, and the docs state that a header-less request is a known limitation (BNDRY-02).
- **SA-01 (owner, 2026-12-01):** a login whose client has disconnected while it waits for a hash slot is aborted before its password check and still counts as a failed attempt (the reservation is kept). Planned together with the Basic-auth limiter, which reuses the same reservation helper (`.planning/backlog/MAINTENANCE.md`, "Phase 93 review follow-up for Phase 94").
- **Plan shape (roadmap):** a reproduce plan comes first: characterization tests and the verdict table, with no production edits. A fix plan follows. The three protections above are built whatever the verdicts say. If an active credential exposure or exploitable bypass is found, its fix is pulled forward into its own early plan.

**Size of fixes for reproduced defects**
- **D-04:** A reproduced defect is fixed in Phase 94 even when the fix is large. The likeliest case is sign-in under a sub-path (`ROOT_PATH`), which may need exempt-path matching and the post-login return address made sub-path aware. It is not split into a decimal phase. The owner accepts that this can lengthen the merge hold.

**Severity triage for reproduced items**
- **D-05:** A reproduced item that is minor and not exploitable (for example, a CSP header missing on a 500 page) is fixed in this phase when the fix is small and contained, with a regression test. If a minor item needs a larger change, stop and bring it to the owner to choose between fixing it now and sending it to the backlog. Anything exploitable is always fixed, and D-04 still applies to the sub-path defect. Write down which items were fixed and which went to the owner.

**Evidence for "ruled out" browser items**
- **D-06:** An item that depends on browser behavior can be marked ruled out only after automated Playwright tests against a real server pass in **Chromium, Firefox and WebKit**. These items are: Origin/Referer always sent on cross-origin POST, `Sec-Fetch-Site` values, cookie flags and `SameSite=Lax`, and CSP. The tests must be repeatable. If an engine cannot give evidence in CI, the row stays "needs deployment evidence" and names the Phase 95 check, and is not marked ruled out. No manual spot-check by the owner is required.

**Visibility of lockouts and cross-site blocks**
- **D-07:** A Basic-auth lockout and a cross-site block each log one **rate-limited warning**. It names the client address and the protection that fired, follows the existing failed-login log style, and is limited so a flood cannot fill the log. It never includes credentials, cookies, or header values other than the peer address. There is no dashboard or UI change and no new setting. It is separate from the BNDRY-05 untrusted-proxy warning, which is still added only if the shared-bucket problem reproduces.

### Claude's Discretion
- Wording and body of the 403/429 responses, as long as Basic clients still get correct status codes and headers.
- Where the new documentation goes (README security/proxy sections or a docs page), the Docker-network trusted-proxy instructions and the username-timing note.
- How the real-uvicorn test fixture and the verdict-table file are structured.
- Whether the reset-confirm limiter (`last_reset_time`) is aligned with the new limiter or its difference is documented (research gap). Either is fine; record which.
- How the warnings are rate-limited (interval or one per address per window).

### Deferred Ideas (OUT OF SCOPE)
- Equal response time for wrong usernames (FUT-15). Revisit if multi-user support is added.
- Showing lockouts and blocks in the dashboard activity feed. Not chosen (D-07); would be a UI change for the UI Redesign milestone if ever wanted.
- Phase 93 Info leftovers IN-01/IN-02 (`disconnect.py` `aclose()`). Stay in the backlog unless the SA-01 work changes that code.

Standing milestone rules (REQUIREMENTS.md): no new runtime package, auth mode or setting; keep `BaseHTTPMiddleware`; evidence first.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| BNDRY-01 | Verdict (reproduced / ruled out / needs deployment evidence) per review item, backed by tests; real-server items on real uvicorn | Real-uvicorn fixture design; preview verdicts table; xfail-strict reproduce pattern |
| BNDRY-02 | `Sec-Fetch-Site: cross-site` + mutating method -> 403 in all four modes, even with no Origin/Referer | Rule belongs in `OriginCheckMiddleware`; semantics from MDN/OWASP; "header only sent to trustworthy URLs" limitation |
| BNDRY-03 | Legit proxied browser access not falsely 403; Origin compare normalized | False-403 cases reproduced; normalization recipe; conflict with pinned D-10 scheme test (Open Question 1) |
| BNDRY-04 | Exact-or-`prefix/` exempt matching; pinned public-route list; sub-path fix if reproduced | Sub-path REPRODUCED on a real server; `get_route_path`; probe matrix results; hardcoded template paths |
| BNDRY-05 | Docs for Docker-network trusted proxy + `*` warning; conditional untrusted-proxy warning | README/SECURITY.md locations and doc-pinning tests; detection heuristic for the warning |
| RLIM-02 | Separate Basic limiter, 10/5 min per address, 401 vs 429, reserve/release rules | `AttemptLimiter` API; Basic handler shape; no-header challenge must not count |
| RLIM-03 | Wrong username counts like wrong password on both paths; timing documented | Login already reserves before username check; non-ASCII username 500 defect found on both paths |
</phase_requirements>

## Summary

The Phase 93 building blocks are all present on this branch (it descends from `phase-93-password-hashing-off-event-loop`): `AttemptLimiter` with atomic `reserve()` and own-entry `release()` (`triggarr/web/rate_limit.py`), `verify_password_async` over `_HashSlots` (`triggarr/auth.py`), and `watch_client_disconnect` (`triggarr/web/disconnect.py`). The login handler already reserves a unit on arrival before the username check, so "wrong username counts like wrong password" is already true on the login form; the Basic path (`_handle_basic_auth` in `triggarr/web/middleware.py`) has no limiter at all and must get a second `AttemptLimiter` instance.

Probes run in this session against a real uvicorn 0.54.0 server settled several items. **Reproduced:** (a) under `ROOT_PATH=/triggarr` every path, including `/health`, `/login` and `/static/*`, fails the exempt check and redirects to `/login?next=/triggarr/...`, a redirect loop, and the redirect `Location` itself carries no prefix; hardcoded paths in `reset.html` and `settings.html` are also not prefix-aware; (b) a non-ASCII username returns HTTP 500 on both `/login` and Basic auth because `secrets.compare_digest(str, str)` raises `TypeError` on non-ASCII; (c) CSP/X-Frame-Options/nosniff are absent on every response generated by `AuthMiddleware` or `OriginCheckMiddleware` (302, 401, 403, 429-to-be) and on 500s, because `SecurityHeadersMiddleware` is the innermost of the three; (d) the Origin check false-rejects `Origin: https://example.com` with `Host: example.com:443` (and the reverse), and mixed-case hosts. **Ruled out as a bypass:** dot-segment, encoded-slash and double-slash probes under exempt prefixes never reach a protected handler (they 404, or redirect to login); exempt-prefix over-matching is a latent hardening item only.

**Primary recommendation:** Plan 1 = real-uvicorn fixture + characterization tests (reproduced defects as `xfail(strict=True)`) + `94-VERDICTS.md`, no production edits. Plan 2 = Basic limiter (+ non-ASCII fix), Sec-Fetch-Site rule, Origin normalization, sub-path-aware exempt matching/redirects/templates, security-headers ordering, exact exempt matching + pinned public-route test, docs. Put the three-engine Playwright evidence in its own CI job (do not touch the existing `browser-e2e` job's pinned shape).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Client address derivation (X-Forwarded-For) | uvicorn `ProxyHeadersMiddleware` (server layer) | Reverse proxy (sets header) | App code must never read `X-Forwarded-*` itself (REQUIREMENTS BNDRY-03); `request.client.host` is already post-proxy |
| Exempt-path matching, auth dispatch, Basic limiter | API / Backend (`AuthMiddleware`) | rate_limit.py | Deny-by-default gate; Basic is the only path with no route handler of its own |
| Login-form limiter, SA-01 abort | API / Backend (`login_post`) | auth.py `_HashSlots` | Reservation helper lives in `rate_limit.py`; disconnect watch needs a read body |
| Sec-Fetch-Site / Origin CSRF | API / Backend (`OriginCheckMiddleware`) | Browser (sets headers, forbidden to script) | Single middleware covers all four auth modes |
| Security headers (CSP, XFO) | API / Backend (`SecurityHeadersMiddleware`) | — | Must wrap the other two layers to cover their responses |
| Sub-path (`ROOT_PATH`) prefix handling | uvicorn (prepends `root_path` to `scope["path"]`) | Middleware, templates | App must strip for matching (`get_route_path`) and re-add for emitted URLs |
| Trusted-proxy docs, timing note, header-less limitation | Documentation (README.md, SECURITY.md) | — | Doc-only requirements; doc-pinning tests exist |

## Standard Stack

### Core (all already installed; no new runtime package, per milestone rule)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| starlette | 1.10.0 `[VERIFIED: probe]` | `BaseHTTPMiddleware`, `starlette.routing.get_route_path` | Existing stack; `get_route_path(scope)` strips `root_path` correctly |
| uvicorn[standard] | 0.54.0 `[VERIFIED: probe]` | Real server for fixtures; `ProxyHeadersMiddleware` | Existing stack; `Server.serve(sockets=[...])` accepts a pre-bound socket |
| fastapi | 0.162.5 `[VERIFIED: probe]` | App | Existing |
| httpx | 0.28.1 `[VERIFIED: probe]` | Real-server HTTP client in tests | Existing; **client-side normalizes `..` segments** (see Pitfall 3) |
| anyio | >=4.15 (declared) | Already a direct dependency | Phase 93 |
| pytest 9.2.0 + pytest-asyncio 1.5.0 (`asyncio_mode=auto`) | `[VERIFIED: probe]` | Tests | Existing |
| playwright 1.65.1 + pytest-playwright 0.10.0 | `[VERIFIED: probe]` (dev extras) | Three-engine evidence (D-06) | Already dev deps; only Chromium installed locally, Firefox/WebKit are browser downloads, not packages |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Thread-hosted `uvicorn.Server` fixture | Run server as asyncio task in test loop | Thread is required for Playwright sync API (its own loop); also gives the server its own loop so `_hash_limiters` is per-loop-clean |
| In-process uvicorn for D-06 browser tests | Existing container harness (`tests/e2e`, shipped image) | Container proves the shipped image but cannot vary ROOT_PATH/auth mode cheaply, and its CI job's shape is pinned by tests; Phase 95 covers the image |
| `get_route_path(scope)` | Add prefixed literals to `EXEMPT_PREFIXES` | Rejected by prior research: ROOT_PATH is a runtime value |

**Installation:** no package changes. For local three-engine runs: `uv run playwright install firefox webkit` (browser binaries; not a Python package). CI: `playwright install --with-deps chromium firefox webkit`.

## Package Legitimacy Audit

No external packages are added or changed in this phase (standing rule: no new runtime package). Playwright is already a locked dev dependency; Firefox and WebKit are Playwright-managed browser downloads. slopcheck not run; nothing to audit.

**Packages removed due to slopcheck [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

## Architecture Patterns

### Current request path (production order, `triggarr/__main__.py`)

`add_middleware` inserts at index 0, so the **last added is outermost**. `[VERIFIED: probe]`

```
client
  -> uvicorn ProxyHeadersMiddleware (trusted peer only: rewrites scope["client"], scope["scheme"])
  -> uvicorn prepends root_path to scope["path"]; unquotes %XX in the path (h11 and httptools)
  -> Starlette ServerErrorMiddleware (outermost; owns 500s, no app headers)
  -> AuthMiddleware      (exempt match -> needs_setup -> Disabled -> External -> cookie -> X-Api-Key -> Basic -> redirect/401)
  -> OriginCheckMiddleware (POST/PUT/PATCH/DELETE: Origin, else Referer vs raw Host; none -> allow)
  -> SecurityHeadersMiddleware (nonce + CSP/XFO/nosniff/Referrer-Policy)   <- innermost
  -> router / StaticFiles mount
```

Consequence: anything `AuthMiddleware` or `OriginCheckMiddleware` returns itself (302 to login, 401 JSON, Basic 401, 403 "Forbidden", the new 429) bypasses `SecurityHeadersMiddleware`. `[VERIFIED: probe]` (302/401/403/Basic-401 and the 500 all showed no CSP and no X-Frame-Options).

### Recommended structure for new/changed code

```
triggarr/web/rate_limit.py     # + RateLimitedWarning helper (bounded, per-key interval); Basic limiter instance lives here or in middleware.py
triggarr/web/middleware.py     # Basic limiter in _handle_basic_auth; Sec-Fetch-Site + origin normalization; get_route_path matching
triggarr/web/routes.py         # non-ASCII username fix; sub-path-aware next/redirects; SA-01 call-site change
triggarr/auth.py               # SA-01 abort-before-hash hook (optional, see Pattern 5)
triggarr/__main__.py           # add SecurityHeadersMiddleware LAST (outermost)
triggarr/templates/            # reset.html, settings.html: url_for / root_path-aware paths
tests/realserver.py            # thread-hosted uvicorn fixture helper (new)
tests/test_boundary_*.py       # characterization + regression tests (new)
.planning/phases/94-.../94-VERDICTS.md   # verdict table (discretion on name)
```

### Pattern 1: Real-uvicorn fixture (thread-hosted, pre-bound socket)

**What:** Build the *production* middleware stack (same order as `__main__`), bind `127.0.0.1:0` yourself, run `uvicorn.Server.run` in a thread, wait for `server.started`, stop with `should_exit`. Existing `_production_stack_app()` in `tests/test_auth_hashing_async.py` already builds the production order and can be lifted into the shared helper. `[VERIFIED: code]`

```python
# Source: probes in this session; uvicorn 0.54 Server API
import socket, threading, time, uvicorn

class RealServer:
    def __init__(self, app, *, root_path="", trusted="127.0.0.1", http="auto"):
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.sock.listen()
        self.port = self.sock.getsockname()[1]
        cfg = uvicorn.Config(app, log_level="warning", root_path=root_path, proxy_headers=True,
                             forwarded_allow_ips=trusted, lifespan="off", http=http)
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=lambda: self.server.run(sockets=[self.sock]), daemon=True)
    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.02)
        return self
    def __exit__(self, *exc):
        self.server.should_exit = True; self.thread.join(timeout=10); self.sock.close()
```

Notes: `lifespan="off"` because the test app has no scheduler lifespan; `_make_route_app` sets `app.state.settings` directly. Use `uvicorn.Config(..., http="h11")` and `"httptools"` parametrization once (both gave identical results in the probe, and the Docker image installs `uvicorn[standard]`). Existing tests never run a real uvicorn (grep: only string checks in `test_root_path.py`/`test_startup.py`), so this fixture is new. Raw-socket helper for dot-segment paths (Pitfall 3):

```python
async def raw_get(port, target, extra=""):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAccept: text/html\r\nConnection: close\r\n{extra}\r\n".encode())
    ...
```

### Pattern 2: Characterize first with `xfail(strict=True)`

Plan 1 must add no production edits, yet "every reproduced defect has a regression test that fails on the unfixed code". Write the regression test asserting the **correct** behavior and mark it `@pytest.mark.xfail(strict=True, reason="REPRODUCED: <row>")`. CI stays green in Plan 1, and Plan 2 removes the marker in the same commit that fixes it (the strict xfail proves the test fails before and passes after). Ruled-out rows get plain passing tests. `[ASSUMED]` project preference; the roadmap only requires fail-before/pass-after.

### Pattern 3: Basic-auth limiter (RLIM-02)

Reuse `AttemptLimiter` as a second module-level instance (own `failures` dict, so the two counters can never mix). Proposed order inside `_handle_basic_auth` (all synchronous until the hash):

1. No `Authorization: Basic ` header -> plain 401 challenge, **no reservation, no 429** (a browser's first request has no header; counting it would lock out ordinary browsers; nothing to guess either). Recommended; see Open Question 3.
2. `reservation, retry_after = basic_limiter.reserve(client_ip)`; `None` -> `Response(status_code=429, headers={"Retry-After": str(retry_after)})`, no password check, nothing appended (the limiter already guarantees refused attempts add nothing, which is what makes "unlocked when the window passes even if it kept retrying" true).
3. Decode (`b64decode(validate=True)`), control-char check: both 401 paths **keep** the unit (a malformed attempt is a failed attempt).
4. Compare username as bytes: `secrets.compare_digest(username.encode(), auth.username.encode())` (fixes the non-ASCII `TypeError` 500). Wrong username short-circuits before bcrypt, unit kept (RLIM-03, timing accepted per D-02).
5. `await verify_password_async(...)`; on success `basic_limiter.release(reservation)` **before** `call_next`; on failure or cancellation the unit stays. Never release from `finally`/exception paths (limiter docstring contract).

The same fix applies to `login_post` (`secrets.compare_digest(username, auth.username)` there raises on non-ASCII after the unit was reserved; the 500 leaves the unit counted, which is harmless but the response is wrong). `[VERIFIED: probe]` for both 500s.

### Pattern 4: Sec-Fetch-Site + Origin check in `OriginCheckMiddleware`

Put the rule in the existing middleware so one place covers Forms, Basic, External and Disabled (External and Disabled return from `AuthMiddleware` into `OriginCheckMiddleware` unchanged). Ordering within the method check:

```python
# Source: MDN Sec-Fetch-Site; OWASP CSRF cheat sheet (Fetch Metadata section)
if request.method in ("POST", "PUT", "PATCH", "DELETE"):
    site = request.headers.get("sec-fetch-site", "").strip().lower()
    if site == "cross-site":            # ignore unknown values (forward compatible); same-origin/same-site/none pass on to Origin check
        _warn_cross_site(client_ip)     # D-07, rate-limited
        return Response("Forbidden", status_code=403)
    ... existing Origin/Referer check, now with normalized comparison ...
```

Semantics `[CITED: developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Sec-Fetch-Site]`: `cross-site`, `same-origin`, `same-site`, `none` (user-initiated). The browser sets it; page script cannot (forbidden header). **Important limitation:** it is only sent to "potentially trustworthy" URLs (https, localhost/loopback), so a plain-HTTP LAN deployment (e.g. `http://192.168.x.x:8484`) never receives it; the Origin check is then the only browser defence, and header-less requests stay allowed. The docs must say this. `[CITED: same MDN page]`. OWASP says: reject unsafe methods on `cross-site`, allow `same-origin`, `same-site` only if sibling subdomains are trusted, allow `none`; header-less requests need a fallback (here: the existing Origin check) `[CITED: cheatsheetseries.owasp.org CSRF Prevention]`. Existing Origin check still runs on `same-site`, so a sibling-subdomain request is rejected by Origin mismatch when Origin is present.

Current behavior pinned for characterization `[VERIFIED: probe]`: POST with `Sec-Fetch-Site: cross-site` and no Origin/Referer currently returns 200; `Origin: null` already returns 403 (netloc `""` != host).

### Pattern 5: Origin normalization (BNDRY-03) and SA-01

**Normalization** (replace raw `urlparse(...).netloc != host`): parse Origin/Referer with `urlsplit`; require scheme in {http, https}, a hostname, no userinfo (Origin never has it); `hostname` is lowercased by `urlsplit`; parse the Host header with `urlsplit("//" + host)` (handles `[::1]:8484`); effective port = explicit port else default for the **Origin's** scheme (80/443) on both sides. Do **not** compare schemes (see Open Question 1) and never read `X-Forwarded-Host` (uvicorn ignores it; `[VERIFIED: code]` `proxy_headers.py` handles only `-For` and `-Proto`). Catch `ValueError` from `.port` -> reject. Unit cases to pin (current results `[VERIFIED: probe]`): `https://example.com` vs `example.com:443` (403 today -> accept), `https://example.com:443` vs `example.com` (403 -> accept), `http://Example.com` vs `example.com` (403 -> accept), `http://[::1]:8484` vs `[::1]:8484` (200, keep), `null` (403, keep), `https://user@example.com` (403, keep), look-alike `testserver.evil.com` and port mismatch (403, existing tests keep).

**SA-01 (simplest design that meets the owner wording):** the login handler already starts the disconnect watch around the hash; add a check **after the slot is acquired and before the bcrypt thread starts**, skipping the check and releasing the slot when `watch.client_gone()`. Implementation options: an optional `abort_if: Callable[[], bool]` parameter on `verify_password_async`/`_run_bounded`, checked right after `await limiter.acquire()` (release slot, raise a small sentinel/return a distinct result); keep the reservation (no `release`). Do not cancel `acquire()` from outside unless you handle the case where the acquire task completes at the same instant (the slot is then held with no owner; `_HashSlots.acquire` only handles its own cancellation). A queued request would still occupy its FIFO position until its turn, then yield the slot instantly. Also start the watch **before** the call so it can see a disconnect while queued (today it already wraps the whole `verify_password_async`; `[VERIFIED: code]`). Existing harness to reuse: `_RawLogin`, `_scenario`, `_gate_checkpw`, `_production_stack_app` in `tests/test_auth_hashing_async.py`; `test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot` is the closest existing test (currently asserts the check **runs**; SA-01 changes the expected `gate.started`/bcrypt-call count for the disconnected request).

**Do not put a disconnect watch in the Basic path as-is.** `watch_client_disconnect` calls `receive()` and its docstring says to start it only after the body is fully read. Inside `BaseHTTPMiddleware.dispatch` the downstream app has not read the body yet; a watch on `request.receive` can consume `http.request` body chunks from a POST/PUT sent with Basic credentials. SA-01 as worded is about the login form; apply it to Basic only if a test proves body safety. `[VERIFIED: code]` for the docstring and Starlette's `_CachedRequest`; the body-swallow consequence is `[ASSUMED]` (not reproduced). **Resolved in planning revision 1 (2026-12-01):** see Open Questions item 10; plan 94-06 starts the watch on the Basic path only after caching a bounded body with `request.body()`, with body-safety tests as the gate and a recorded fallback.

### Pattern 6: Exempt matching and sub-path (BNDRY-04)

```python
# Source: starlette._utils.get_route_path (starlette 1.10.0, verified); same function Starlette's router uses
from starlette.routing import get_route_path   # re-exported; confirmed importable
path = get_route_path(request.scope)           # root_path stripped; "" when path == root_path
EXEMPT = ("/health", "/static", "/login", "/setup")
exempt = any(path == p or path.startswith(p + "/") for p in EXEMPT) or path == "/reset" or path.startswith("/reset/")
```

Redirect targets and the `needs_setup` redirect must be prefix-aware: use `request.url_for("login_page")` / `request.url_for("setup_get")` (or `request.scope["root_path"]` + path) instead of the literal `"/login"` and `"/setup"` at `middleware.py` lines 126-127, 163. Keep `next` as the **full prefixed path** (today it is `/triggarr/settings`, which is what the browser must follow), and make `_safe_next_url` require that the target equals `root_path` or starts with `root_path + "/"` when a root_path is set (today any `/anything` passes, so it can leave the app but stay on the host). Hardcoded, not prefix-aware: `reset.html` lines 25 and 36 (`action="/reset/request"`, `"/reset/confirm"`) and `settings.html` lines 238 and 251 (`hx-get="/api/tags/..."`). `[VERIFIED: code]` (grep of templates; login/setup/base use `url_for`).

Note the exact-or-slash rule keeps `/login/` and `/static/x` exempt but `/loginx`, `/healthz`, `/setup-x` gated. `/static` exactly is also exempt under this rule; that is fine (it 307-redirects to `/static/`).

### Anti-Patterns to Avoid

- **Adding prefixed literals to `EXEMPT_PREFIXES`** or reading `ROOT_PATH` env in the middleware: use the scope.
- **Counting the no-header Basic challenge** as a failure: locks out normal browsers.
- **Releasing a reservation from `finally`/except** (limiter contract, cancelled and disconnected attempts keep their unit).
- **Reading `X-Forwarded-*` in app code to "fix" the client address** (existing rule; also would make the shared-bucket worse under spoofing).
- **Gating `/setup` in the middleware** or hard-setting `Secure` on cookies (breaks LAN HTTP).
- **Changing Origin/Auth middleware order** to fix headers: add `SecurityHeadersMiddleware` last instead; Auth stays before Origin, so unauthenticated cross-origin POSTs still get the auth response first.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Stripping the sub-path for matching | `path.removeprefix(os.environ["ROOT_PATH"])` | `starlette.routing.get_route_path(scope)` | Handles `path == root_path`, boundary at `/`, and missing prefix |
| Attempt counting/lockout | A third counter dict | Second `AttemptLimiter` instance | Atomic reserve, own-entry release, window pruning already tested in Phase 93 |
| Host/port/scheme parsing | Regexes or `split(":")` | `urllib.parse.urlsplit` (`.hostname`, `.port`) | IPv6 brackets, case, userinfo |
| Forwarded-header trust | Reading `X-Forwarded-For` | uvicorn `forwarded_allow_ips` | Only trusted peers rewrite `scope["client"]` |
| Warning flood control | `time.sleep`/ad-hoc globals scattered in handlers | One small helper: `dict[key] -> last_warned_monotonic`, hard cap on keys, interval | Matches existing `_disabled_warned_at` pattern (60 s) but per address and bounded |
| Cross-site test pages | Mocking the header in a unit test only | Playwright against the real server for the browser rows, header injection for the unit rows | D-06 requires actual engines |

**Key insight:** every control here exists in uvicorn, Starlette or the Phase 93 limiter; the work is wiring, ordering and evidence.

## Runtime State Inventory

Not a rename/refactor/migration phase. Omitted. (One adjacent note: the limiter state is in-process memory only and resets on restart; nothing is persisted, so the new Basic limiter needs no migration.)

## Preview verdicts from this research session

These are **inputs for Plan 1**, not final verdicts. Plan 1 must re-derive each as a committed test. Item names follow BNDRY-01.

| # | Item | Preview verdict | Evidence so far | Settles with |
|---|------|-----------------|-----------------|--------------|
| 1 | No Origin/Referer | Header-less POST is allowed by design (API/Basic/curl compatibility); cross-site browsers always send Origin `[ASSUMED]` | Unit: no-header POST passes `[VERIFIED: probe]` | D-06 three-engine Playwright: record Origin on a real cross-site form POST in each engine. Else "needs deployment evidence -> Phase 95 COMPAT-03 browser-style POST row" |
| 1b | Cross-site with no Origin/Referer (Sec-Fetch-Site) | **Built regardless (D-03)**. Today returns 200 `[VERIFIED: probe]` | Unit all four modes | Plan 2 fix + tests |
| 2 | Exempt-path matching | **Ruled out as a bypass.** `/login/../settings`, `/static/../settings`, `/static/%2e%2e/settings`, `/health%2f..%2fsettings`, `/setup/../settings` all 404 on a real server (raw socket); `//login` and `//health` redirect to login; `/%6Cogin` is unquoted by uvicorn to `/login`. Latent over-matching (`/loginx`, `/healthz`, `/setup-x`) has no routes today | `[VERIFIED: probe]` real uvicorn, h11 and httptools | Hardening fix still planned (BNDRY-04) + pinned route list |
| 3 | Sub-path (`ROOT_PATH=/triggarr`) | **REPRODUCED.** `/health`, `/login`, `/static/css/output.css` all 302 to `/login?next=/triggarr/...` (loop, health check fails); Location has no prefix; templates hardcode some paths | `[VERIFIED: probe]` real uvicorn | Plan 2 fix (D-04); Phase 95 sub-path deployment row confirms behind a real proxy |
| 4 | Client address, no/untrusted proxy | **Reproduces by design:** peer not in `forwarded_allow_ips` -> `request.client.host` is the proxy for every user (shared bucket); trusted peer -> per-XFF address. Not yet run on a server | Code read; uvicorn source `[VERIFIED: code]` | Real-server test with `forwarded_allow_ips` set/unset and spoofed XFF; then docs + conditional warning |
| 4b | `TRUSTED_PROXY_IPS=*` spoofing, limiter eviction (`_MAX_TRACKED_IPS`) | Unit-level REPRODUCED by construction: at capacity `_append` evicts the entry with the oldest first timestamp, so N distinct keys flush any record. Attacker needs control of the key (`*` trust or IPv6 address rotation) | `[VERIFIED: code]` | Unit test with small `max_tracked_ips`; per CONTEXT fix only if flushable in a supported configuration. `*` is documented-and-warned, so recommend documenting; owner decision if you want more (Open Question 5). Superseded in planning revision 1: not classified in advance; tested in supported configurations as verdict row R4c, see Open Questions item 5 |
| 5 | Cookie flags (5 `set_cookie` + 1 `delete_cookie`, plus Basic success in middleware) | Consistent by reading: `httponly=True, samesite="lax", secure=is_secure_request(request)`; Basic `set_cookie` has no explicit `path` (defaults to `/`); logout deletes with `path="/"` | `[VERIFIED: code]` | Per-site header assertions (unit) + real-server HTTPS-scheme via trusted `X-Forwarded-Proto` + three-engine cross-site POST must not carry the cookie (SameSite=Lax) |
| 6 | CSP | **REPRODUCED for middleware-generated and 500 responses** (302, 401, Basic 401, 403 and 500 lack CSP/XFO/nosniff). Normal page responses have it | `[VERIFIED: probe]` in-process, production order | Minor, not exploitable (no HTML body): D-05 small fix = add `SecurityHeadersMiddleware` last. 500s are produced by Starlette's `ServerErrorMiddleware` outside all user middleware: a header on those needs an exception handler or is left as a documented minor item (D-05: if larger, owner decision) |
| 7 | Origin vs Host false 403 | **REPRODUCED (unit):** default-port and mixed-case false rejections (table in Pattern 5). Browsers lowercase hosts and omit default ports in Origin; proxies that rewrite or append `$server_port` can trigger it `[ASSUMED]` | `[VERIFIED: probe]` | Plan 2 normalization; Phase 95 COMPAT-03 "nginx with and without Host rewriting" |
| 8 | Basic unthrottled | **REPRODUCED by inspection** (no limiter on the Basic path) | `[VERIFIED: code]` | Owner-decided (D-01); characterize then fix |
| 9 | Non-ASCII username -> 500 (login and Basic) | **REPRODUCED**, new finding, not in the requirements list | `[VERIFIED: probe]` `TypeError: comparing strings with non-ASCII characters is not supported` | Fix inside RLIM-03 work (bytes compare); regression test on both paths; record under D-05 (small, contained; no stack trace is exposed to the client, but a counted-failure 500 is wrong) |
| 10 | Reset-confirm limiter (`last_reset_time`) | Different mechanism: one confirm per 5 s per address, `"request"` global key; dict never pruned (grows per address). Recommend **document the difference, do not align** (a 43-char random token makes guessing infeasible; alignment would add a 429 path and a lockout surface to the recovery flow) | `[VERIFIED: code]` | Record in verdict file; mention in SECURITY.md |

No active credential exposure or exploitable bypass was found, so nothing needs the "pull forward into its own early plan" path.

## Common Pitfalls

### Pitfall 1: Counting the Basic challenge request
**What goes wrong:** Reserving a unit for any request that reaches `_handle_basic_auth` also counts the first header-less request every browser sends, so a normal browser burns allowance or gets 429 before it can authenticate.
**How to avoid:** Reserve only when an `Authorization: Basic ` header is present. Test: 20 header-less requests from one address, then a valid login still works.

### Pitfall 2: Refunding in the wrong place
**What goes wrong:** Releasing a unit from `finally` gives free guesses to cancelled or disconnected attempts.
**How to avoid:** Release only on verified success, once, per the `AttemptLimiter.release` docstring. Test: 10 wrong, then 1 right (right is refused with 429, not refunded), and 9 wrong then right then wrong is not limited.

### Pitfall 3: httpx and TestClient hide path-normalization behavior
**What goes wrong:** `httpx` normalizes `/static/../settings` to `/settings` client-side (this misled the first probe in this session: it showed a login redirect, not the real server behavior), and `TestClient` never exercises uvicorn's unquoting or `root_path` prepending.
**How to avoid:** Send dot-segment and `%2F` probes over a raw socket (helper above) to a real uvicorn server; assert on the status line and `Location`. Probe results: dot-segment/encoded variants 404; `//login` -> 302 `next=//login` (which `_safe_next_url` rewrites to `/`).

### Pitfall 4: Scheme comparison vs the pinned D-10 test
`tests/test_middleware.py::test_post_scheme_mismatch_is_allowed` pins "scheme comparison is intentionally absent (D-10); Do NOT change this test to assert 403". BNDRY-03's text says "scheme, host and port exactly". Comparing scheme would 403 every POST for users whose TLS-terminating proxy is not in `TRUSTED_PROXY_IPS` (the app then sees `http`). See Open Question 1.

### Pitfall 5: Basic-auth browser-style test cost
`verify_password` uses bcrypt cost 12 (about 0.25 s per wrong password; the probe subset of 223 tests ran in 39 s). A 10-failure lockout test with wrong passwords costs about 2.5 s; use wrong **usernames** (no hash) for the count and one wrong-password case for the hash path, or monkeypatch `verify_password_async`. For window expiry, set timestamps directly in `limiter.failures` as `tests/test_auth_hashing_async.py` does (lines near 1263); patching `time.monotonic` patches the global `time` module.

### Pitfall 6: Autouse reset fixtures
`tests/conftest.py` autouse `_reset_rate_limit_state` calls `routes._reset_rate_limiter()`, which resets only `_login_limiter`. The new Basic limiter and the new warning-throttle state must be reset by the same fixture (extend `_reset_rate_limiter` or add a sibling autouse fixture), or tests become order dependent (mirrors the existing `_reset_disabled_warned` fixture).

### Pitfall 7: Docs are pinned by tests
`tests/test_docs_accuracy.py` requires README and SECURITY.md to keep specific phrases ("asgi request scheme", "uvicorn", "trusted_proxy_ips", "x-forwarded-proto", "direct access", "blocked" or "firewalled") and forbids phrases such as "triggarr trusts the `x-forwarded-proto`". New docs must not trip these; run `pytest tests/test_docs_accuracy.py` after editing. Also existing README example `TRUSTED_PROXY_IPS=172.18.0.1` is the Docker network **gateway**, not a proxy container; BNDRY-05 docs should tell users to use the **proxy container's address or the whole user-defined network subnet** and how to find it (`docker network inspect`). `[ASSUMED]` that the container IP is the peer address uvicorn sees; confirm in Phase 95's Traefik/nginx/Caddy rows.

### Pitfall 8: Playwright engine availability and silent skip
Only Chromium is installed locally; Firefox/WebKit need `playwright install`. The repo's culture is "no silent skip" (`tests/conftest.py` `collect_ignore` for `tests/e2e` unless `TRIGGARR_E2E_IMAGE`; CI gates require 0 skipped). Mirror it: exclude the three-engine module from default collection unless an env var is set, and have the CI job fail on skips. Do not add browser tests to the default `tests/` run (the `test` job does not install browsers).

### Pitfall 9: Real cross-site in a browser test
`Sec-Fetch-Site` compares **sites**; ports are ignored for site-ness. `http://localhost:A` and `http://127.0.0.1:B` are **cross-site** (different hosts), whereas `localhost:A` vs `localhost:B` is only same-site. Both are loopback, so both are "potentially trustworthy" and the header is sent. `[CITED: MDN]` for trustworthiness; the localhost/127.0.0.1 pairing is `[ASSUMED]`, confirm per engine (record the observed header value instead of hard-coding the expectation; if an engine omits it, the row for that engine stays "needs deployment evidence" per D-06).

### Pitfall 10: Warning floods and secrets
D-07 warnings must name only the peer address and the protection. Do not log the `Authorization` value, cookie, `Origin`, `Referer` or `Sec-Fetch-Site` string. Bound the throttle dict (spoofed addresses under `*` trust would otherwise grow it). Follow the existing style `basic_auth_rejected reason={reason} client_ip={ip}` (for example `basic_auth_locked_out client_ip={ip}`, `cross_site_request_blocked client_ip={ip}`). Note the form-login failure log line does not include the IP today (`"Login failed: invalid credentials"`); do not "fix" that unasked.

## Code Examples

### Sec-Fetch-Site tests (unit, all four modes)

Use `tests/test_middleware.py`'s `_make_app()` for the middleware in isolation, and `tests/test_auth_middleware.py`'s `_make_auth_app(...)` plus `OriginCheckMiddleware` for per-mode coverage (Forms, Basic, External, Disabled each need an authenticated or pass-through route; External/Disabled pass `AuthMiddleware` untouched). Matrix per mode: `cross-site` with no Origin -> 403; `cross-site` with matching Origin -> 403 (header wins); `same-origin` -> 200; `same-site` with matching Origin -> 200; `none` -> 200; header absent -> 200 (API-key and Basic clients); unknown value (`future-value`) -> falls through to Origin check; GET with `cross-site` -> 200.

### Pinned public-route list (BNDRY-04)

Enumerate `app.routes` of the production app (`router` + `/static` mount) and assert that the set of paths that return a non-auth response unauthenticated equals an explicit allowlist: GET `/health`, GET `/login`, POST `/login`, GET `/setup`, POST `/setup`, GET `/reset/request`, GET `/reset/confirm`, POST `/reset/request`, POST `/reset/confirm`, and `/static/*`. Current route inventory `[VERIFIED: code]` from `routes.py`: all others (`/`, `/settings`, `/history`, `/partials/*`, `/api/*`, `/logout`, `/settings/*`, `/changelog`) are protected. Include one assertion per probe-matrix entry from CONTEXT (`/loginx`, `/login/`, `/login/../settings`, `//login`, `/%6Cogin`, `/static/../settings`, `/healthz`, `/reset`, `/resetx`, `/reset/`). Under `ROOT_PATH`, repeat for `/health`, `/login`, `/setup`, `/reset/request`, `/static/css/output.css` (reachable) and `/settings` (protected, redirect `Location` stays under the prefix, and `next` stays under the prefix).

### Untrusted-proxy warning (BNDRY-05, conditional on item 4 reproducing)

Detect without trusting the header: warn (once per interval, naming only `request.client.host`) when an `X-Forwarded-For` header is present **and** `request.client.host` is not one of its entries. For a trusted peer, uvicorn sets `client` from the header so the address is in it; for an untrusted peer uvicorn ignores the header and `client` stays the socket peer. Known blind spot: a chain whose entries include the peer itself. This reads the header only for a membership comparison, never for a trust decision. `[ASSUMED]` design (not in uvicorn docs); verify with the real-server test (trusted and untrusted peer, with and without XFF) and with a log-capture assertion that nothing but the peer address appears. The roadmap wording is "a single rate-limited warning names the untrusted peer and nothing else".

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Origin/Referer only | Add Fetch Metadata (`Sec-Fetch-Site`) as primary, Origin as fallback | Baseline widely available since March 2023 `[CITED: MDN]` | Rule D-03 follows OWASP guidance |
| `request.url.path` for routing decisions | `get_route_path(scope)` (root_path aware) | Starlette >= 0.33 era; present in 1.10.0 `[VERIFIED: probe]` | Sub-path fix |

**Deprecated/outdated:** nothing relevant. `fastapi.testclient` emits a deprecation warning about `httpx` vs `httpx2` (Starlette 1.10); existing tests tolerate it, do not chase it here.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Browsers always send Origin on cross-origin POST (all three engines) | Preview verdicts 1 | Row cannot be "ruled out"; stays "needs deployment evidence" (D-06 handles this) |
| A2 | `localhost` vs `127.0.0.1` pair yields `Sec-Fetch-Site: cross-site` and the header is sent in all three engines | Pitfall 9 | Browser test design changes (use a routed fake origin); per-engine rows may stay open |
| A3 | Docker proxy container's own IP (not the network gateway) is the peer uvicorn sees when proxy and Triggarr share a user-defined network | Pitfall 7 | BNDRY-05 docs would give wrong instructions; confirm in Phase 95 rows |
| A4 | A Basic-path disconnect watch on `request.receive` inside `BaseHTTPMiddleware` could swallow request-body chunks | Pattern 5 | If wrong, SA-01 could also cover Basic cheaply; if right, doing it would break Basic POST bodies |
| A5 | nginx `proxy_set_header Host $host:$server_port` and default `proxy_pass` Host rewrite are the realistic false-403 triggers | Preview verdicts 7 | Docs advice slightly off; Phase 95 nginx rows settle it |
| A6 | Untrusted-proxy detection heuristic ("client.host not in XFF") works | Code Examples | Warning false positives/negatives; verify in the real-server test |
| A7 | Strict-xfail is an acceptable way to commit reproduced-defect tests in a no-production-edit plan | Pattern 2 | Plan 1 would instead need failing tests on the branch (red CI) |

## Open Questions (RESOLVED)

All questions are resolved as of 2026-12-01 (planning revision 1). Owner decisions were answered by the owner in the plan-phase question dialog, 2026-12-01, and are recorded, quoted as the orchestrator recorded them, in `94-OWNER-DECISIONS.md` (written by plan 94-05) under the labels OD-1 to OD-5. OD-4 and OD-5 were added in planning revision 2: OD-4 accepts and documents that a Basic request with a chunked body or a body over 64 KiB gets no disconnect check, and OD-5 ships least-loaded limiter eviction and accepts and documents its residual (a table in which every record is equally exhausted). Technical questions were decided in planning. Plan numbers are the final ones (twelve plans, 94-01 to 94-12).

1. **Scheme comparison vs pinned D-10.**
   - Known: BNDRY-03 acceptance lists only default-port, mixed-case, trusted-proxy (accept) and foreign/look-alike (reject); an existing test pins scheme-agnostic comparison with a "do not change" warning.
   - **RESOLVED, owner decision OD-1 (2026-12-01):** "Scheme in cross-site check: KEEP IGNORING SCHEME. Compare host and port only; record as a deliberate, owner-approved deviation from BNDRY-03's "scheme, host and port" wording in the verdict file and docs. The existing scheme-agnostic test stays." Implemented by plan 94-08 (`_same_origin` takes no request scheme; `tests/test_middleware.py` untouched); the deviation is recorded in `94-VERDICTS.md` by plan 94-05 and documented in SECURITY.md by plan 94-12.

2. **Where the three-engine Playwright job lives.**
   - Known: `browser-e2e` is pinned by `tests/test_github_workflows.py`, `test_required_jobs_no_skip.py`, `test_ci_gate.py`; `ci-ready.needs` lists jobs explicitly; the job is container-based and Chromium-only.
   - **RESOLVED, owner decision OD-3 (2026-12-01):** "Browser CI: NEW REQUIRED `browser-boundary` job (merge + release prerequisite) WITH D-06 FALLBACK — if an engine cannot run in CI, that verdict row stays "needs deployment evidence" with a named Phase 95 check instead of a red build. Existing `browser-e2e` job unchanged." Implemented by plan 94-04: the job runs `python -m tests.browser_boundary.run_engines`, which probes each engine and applies the fallback through the committed record `ENGINES_WITHOUT_CI_EVIDENCE` in `tests/browser_boundary/engines.py` (an unrecorded missing engine, a stale record, a failed or skipped test and an empty run all fail the job; a recorded missing engine does not). Plan 94-05's consistency test forces rows R1, R5 and R6a to "needs deployment evidence" whenever that record is not empty. A Chromium-only `--smoke` mode exists for iteration and is never evidence.

3. **Basic request with no Authorization header from an already-limited client.**
   - **RESOLVED (technical):** still 401 with `WWW-Authenticate`, never 429 and never counted; 429 only when a Basic credential is presented by a limited client. Matches D-01. Implemented and tested by plan 94-06.

4. **500-page security headers.**
   - Starlette's `ServerErrorMiddleware` sits outside every user middleware; headers on 500s need an exception handler for `Exception` or wrapping the app.
   - **RESOLVED (technical, under D-05):** plan 94-10 fixes it with one registered `Exception` handler, a small contained change. If that does not work without a wider change, the plan stops work on that row, leaves its strict-xfail marker and records it as sent to the owner; plan 94-11 is a blocking decision checkpoint where the owner chooses fix-now or backlog; plan 94-12 writes the documentation and the final verdict table from the actual outcome, and its consistency test accepts the open marker only with a recorded owner decision. The ordering fix for 302/401/403/429 is taken in any case.

5. **Limiter eviction under `TRUSTED_PROXY_IPS=*` or IPv6 rotation.**
   - **RESOLVED (technical; the earlier recommendation to document it without testing is withdrawn):** it is not classified in advance. Plan 94-01 Group F tests, on a real server and without `*` trust, whether an attacker can flush a used-up record and return to that address with a fresh allowance: with one real address directly, with one real address behind a trusted appending proxy (forged left-hand `X-Forwarded-For` entries), and with many real addresses behind that proxy (an IPv6 `/64`). Plan 94-03 records the mechanism as a plain observation. Plan 94-05 derives verdict row R4c from the Group F markers. If it is `reproduced`, plan 94-06 changes `AttemptLimiter._append` to drop fully expired records first and otherwise the least-loaded record; if one address can create several records, that is an exploitable bypass and the roadmap pulls its fix into its own early plan. Plan 94-12 documents whatever the outcome is. Keying by IPv6 `/64` remains new behavior outside this phase.

6. **Pre-existing `/login/` 307 `Location`.**
   - **RESOLVED (technical):** not changed in this phase. Plan 94-01 Group E records the observed absolute `Location`; verdict row R11 is "needs deployment evidence" naming `COMPAT-03 (nginx with Host rewriting)`.

7. **SA-01 design** (raised in Pattern 5, not numbered originally).
   - **RESOLVED (technical):** an optional `abort_if` callable on `verify_password_async` / `_run_bounded`, evaluated once after the hash slot is obtained and before the worker thread starts; on True the slot is released and `PasswordCheckAborted` is raised; the login handler passes `watch.client_gone`, returns 400 and keeps the reservation. `acquire()` is never cancelled from outside. Login form only, as the owner worded it. Implemented by plan 94-07.

8. **Reset-confirm limiter (`last_reset_time`)** (CONTEXT "Claude's Discretion").
   - **RESOLVED (technical):** documented as different, not aligned: it guards a 43-character random token and aligning it would add a lockout to the recovery flow. Characterized by plan 94-03 (row R10), documented by plan 94-12.

9. **How the untrusted-proxy warning may detect its condition** (BNDRY-05 asks for the warning; BNDRY-03 says app code never reads `X-Forwarded-*`).
   - **RESOLVED, owner decision OD-2 (2026-12-01):** "Untrusted-proxy warning: ALLOW the one X-Forwarded-For comparison, DETECTION ONLY — read solely to decide whether to log the rate-limited warning, never for trust, client address or rate limiting; a test pins that it has no other effect." Implemented by plan 94-10, and only if verdict row R4a is `reproduced` (BNDRY-05 makes the warning conditional); a real-server test pins that the header changes no response and no limiter key.

10. **A disconnect watch on the Basic path** (assumption A4).
   - **RESOLVED (technical):** the watch is never started on an unread body. Plan 94-06 first caches a bounded body (no `Transfer-Encoding`, `Content-Length` absent or at most 64 KiB) with `await request.body()`, which Starlette's `_CachedRequest` replays to the downstream app, and only then starts `watch_client_disconnect`; a correct password whose client has gone returns 400 and keeps its unit, as on the login form. Body-safety tests (single message, several messages, over the cap, chunked; raw ASGI and a real server on both parsers) are the evidence gate. If the mechanism cannot be made body-safe it is not shipped: the gap becomes verdict row R12 and goes to the owner through plan 94-11. A chunked or larger body gets no watch; that case is stated as accepted, not as covered.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | tests | yes | `.venv` 3.11 (system 3.14.5) | — |
| uv | all commands | yes | 0.12.17 | — |
| uvicorn / h11 / httptools / websockets | real-server fixture | yes | 0.54.0 / 0.16.0 / 0.9.0 / 17.3 | — |
| Playwright + Chromium | D-06 (Chromium) | yes | 1.65.1, chromium-1208/1248 cached | — |
| Playwright Firefox and WebKit | D-06 | **no** (not cached locally) | — | `uv run playwright install firefox webkit` locally; CI installs them in the new job. If an engine cannot run in CI, its rows stay "needs deployment evidence" |
| Docker | image-based suites, Phase 95 | yes | 29.9.3 | — |
| ruff | lint | yes | 0.17.5 | — |

**Missing dependencies with no fallback:** none. **Missing with fallback:** Firefox and WebKit binaries (install step).

## Validation Architecture

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 9.2.0, pytest-asyncio 1.5.0 (`asyncio_mode = "auto"`), pytest-playwright 0.10.0 |
| Config file | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| Quick run command | `uv run pytest tests/test_auth_middleware.py tests/test_middleware.py tests/test_auth_hashing_async.py tests/test_auth_routes.py tests/test_auth_integration.py tests/test_root_path.py tests/test_docs_accuracy.py -q -x` (223 tests, ~39 s on this branch, all passing) |
| Full suite command | `uv run pytest tests/ -x -q` ; lint: `uv run ruff check triggarr/ tests/` |
| Three-engine browser command (new) | `TRIGGARR_BROWSER_BOUNDARY=1 uv run pytest tests/browser_boundary -q -p no:cacheprovider --browser chromium --browser firefox --browser webkit` (module/env-var names are a proposal; exclude from default collection like `tests/e2e`) |

### Phase Requirements -> Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| BNDRY-01 | Verdict file complete: every row has test/evidence, "needs deployment evidence" rows name a Phase 95 check | doc-consistency test (parse verdict table; every `needs deployment evidence` row contains a COMPAT id) | `uv run pytest tests/test_boundary_verdicts.py -q` | Wave 0 (new) |
| BNDRY-01 | Real-server fixture works; sub-path, proxy, Secure-over-trusted-proto behaviors | integration (real uvicorn, h11 + httptools) | `uv run pytest tests/test_boundary_realserver.py -q` | Wave 0 (new) |
| BNDRY-02 | cross-site POST/PUT/PATCH/DELETE -> 403 in Forms/Basic/External/Disabled, with and without Origin/Referer; same-origin/same-site/none/header-less pass; D-07 warning rate-limited and secret-free | unit/integration | `uv run pytest tests/test_boundary_sec_fetch.py -q` | Wave 0 (new) |
| BNDRY-02 | Real engines: record Origin and Sec-Fetch-Site on cross-site form POST; Lax cookie not sent | browser (3 engines) | three-engine command above | Wave 0 (new) |
| BNDRY-03 | Normalization matrix (default port, case, IPv6, `null`, userinfo, look-alike, port mismatch); existing `tests/test_middleware.py` stays green | unit | `uv run pytest tests/test_middleware.py tests/test_boundary_origin.py -q` | existing + Wave 0 |
| BNDRY-04 | Exact-or-slash matching, probe matrix (TestClient for logic, raw socket on real server for dot-segments), pinned public-route list, sub-path reachability + `next` stays in app + templates prefix-aware + logout cookie expiry under root_path | unit + real server | `uv run pytest tests/test_boundary_paths.py tests/test_root_path.py -q` | Wave 0 (new) + existing |
| BNDRY-05 | README/SECURITY.md contain the Docker-network trusted-proxy guidance, `*` spoofing warning, header-less limitation, username-timing note; conditional warning fires for untrusted peer only, rate-limited | doc test + real server | `uv run pytest tests/test_docs_accuracy.py tests/test_boundary_proxy.py -q` | existing + Wave 0 |
| RLIM-02 | 10 failures -> 11th gets 429 + `Retry-After`; ordinary failure 401 + `WWW-Authenticate: Basic realm="Triggarr"`; refused attempts add nothing and window expiry unlocks even after retries; success releases; separate counter from login (flood either, other unaffected); no-header challenge not counted; concurrent burst bounded | unit/async (httpx ASGITransport + `_BcryptGate`) | `uv run pytest tests/test_basic_rate_limit.py -q` | Wave 0 (new) |
| RLIM-03 | Wrong username consumes allowance on login and Basic; non-ASCII username -> 401/normal failure, not 500, counted; timing documented | unit | `uv run pytest tests/test_basic_rate_limit.py tests/test_auth_routes.py -q` | Wave 0 + existing |
| SA-01 | Disconnect while queued -> no bcrypt call for that request, unit kept, slot released immediately | async (existing `_RawLogin`/`_scenario` harness) | `uv run pytest tests/test_auth_hashing_async.py -q -k "queued or disconnect"` | existing file; update 1 test + add 1 |
| CSP item | Security headers present on 302/401/403/429 (and 500 if D-05 allows) | unit | `uv run pytest tests/test_middleware.py tests/test_boundary_headers.py -q` | existing + Wave 0 |

### Sampling Rate
- **Per task commit:** the Quick run command above (or only the new test file for that task).
- **Per wave merge:** `uv run pytest tests/ -x -q` and `uv run ruff check triggarr/ tests/`.
- **Phase gate:** full suite green; three-engine job green (or rows kept "needs deployment evidence"); Codex adversarial pass and required vibe-check per `CLAUDE.md` before verify.

### Wave 0 Gaps
- [ ] `tests/realserver.py` (thread-hosted uvicorn helper; `RealServer`, raw-socket GET)
- [ ] `tests/test_boundary_realserver.py`, `test_boundary_paths.py`, `test_boundary_origin.py`, `test_boundary_sec_fetch.py`, `test_boundary_headers.py`, `test_boundary_proxy.py`, `test_basic_rate_limit.py`, `test_boundary_verdicts.py` (names are proposals)
- [ ] `tests/browser_boundary/` Playwright module + conftest (own cross-site page server) and CI job wiring (Open Question 2)
- [ ] Extend `tests/conftest.py` autouse reset to cover the Basic limiter and warning throttles
- [ ] Framework install: none for pytest; `playwright install firefox webkit` for local three-engine runs

## Security Domain

`security_enforcement` is not set to false in `.planning/config.json` (absent = enabled).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | bcrypt (unchanged cost/format), per-address failed-attempt limits on both Forms and Basic, constant-compare of username (bytes) |
| V3 Session Management | yes | Signed `triggarr_session` cookie: HttpOnly, SameSite=Lax, Secure per ASGI scheme; verify at every set/clear site |
| V4 Access Control | yes | Deny-by-default exempt list with exact-or-`prefix/` matching; pinned public-route test |
| V5 Input Validation | yes | Normalized Origin/Host parsing; `_safe_next_url` open-redirect guard made sub-path aware; Basic base64 `validate=True` and control-char rejection kept |
| V6 Cryptography | no change | No hand-rolled crypto; `secrets.compare_digest` over bytes |
| V13/CSRF | yes | `Sec-Fetch-Site` + Origin/Referer fallback; header-less requests allowed (documented limitation) |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Basic-auth password guessing / bcrypt CPU exhaustion | Spoofing / DoS | Separate reserve-before-hash limiter, 429 + Retry-After, refused attempts run no hash |
| Cross-site state change (CSRF) in External/Disabled/Basic modes | Tampering | Sec-Fetch-Site rule + Origin check in all modes |
| Rate-limit evasion by forged `X-Forwarded-For` | Spoofing | Trust only `forwarded_allow_ips`; docs warn against `*`; eviction tested in supported configurations (row R4c) and the rule changed by plan 94-06 if it reproduces |
| Shared-bucket lockout behind untrusted proxy | DoS | Docs for trusting the proxy; conditional rate-limited warning |
| Auth bypass via path tricks | Elevation | Exact matching; real-server probe matrix; routes never reached for dot-segments |
| Open redirect via `next` | Spoofing | Existing `_safe_next_url` + root_path containment |
| Credential/secret leakage in warnings | Info disclosure | Warnings carry peer address only; assert in tests with a log sink |
| Stack-trace exposure on 500 | Info disclosure | 500s from non-ASCII usernames removed; no handler exposes details (global rule) |
| Log flooding | DoS | Bounded, interval-limited warning helper |

## Sources

### Primary (HIGH confidence)
- Repository source on branch `phase-94-auth-boundary-review`: `triggarr/web/middleware.py`, `triggarr/web/rate_limit.py`, `triggarr/web/routes.py` (login, logout, setup, reset, cookie sites, `_safe_next_url`), `triggarr/auth.py`, `triggarr/web/disconnect.py`, `triggarr/__main__.py`, templates, `tests/conftest.py`, `tests/test_auth_hashing_async.py`, `tests/test_middleware.py`, `tests/test_auth_middleware.py`, `README.md` (Security Model, Reverse Proxy), `SECURITY.md`, `.github/workflows/ci.yml`
- Installed `uvicorn/middleware/proxy_headers.py` (trusts only `X-Forwarded-For`/`-Proto`), `uvicorn/protocols/http/h11_impl.py` (`root_path` prepended, path unquoted), `starlette/_utils.py::get_route_path`, `starlette/middleware/base.py::_CachedRequest`
- Probes run against a real uvicorn 0.54.0 server (h11 and httptools) and in-process TestClient, this session (scripts in session scratchpad, not committed)
- https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Sec-Fetch-Site (values, Baseline March 2023, only sent to potentially trustworthy URLs)
- https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html (Fetch Metadata policy, Origin matching, missing-header guidance)
- `.planning/research/SUMMARY.md`, `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md` (Phases 94-95), `.planning/backlog/MAINTENANCE.md` (SA-01)

### Secondary (MEDIUM confidence)
- MDN per-browser versions for Sec-Fetch-Site (Chrome 76, Firefox 90, Safari 16.4) were stated from general knowledge in the fetched summary, not the compat table; treat as `[ASSUMED]`

### Tertiary (LOW confidence)
- Cross-engine behavior (A1, A2, A3, A5, A6): not yet run

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH, nothing new, versions read from the installed environment
- Architecture / defects: HIGH for the reproduced items (observed), MEDIUM for proxy items not yet run on a server
- Pitfalls: HIGH for code-derived ones, MEDIUM for browser/proxy ones

**Research date:** 2026-12-01
**Valid until:** 2026-12-31 (stable stack; re-check if uvicorn or Starlette are bumped by Dependabot before execution)
