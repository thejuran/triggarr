# Phase 94: Auth-Boundary Review, Reproduce Then Fix - Pattern Map

**Mapped:** 2026-12-01
**Files analyzed:** 27 (11 modified production/CI/doc files, 16 new test/doc files)
**Analogs found:** 25 / 27 (2 partial or none: three-engine Playwright module, thread-hosted real-uvicorn fixture)

Line numbers refer to the branch `phase-94-auth-boundary-review` as of this mapping.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| `triggarr/web/middleware.py` (Basic limiter in `_handle_basic_auth`) | middleware | request-response | `triggarr/web/routes.py::login_post` (lines 2065-2145) | exact (same limiter, same reserve/release rules) |
| `triggarr/web/middleware.py` (`OriginCheckMiddleware`: Sec-Fetch-Site + Origin normalization) | middleware | request-response | itself (lines 63-86) + `tests/test_middleware.py` | exact (extend in place) |
| `triggarr/web/middleware.py` (`AuthMiddleware` exempt matching + prefix-aware redirects) | middleware | request-response | itself (lines 123-168), `/reset` exact-or-slash predicate | exact (extend in place) |
| `triggarr/web/rate_limit.py` (Basic limiter instance; `RateLimitedWarning` helper) | utility | in-memory state | `AuthMiddleware._disabled_warned_at` (middleware.py 96-98, 135-143) and `rate_limit.py::AttemptLimiter` | role-match |
| `triggarr/web/routes.py` (non-ASCII username compare, `_safe_next_url` sub-path, SA-01 call site) | controller | request-response | `routes.py` line 791 (`.encode()` compare), lines 239-262 | exact |
| `triggarr/auth.py` (SA-01 abort hook before bcrypt) | service | request-response / event-driven | `_run_bounded` / `_HashSlots` (auth.py 79-225) | exact (extend in place) |
| `triggarr/__main__.py` (add `SecurityHeadersMiddleware` last = outermost) | config | n/a | itself (lines 68-71) | exact |
| `triggarr/templates/reset.html`, `settings.html` (prefix-aware paths) | component | request-response | `base.html`, `login.html`, `setup.html` (use `url_for`) | exact |
| `tests/realserver.py` (thread-hosted uvicorn + raw-socket GET) | utility (test helper) | request-response | none in repo (RESEARCH Pattern 1 is the spec); `tests/test_auth_hashing_async.py::_production_stack_app` for the app | partial |
| `tests/test_boundary_realserver.py`, `test_boundary_paths.py`, `test_boundary_proxy.py` | test | request-response (real server) | `tests/test_root_path.py` (structure) + `tests/realserver.py` | partial |
| `tests/test_boundary_origin.py`, `test_boundary_sec_fetch.py` | test | request-response | `tests/test_middleware.py` | exact |
| `tests/test_boundary_headers.py` | test | request-response | `tests/test_middleware.py` + `_production_stack_app` | role-match |
| `tests/test_basic_rate_limit.py` | test | request-response (async) | `tests/test_auth_hashing_async.py` (`_basic_app`, `_basic_header`, `_scenario`, `_BcryptGate`) | exact |
| `tests/test_auth_hashing_async.py` (update 1 test, add 1 for SA-01) | test | async/event-driven | itself, `test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot` (line 1162) | exact |
| `tests/test_boundary_verdicts.py` | test (doc consistency) | batch/parse | `tests/test_docs_accuracy.py` | role-match |
| `tests/conftest.py` (reset Basic limiter and warning throttles) | config (fixture) | n/a | itself (lines 22-35) | exact |
| `tests/browser_boundary/` (Playwright, 3 engines) + `conftest.py` | test | request-response (browser) | `tests/e2e/conftest.py` (collect_ignore gate, no silent skip) | partial |
| `.github/workflows/ci.yml` (new `browser-boundary` job, `ci-ready.needs`) | config | batch | `browser-e2e` job (lines 291-386) and `ci-ready` (423-444) | role-match |
| `tests/test_github_workflows.py`, `test_required_jobs_no_skip.py`, `test_ci_gate.py` (pinned job lists) | test | config-parse | themselves | exact (extend) |
| `README.md`, `SECURITY.md` (proxy docs, timing note, header-less limitation) | doc | n/a | existing Security Model / Reverse Proxy sections; `tests/test_docs_accuracy.py` pins | exact |
| `.planning/phases/94-.../94-VERDICTS.md` | doc | n/a | none; structure from RESEARCH "Preview verdicts" table | none |

## Pattern Assignments

### `triggarr/web/middleware.py` Basic limiter (middleware, request-response)

**Analog:** `triggarr/web/routes.py::login_post` (reserve on arrival, keep on failure, release only on verified success).

**Limiter wiring pattern** (`routes.py` 2024-2062): module-level instance, delegating helpers, reset helper.
```python
_login_limiter = AttemptLimiter(
    max_attempts=_MAX_ATTEMPTS,
    window_seconds=_WINDOW_SECONDS,
    max_tracked_ips=_MAX_TRACKED_IPS,
)
def _reserve_attempt(ip): return _login_limiter.reserve(ip)
def _release_attempt(reservation): _login_limiter.release(reservation)
def _reset_rate_limiter(): _login_limiter.reset()
```
Basic gets a second `AttemptLimiter(...)` instance (own `failures` dict). Place it in `rate_limit.py` or `middleware.py` (middleware cannot import from `routes.py` without a cycle risk; `routes.py` already imports from the web package). Add its `reset()` to the helper that `tests/conftest.py` calls.

**Reserve then 429 pattern** (`routes.py` 2080-2095), adapt for Basic (no template, bare Response):
```python
client_ip = request.client.host if request.client else "unknown"
reservation, retry_after = _reserve_attempt(client_ip)
if reservation is None:
    ...
    resp.headers["Retry-After"] = str(retry_after)
    return resp
```
Basic version: `Response(status_code=429, headers={"Retry-After": str(retry_after)})`. Reserve only when `authorization.startswith("Basic ")` (header-less challenge is not counted).

**Release only on success, before `call_next`** (`routes.py` 2114-2118):
```python
if credentials_ok:
    _release_attempt(reservation)
```
Never release from `finally` or exception paths (`rate_limit.py` `release` docstring, lines 103-111).

**Existing Basic handler to modify** (`middleware.py` 171-217): keep the decode, control-char check, cookie set, and the `basic_auth_rejected reason={reason} client_ip={ip}` log style:
```python
logger.warning(
    "basic_auth_rejected reason={reason} client_ip={ip}",
    reason="control_char",
    ip=client_ip,
)
```
Replace `secrets.compare_digest(username, auth.username)` (line 197) with the bytes form (see next entry).

**Non-ASCII fix analog** (`routes.py` 786-791):
```python
# compare_digest refuses non-ASCII str arguments with a TypeError.
if not secrets.compare_digest(submitted_token.encode(), _instance_list_token(current_settings).encode()):
```
Apply `secrets.compare_digest(username.encode(), auth.username.encode())` at both `middleware.py` line 197 and `routes.py` line 2101.

**Cookie set analog** (the Basic success cookie, `middleware.py` 202-210; all other sites at `routes.py` 1973, 2121, 2248, 2682 and `delete_cookie` 2151): `max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax", secure=is_secure_request(request)`. Logout `delete_cookie` passes `path="/"`; the Basic `set_cookie` passes none (defaults to `/`). Cookie assertions in tests should cover all six sites.

---

### `triggarr/web/middleware.py` `OriginCheckMiddleware` (middleware, request-response)

**Analog:** itself, lines 63-86.
```python
if request.method in ("POST", "PUT", "PATCH", "DELETE"):
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    host = request.headers.get("host", "")
    if origin:
        if urlparse(origin).netloc != host:
            return Response("Forbidden", status_code=403)
    elif referer and urlparse(referer).netloc != host:
        return Response("Forbidden", status_code=403)
return await call_next(request)
```
Insert the `Sec-Fetch-Site: cross-site` check before this block (value `.strip().lower() == "cross-site"` returns `Response("Forbidden", status_code=403)`), then replace the raw `netloc` comparison with a normalized compare helper (RESEARCH Pattern 5: `urlsplit`, lowercase host, effective port from default for the Origin's scheme, scheme not compared, `ValueError` from `.port` rejects). The scheme-agnostic behavior is pinned by `tests/test_middleware.py::test_post_scheme_mismatch_is_allowed` ("Do NOT change"); keep it green. This is now also owner decision OD-1 (2026-12-01): the scheme is deliberately not compared, recorded as a deviation from BNDRY-03's wording.

**Warning throttle analog** (D-07), `AuthMiddleware` lines 96-98 and 135-143:
```python
_disabled_warned_at: float = 0.0
_DISABLED_WARN_INTERVAL: float = 60.0  # seconds
...
now = time.monotonic()
if now - AuthMiddleware._disabled_warned_at >= AuthMiddleware._DISABLED_WARN_INTERVAL:
    logger.warning("...")
    AuthMiddleware._disabled_warned_at = now
```
The new helper is this pattern keyed per address with a hard cap on keys (spoofed addresses must not grow it). Log lines follow `basic_auth_rejected reason={reason} client_ip={ip}`, for example `cross_site_request_blocked client_ip={ip}` and `basic_auth_locked_out client_ip={ip}`. Log only the peer address, never header values.

---

### `triggarr/web/middleware.py` `AuthMiddleware` exempt matching (middleware, request-response)

**Analog:** the existing `/reset` predicate, lines 124-137:
```python
path = request.url.path
if path == "/reset" or path.startswith("/reset/") or any(path.startswith(prefix) for prefix in EXEMPT_PREFIXES):
    return await call_next(request)
```
Extend to exact-or-`prefix/` for all five, and use `starlette.routing.get_route_path(request.scope)` instead of `request.url.path` so `ROOT_PATH` is stripped. Redirect literals to fix: `"/setup"` (lines 147, 149) and `f"/login?next={next_url}"` (line 164). Build both redirects as relative paths from the scope's `root_path` (plan 94-09's decision: a proxy that rewrites the Host header must not be able to make a redirect point at the internal host name), and keep `next` as the full prefixed path.

**`_safe_next_url` to tighten** (`routes.py` 239-262): add a sub-path containment check (`root_path` equals or `root_path + "/"` prefix) when `request.scope["root_path"]` is set. Callers pass only `next_param`, so the signature gains an optional `root_path` argument.

---

### `triggarr/auth.py` SA-01 abort (service, event-driven)

**Analog:** `_run_bounded` (lines 175-215) and `_HashSlots.acquire` (97-112). Insert the abort check right after `await limiter.acquire()`:
```python
limiter = _get_hash_limiter()
await limiter.acquire()
try:
    inner = asyncio.ensure_future(to_thread.run_sync(fn, *args))
except BaseException:
    limiter.release()
    raise
```
Add an optional `abort_if: Callable[[], bool] | None` parameter on `verify_password_async` and `_run_bounded`; after `acquire()`, if `abort_if and abort_if()`: `limiter.release()` and return a distinct result (sentinel or raise a small exception). Do not cancel `acquire()` from outside (the slot would be held with no owner).

**Call site** (`routes.py` 2101-2104) already runs the watch around the hash:
```python
async with watch_client_disconnect(request.receive) as watch:
    credentials_ok = await verify_password_async(password, auth.password_hash.get_secret_value())
    client_gone = watch.client_gone()
```
Pass `abort_if=watch.client_gone`. Do not copy this watch into the Basic path as it stands (it reads `receive()` before the downstream app has read the body). Plan 94-06 starts it there only after caching a bounded body with `await request.body()`; see "Planning revision 1" at the end of this file.

---

### `triggarr/__main__.py` middleware order (config)

**Analog:** itself, lines 68-71. `add_middleware` inserts at index 0, so the last added is outermost. Move `SecurityHeadersMiddleware` to the last `add_middleware` call (keep Auth before Origin in run order). Update the inline "runs Nth" comments. `tests/test_auth_hashing_async.py::_production_stack_app` (lines 779-790) mirrors this order and must be updated or shared with the new helper in the same change.

---

### `tests/test_boundary_origin.py`, `tests/test_boundary_sec_fetch.py` (test, request-response)

**Analog:** `tests/test_middleware.py` lines 1-80.
```python
def _make_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware)
    @app.post("/test")
    async def post_endpoint():
        return {"status": "ok"}
    ...
client = TestClient(_make_app())

def test_post_mismatched_origin_returns_403():
    response = client.post("/test", headers={"Origin": "http://evil.com", "Host": "testserver"})
    assert response.status_code == 403
```
Per-mode (Forms, Basic, External, Disabled) coverage uses `tests/test_auth_middleware.py::_make_auth_app(auth_config)` (lines 40-67) plus `_configured_auth(method=...)` (lines 78-90) and `_basic_auth_header` (lines 99-102), with `OriginCheckMiddleware` added. Add `SecurityHeadersMiddleware`/`OriginCheckMiddleware` order as in production.

---

### `tests/test_basic_rate_limit.py` (test, async request-response)

**Analog:** `tests/test_auth_hashing_async.py`. Reuse (import or lift) `_basic_app` (line ~758), `_basic_header`, `_scenario(app, *gates, host=...)` (line 740), `_BcryptGate`/`_gate_checkpw` (53-98), `_wait_gate`, `_assert_loop_free`. Failure counting seeds: `_record_failure` / `_login_failures` dict timestamps for window expiry (do not patch `time.monotonic`). Use wrong usernames for the 10-count (no bcrypt) and one wrong-password case for the hash path (bcrypt cost 12 is slow).

---

### `tests/test_auth_hashing_async.py` SA-01 (test)

**Analog:** `test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot` (line 1162): holders fill both slots, `_RawLogin` queues, `raw.deliver_disconnect()`, then releases the gate. Update to assert the disconnected request starts no bcrypt call (`gate.started` stays at 2), keeps its unit (`len(_login_failures.get(_ADDR, [])) == 1`) and the slot count returns to 0.

---

### `tests/conftest.py` reset fixtures (config)

**Analog:** lines 22-35, two autouse fixtures:
```python
@pytest.fixture(autouse=True)
def _reset_disabled_warned():
    AuthMiddleware._disabled_warned_at = 0.0
    yield
    AuthMiddleware._disabled_warned_at = 0.0

@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    _reset_rate_limiter()
    yield
    _reset_rate_limiter()
```
Extend `_reset_rate_limiter` (routes.py 2059) or add a sibling autouse fixture to clear the Basic limiter and the new warning-throttle state.

---

### `tests/realserver.py` (test helper) and real-server tests

**Analog:** none in the repo (no existing test runs a real uvicorn). Follow RESEARCH Pattern 1 (`RealServer` class: pre-bound `127.0.0.1:0` socket, `uvicorn.Config(..., lifespan="off", proxy_headers=True, forwarded_allow_ips=..., root_path=...)`, daemon thread, wait for `server.started`, `should_exit` on exit) and the raw-socket GET helper for dot-segment paths. App under test: lift `_production_stack_app` (`test_auth_hashing_async.py` 779-790). Settings: `_make_route_app(_configured_auth())` from `tests/test_auth_routes.py` (lines 82-107) builds state via `SettingsModel.model_construct(...)`.

---

### `tests/browser_boundary/` and CI job (test, config)

**Analog (gate pattern):** `tests/conftest.py` lines 12-17:
```python
collect_ignore: list[str] = [] if os.environ.get("TRIGGARR_E2E_IMAGE") else ["e2e"]
```
Mirror with a second env var (proposed `TRIGGARR_BROWSER_BOUNDARY`) so the module is excluded from the default run, never silently skipped. **CI analog:** `browser-e2e` job (ci.yml 291-386): SHA-pinned actions (`actions/checkout@3d3c42e5...`, `astral-sh/setup-uv@07a047e6...`, `actions/setup-python@6d4fd22b...`), `uv sync --locked --extra dev`, `uv run --no-sync playwright install --with-deps chromium`. New job installs `chromium firefox webkit`. Leave `browser-e2e` untouched. `ci-ready` (lines 423-444) lists required jobs in two places (`needs:` and the `required = {...}` set), and the pinned-shape tests (`test_github_workflows.py`, `test_required_jobs_no_skip.py`, `test_ci_gate.py`) must be updated in the same change.

---

### `README.md` / `SECURITY.md` docs

**Constraint analog:** `tests/test_docs_accuracy.py` requires phrases ("asgi request scheme", "uvicorn", "trusted_proxy_ips", "x-forwarded-proto", "direct access", "blocked"/"firewalled") and forbids "triggarr trusts the `x-forwarded-proto`". Run it after editing. The existing example `TRUSTED_PROXY_IPS=172.18.0.1` is the network gateway; guide users to the proxy container address or network subnet (`docker network inspect`).

## Shared Patterns

### Reserve-before-check, release-on-success-only
**Source:** `triggarr/web/rate_limit.py` lines 83-111 (`reserve`, `release`)
**Apply to:** Basic limiter, login (SA-01 keeps the reservation when aborted).
```python
reservation, retry_after = limiter.reserve(ip)   # sync, atomic; refused attempts add nothing
...
limiter.release(reservation)                      # only after verified success, at most once
```

### Client address
**Source:** `routes.py` 2080 and `middleware.py` 180
**Apply to:** every limiter and warning path.
```python
client_ip = request.client.host if request.client else "unknown"
```
Never read `X-Forwarded-*` for a trust decision (uvicorn rewrites `scope["client"]` for trusted peers only).

### Logging
**Source:** `middleware.py` 190-194. Loguru, structured `key={value}` style, named reasons, peer address only; never credentials, cookies, Origin, Referer or Sec-Fetch-Site values. The redacting sink is the project convention (CLAUDE.md).

### Bytes compare for usernames
**Source:** `routes.py` 786-791 (`.encode()` before `secrets.compare_digest`). Apply to `middleware.py` 197 and `routes.py` 2101.

### Plain 401 Basic challenge
**Source:** `middleware.py` 213-217
```python
return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Triggarr"'})
```
Unchanged for ordinary wrong credentials and the header-less challenge; 429 carries `Retry-After` only.

### Prefix-aware URLs
**Source:** `routes.py` (`request.url_for("dashboard")`, `request.url_for("login_page")`), `base.html`, `login.html`, `setup.html` (`url_for`). Apply to redirects in `AuthMiddleware` and to hardcoded paths at `reset.html` lines 25 and 36 and `settings.html` lines 238 and 251.

### Test harness for async auth
**Source:** `tests/test_auth_hashing_async.py` (`_BcryptGate`, `_scenario`, `_RawLogin`, `_production_stack_app`); `tests/test_auth_routes.py::_make_route_app`; `tests/test_auth_middleware.py::_make_auth_app`, `_configured_auth`.

### Strict xfail for the reproduce plan
**Source:** RESEARCH Pattern 2 (no repo analog). The reproduce plans (94-01 to 94-03) write correct-behavior tests for reproduced defects as `@pytest.mark.xfail(strict=True, reason="REPRODUCED R<id>: <one line>")`; each fix plan (94-06 to 94-10) removes the marker in the RED commit of the plan that fixes that row.

## Conventions

Derived with `gsd-tools verify conventions --derive --scope triggarr` (Python package; JS-oriented axes are not applicable).

| Axis | Dominant | Share | Entropy | Status |
|---|---|---|---|---|
| File-name casing | camel (tool label; the Python files are lowercase/snake, for example `rate_limit.py`) | 76% | 0.65 | named contract (label unreliable for Python) |
| Identifier casing | none (Pascal 98, camel 98, CONSTANT 22) | 43% | 0.79 | contested hotspot (Python mixes snake_case functions with PascalCase classes; follow PEP 8 and ruff) |
| Export style | insufficient data | n/a | n/a | not applicable to Python |
| Import style | insufficient data | n/a | n/a | not applicable to Python |
| Python wildcard imports | explicit | 100% | 0 | named contract |
| Python import relativity | absolute (`from triggarr.x import y`) | 100% | 0 | named contract |

**Contested hotspots (author's choice):** match each directory's local style. The prototype split in the GSD tooling (CJS `bin/lib/**` vs ESM `sdk/src/**`) does not exist in this repo. Here the project rules in CLAUDE.md govern: ruff (E, F, I, UP, B, SIM), line length 120, `from __future__ import annotations`, absolute imports, Loguru only, `SecretStr` read only at client init, atomic file writes.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `tests/realserver.py` | test helper | request-response | No existing test starts a real uvicorn; use RESEARCH Pattern 1 |
| `tests/browser_boundary/*` | test | browser | Existing Playwright suite is container-based and Chromium-only; reuse only its gating and no-skip conventions |
| `94-VERDICTS.md` | doc | n/a | No prior verdict table; use the RESEARCH "Preview verdicts" columns (item, verdict, evidence, settles with) and the `tests/test_boundary_verdicts.py` rule that every "needs deployment evidence" row names a Phase 95 COMPAT id |

## Metadata

**Analog search scope:** `triggarr/web/`, `triggarr/auth.py`, `triggarr/__main__.py`, `tests/` (middleware, auth, hashing, root path, conftest, e2e), `.github/workflows/ci.yml`
**Files scanned:** about 20 read or grepped
**Pattern extraction date:** 2026-12-01

---

## Planning revision 1 (2026-12-01)

Changes made to the plans after the first plan check, so this map and the plans agree. Plan numbers are final: 94-01 to 94-03 reproduce (wave 1), 94-04 browser evidence and CI job, 94-05 owner decisions and verdict table, 94-06 Basic limiter, 94-07 SA-01, 94-08 cross-site rule, 94-09 exempt matching and sub-path, 94-10 security headers and proxy warning, 94-11 owner decision on escalated items, 94-12 documentation and closure.

| File | Role | Closest analog | Note |
|------|------|----------------|------|
| `tests/realserver.py` (`RealServer`, `proxied_path`) | test helper | none | One `_shutdown()` routine runs from `__exit__`, from a failed `__enter__` and from a failed constructor. `proxied_path` models a prefix-stripping proxy: browser-visible addresses are asserted with the prefix and forwarded with exactly one prefix removed |
| `tests/test_boundary_paths.py` (public-route pin) | test | `tests/test_auth_hashing_async.py::_production_stack_app` | The inventory walks the whole `app.routes` table (app-level routes, mounts, router routes), with negative controls and a source guard on `triggarr/__main__.py` |
| `tests/test_boundary_eviction.py` | test | Phase 93 limiter unit tests | Observation of the eviction rule only; the verdict for row R4c comes from Group F in `tests/test_boundary_realserver.py` |
| `tests/browser_boundary/engines.py`, `run_engines.py`, `tests/test_browser_boundary_runner.py` | test tooling | the junit gate step of the `browser-e2e` job | Committed D-06 fallback record `ENGINES_WITHOUT_CI_EVIDENCE`; runner with pure `plan_run` / `check_junit` functions and a `--smoke` mode; subprocess calls use argument lists with an allowlisted engine name |
| `.github/workflows/ci.yml` `browser-boundary` | config | `browser-e2e` (setup steps only) | One run step invoking the runner with `--install-with-deps`; required through `ci-ready`, `ALL_JOBS` and `REQUIRED_JOBS` (owner decision OD-3) |
| `triggarr/web/middleware.py` `_handle_basic_auth` | middleware | `routes.py::login_post` disconnect branch | `await request.body()` on a bounded body, then `watch_client_disconnect(request.receive)`; correct password with the client gone returns 400 and keeps the unit; never `request.is_disconnected()` |
| `triggarr/web/rate_limit.py` `AttemptLimiter._append` | utility | itself | Only if row R4c is `reproduced`: drop fully expired records first, otherwise the least-loaded record (ties: oldest first attempt) |
| `94-OWNER-DECISIONS.md` | planning record | none | Three owner decisions of 2026-12-01 (OD-1 scheme not compared, OD-2 detection-only forwarded-header read, OD-3 required browser job with the D-06 fallback) and the `D05_` lines for escalated items |
