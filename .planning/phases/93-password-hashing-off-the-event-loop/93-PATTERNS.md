# Phase 93: Password Hashing Off the Event Loop - Pattern Map

**Mapped:** 2026-11-30
**Files analyzed:** 8 (2 new, 6 modified)
**Analogs found:** 8 / 8 (the offload wrapper has no in-repo thread-offload analog; its pattern comes from RESEARCH.md Pattern 1, probed)

Line numbers are from the working tree at mapping time. The `routes.py` limiter block is at 2017-2062 and `login_post` at 2066-2124. Re-grep before editing, because earlier edits shift lines.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `triggarr/auth.py` (add `hash_password_async`, `verify_password_async`, `_run_bounded`, limiter registry) | utility / service | request-response (CPU offload) | same file's sync `hash_password`/`verify_password` (wrapped, unchanged); RESEARCH Pattern 1 for the offload body | role-match (no thread-offload analog in repo) |
| `triggarr/web/routes.py` limiter block (add `_reserve_attempt`, `_release_attempt`; extend `_reset_rate_limiter`) | utility (in-memory state) | request-response | `_check_rate_limit` / `_record_failure` / `_reset_rate_limiter` (routes.py 2017-2062) | exact |
| `triggarr/web/routes.py` `login_post` | route/controller | request-response | itself (routes.py 2066-2124) | exact |
| `triggarr/web/routes.py` setup (~1928), change (~2186, ~2196), reset (~2597) | route/controller | request-response (inside `search_lock`) | themselves: swap sync call for `await ..._async` | exact |
| `triggarr/web/middleware.py` `_handle_basic_auth` (~193) | middleware | request-response | itself | exact |
| `pyproject.toml` (+ `uv.lock`) | config | n/a | existing `dependencies` list (line 10) | exact |
| `tests/test_auth_hashing_async.py` (NEW) | test | async integration / unit | `tests/test_web.py` ASGITransport tests (~1610-1635); `tests/test_auth_routes.py` `_make_route_app` (lines 59-110) and rate-limit unit class (~1066) | role-match |
| `tests/conftest.py` (only if new limiter state is not cleared by `_reset_rate_limiter`) | test config | n/a | `_reset_rate_limit_state` autouse fixture (conftest 31-36) | exact |

## Pattern Assignments

### `triggarr/auth.py` async wrappers (utility, request-response)

**Analog:** the sync core in the same file. It stays byte-for-byte unchanged (HASH-02).

**Existing module header** (lines 1-10), to extend with `asyncio`, `os`, `weakref` and anyio imports in the ruff `I` sorted order:
```python
from __future__ import annotations

import secrets

import bcrypt
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner
```

**Sync core to wrap** (lines 13-49). Semantics to preserve:
- `hash_password` raises `ValueError` for more than 72 bytes.
- `verify_password` returns `False` for more than 72 bytes, a malformed hash, or `TypeError`.
```python
def hash_password(plaintext: str) -> str:
    raw = plaintext.encode()
    if len(raw) > 72:
        msg = "Password must be 72 bytes or fewer"
        raise ValueError(msg)
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode()

def verify_password(plaintext: str, hashed: str) -> bool:
    raw = plaintext.encode()
    if len(raw) > 72:
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode())
    except (ValueError, TypeError):
        return False
```

**Offload pattern to copy** (RESEARCH.md Pattern 1, lines 92-117, probed against anyio 4.15.1). Key points:
- The slot is held by an inner task and released in its done-callback, not in the request task.
- The request awaits the inner task through `asyncio.shield`.
- Do not use `abandon_on_cancel=True`.
- Do not call `run_sync(..., limiter=L)` directly. Native `Task.cancel()` frees that slot early.
- Pass only `str`/`bool` through the thread. No logging and no `SecretStr` inside the worker.
```python
_limiters: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, CapacityLimiter]" = weakref.WeakKeyDictionary()
def _get_limiter() -> CapacityLimiter: ...   # per running loop, size max(1, min(2, os.cpu_count() or 1)), read lazily
async def _run_bounded(fn, *args):
    lim, token = _get_limiter(), object()
    await lim.acquire_on_behalf_of(token)        # cancellable queue wait
    try:
        inner = asyncio.ensure_future(to_thread.run_sync(fn, *args))
    except BaseException:
        lim.release_on_behalf_of(token); raise
    def _done(t):
        lim.release_on_behalf_of(token)
        if not t.cancelled():
            t.exception()                        # mark retrieved
    inner.add_done_callback(_done)
    return await asyncio.shield(inner)
```
`hash_password_async(plaintext)` is `await _run_bounded(hash_password, plaintext)`, and `verify_password_async` follows the same shape. Optional: `verify_password_async` returns `False` before queueing when the password is more than 72 bytes (RESEARCH open question 1).

**Docstring style:** Google style with Args/Returns/Raises, as above.

---

### `triggarr/web/routes.py` limiter helpers (utility, request-response)

**Analog:** the existing helpers (lines 2017-2062). Keep `_check_rate_limit`, `_record_failure` and `_reset_rate_limiter` with unchanged signatures. `tests/conftest.py:12` imports `_reset_rate_limiter`, and the unit tests in `tests/test_auth_routes.py` (~1066) call `_check_rate_limit` and `_record_failure` directly.

**State and constants** (lines 2017-2020, 2025):
```python
_login_failures: dict[str, list[float]] = {}
_MAX_TRACKED_IPS = 10_000
_MAX_ATTEMPTS = 10
_WINDOW_SECONDS = 300
```

**Check logic to reuse inside `_reserve_attempt`.** It already counts all entries and rounds `Retry-After` up from the earliest entry, which satisfies D-04/D-05 with no change:
```python
now = time.monotonic()
raw = _login_failures.get(ip)
if raw is None:
    return (False, 0)
timestamps = [t for t in raw if now - t < _WINDOW_SECONDS]
if timestamps:
    _login_failures[ip] = timestamps
else:
    del _login_failures[ip]
    return (False, 0)
if len(timestamps) >= _MAX_ATTEMPTS:
    oldest = min(timestamps)
    retry_after = int(_WINDOW_SECONDS - (now - oldest)) + 1
    return (True, retry_after)
return (False, 0)
```

**Append and eviction logic to reuse** (`_record_failure`, lines 2048-2059):
```python
now = time.monotonic()
if ip not in _login_failures:
    if len(_login_failures) >= _MAX_TRACKED_IPS:
        oldest_ip = min(_login_failures, key=lambda k: _login_failures[k][0] if _login_failures[k] else float("inf"))
        del _login_failures[oldest_ip]
    _login_failures[ip] = []
_login_failures[ip].append(now)
```

**New helpers (RESEARCH Pattern 2):**
- `_reserve_attempt(ip) -> tuple[token | None, int]` is one synchronous block with no `await`. It runs the check; if limited it returns `(None, retry_after)`. Otherwise it appends `now` and returns a token such as `(ip, now)`.
- `_release_attempt(token)` removes one matching timestamp from `_login_failures[ip]`. It tolerates a missing key (eviction, pruning) and deletes empty lists.
- Phase 94 reuse (RLIM-02): the Basic-auth middleware needs a separate counter. Either parameterize with the dict, or wrap in a small `AttemptLimiter` class with a `_login_limiter` instance that the module-level helpers delegate to. `_reset_rate_limiter` must still clear everything, and `_login_failures` should stay importable.

**Reset helper** (lines 2062-2064). Extend it only if new state is added:
```python
def _reset_rate_limiter() -> None:
    """Clear all rate limit state. Used by test fixtures."""
    _login_failures.clear()
```

---

### `triggarr/web/routes.py` `login_post` (route, request-response)

**Analog:** itself (lines 2066-2124). Changes are limited to the following.

1. Replace the check (lines 2087-2088) with a reserve. The 429 branch (lines 2089-2104) stays verbatim (D-06), including the wording, `Retry-After` header and template:
```python
client_ip = request.client.host if request.client else "unknown"
is_limited, retry_after = _check_rate_limit(client_ip)
if is_limited:
    minutes = (retry_after + 59) // 60  # round up to nearest minute
    resp = templates.TemplateResponse(... status_code=429)
    resp.headers["Retry-After"] = str(retry_after)
    return resp
```
2. Make the verify call async in the same short-circuit chain (lines 2107-2112):
```python
if (
    username
    and password
    and secrets.compare_digest(username, auth.username)
    and await verify_password_async(password, auth.password_hash.get_secret_value())
):
```
3. On success, call `_release_attempt(token)` before building the cookie response.
4. Remove the trailing `_record_failure(client_ip)` (line ~2129). The reservation already counts as the failure. Keep the `logger.warning("Login failed: invalid credentials")` line.
5. Never release the reservation on exception or cancel paths, or a disconnect would give a free guess.

---

### `triggarr/web/routes.py` setup / change / reset (route, request-response, under `search_lock`)

**Analog:** the existing sync call sites. These are mechanical swaps. Do not change lock scope, and do not move the hash outside `search_lock`.

| Site | Current | New |
|------|---------|-----|
| setup ~1928 | `password_hash = hash_password(password)` | `password_hash = await hash_password_async(password)` |
| change verify ~2186 | `if not verify_password(current_password, current_settings.auth.password_hash.get_secret_value()):` | `if not await verify_password_async(...)` |
| change hash ~2196 | `new_hash = hash_password(new_password)` (inside `try`, `except ValueError`) | `new_hash = await hash_password_async(new_password)` (handler unchanged, `ValueError` propagates through the shield) |
| reset ~2597 | `new_hash = hash_password(new_password)` | `new_hash = await hash_password_async(new_password)` |

**Imports** (lines 36-45): replace `hash_password` and `verify_password` with the `_async` names, keeping the alphabetical order ruff `I` requires:
```python
from triggarr.auth import (
    COOKIE_MAX_AGE,
    generate_api_key,
    generate_reset_token,
    generate_session_secret,
    hash_password,
    sign_session,
    validate_session,
    verify_password,
)
```
ruff F401 flags any leftover unused import.

---

### `triggarr/web/middleware.py` `_handle_basic_auth` (middleware, request-response)

**Analog:** itself (lines 193-196). Import line 15:
```python
from triggarr.auth import COOKIE_MAX_AGE, sign_session, validate_session, verify_password
```
Call site:
```python
if secrets.compare_digest(username, auth.username) and verify_password(
    password, auth.password_hash.get_secret_value()
):
```
Change to `and await verify_password_async(`. Stay inside the existing `try ... except (ValueError, UnicodeDecodeError)` and keep `BaseHTTPMiddleware`. No limiter in this phase (Phase 94). The enclosing function must already be `async` (it awaits `call_next`).

---

### `pyproject.toml` (config)

**Analog:** the `dependencies` list starting at line 10:
```toml
dependencies = [
    "pydantic-settings[toml]",
    "httpx",
    "loguru",
```
Add `"anyio>=4.5"` (RESEARCH A1 says the floor is flexible, and `>=4.15` is acceptable). Run `uv lock`. Only the project metadata in `uv.lock` should change, with anyio staying at 4.15.1.

---

### `tests/test_auth_hashing_async.py` (NEW; test, async integration/unit)

**Analogs:**
- Single-loop client pattern, from `tests/test_web.py` (imports at lines 9-24, usage ~1610-1635):
```python
import httpx
from httpx import ASGITransport
...
async with httpx.AsyncClient(transport=ASGITransport(app=multi_instance_app), base_url="http://test") as ac:
    task = asyncio.create_task(ac.post(...))
    for _ in range(200):
        if len(getattr(lock, "_waiters", None) or ()) == 2:
            break
        await asyncio.sleep(0)
```
This is also the precedent for deterministic gating with `asyncio.sleep(0)` polling instead of wall-clock thresholds.
- App builder, from `tests/test_auth_routes.py` lines 59-110. Import or copy `_make_route_app`, `_configured_auth`, `_TEST_PASSWORD` and `_TEST_PASSWORD_HASH`. `_make_route_app` returns a FastAPI app with `AuthMiddleware`, `router`, static mount, `app.state.settings` and `app.state.search_lock = asyncio.Lock()`:
```python
_TEST_PASSWORD = "testpass123"
_TEST_PASSWORD_HASH = hash_password(_TEST_PASSWORD)   # sync hash at import
def _configured_auth(method="Forms", username="admin", password_hash=_TEST_PASSWORD_HASH, ...): ...
def _make_route_app(auth_config=None, config_path=None) -> FastAPI: ...
```
  `tests/test_auth_routes.py` also has an autouse fixture `_reset_auth_state` that saves and restores `auth_state`. Replicate it if the new tests touch `auth_state`.
- Rate-limit unit tests, `tests/test_auth_routes.py` ~1066-1110: the style for direct `_record_failure` / `_check_rate_limit` assertions (`assert is_limited is False`). Copy this for the reserve/release unit tests.

**Test shapes from RESEARCH (use these, not wall-clock thresholds):**
- Gate-event responsiveness: patch `triggarr.auth.verify_password` with a function that blocks on a `threading.Event`, hit `/health` through `AsyncClient` on the same loop, then set the gate. It must go red on the pre-change handlers, failing by its 2-3 s timeout.
- Real cost-12 heartbeat: a `while not done: await asyncio.sleep(0.001)` loop, asserting `max_gap < 0.5 * hash_duration`.
- Cap and cancel: assert `limiter.borrowed_tokens` stays at the cap after `task.cancel()` until the worker event is set, then drops to 0. Patch `os.cpu_count` to 1 for the single-core case. Call `_reset_hash_limiters()` or similar only in tests that patch it.
- Burst: `ASGITransport(app, client=("9.9.9.9", 123))`, 30 concurrent wrong-password POSTs, a counting patch on the sync verify, then assert count <= 10 and 429s >= 20. Also cover 9 failures, a success, then a failure (not refused), and a disconnect counted as a failure.
- Basic/setup/change/reset responsiveness: one gate test per path.

**Red evidence (D-07):** Plan A commits tests only and records the failing run. Plan B implements and records the green run. No worktree commits (project rule).

---

### `tests/conftest.py` (test config)

**Analog:** itself (lines 12, 31-36). Add nothing unless new limiter state lives outside `_login_failures`. In that case extend `_reset_rate_limiter()`, which conftest already calls around every test:
```python
from triggarr.web.routes import _reset_rate_limiter

@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    """Reset rate limiter state before each test to prevent order dependency."""
    _reset_rate_limiter()
    yield
    _reset_rate_limiter()
```
Per-loop hash limiters sit in a `WeakKeyDictionary`, so they need no conftest reset.

---

## Shared Patterns

### Logging and secrets
**Source:** `routes.py` `login_post` (lines ~2121-2130) and the project rules in CLAUDE.md.
**Apply to:** every changed call site.
- Use Loguru only. Never log passwords or hashes.
- Call `.get_secret_value()` at the call site (as in `auth.password_hash.get_secret_value()`) and pass plain `str` into the async wrappers.
- Keep the existing `logger.info("Login successful")` and `logger.warning("Login failed: invalid credentials")` lines.

### Error handling
**Source:** `triggarr/auth.py` lines 22-49 and the existing `except ValueError` at the change-password site (~2196).
**Apply to:** the wrappers.
- Exceptions propagate unchanged through anyio and `asyncio.shield`.
- Do not swallow them in the wrapper.
- The done-callback must retrieve the inner task exception to avoid "never retrieved" noise.

### Lock scope
**Source:** the existing `search_lock` blocks around change (~2186-2196) and reset (~2597).
**Apply to:** the change and reset call-site swaps. Do not alter the scope or the re-check (WR-01 comment).

### Single-worker state
**Source:** the comment at `routes.py` ~2014-2016 ("Thread safety: safe under single-worker asyncio").
**Apply to:** the reserve helper. It must contain no `await` between the check and the append.

## Conventions

The derivation tool targets JS-style conventions and misclassifies Python snake_case modules (it reported `camel` for `snake_case.py` file names and is not meaningful for Python identifiers). Use the project's stated and observed conventions instead.

| Axis | Dominant | Share | Entropy | Status |
|------|----------|-------|---------|--------|
| File-name casing (tool, `--scope triggarr`) | "camel" (tool misreads Python) | 77% | 0.61 | named contract per tool; effective convention is snake_case (`test_auth_routes.py`, `log_buffer.py`) |
| Identifier casing (tool) | none | 43% | 0.78 | contested hotspot per tool; effective: snake_case functions, PascalCase classes, UPPER constants, `_leading_underscore` module-private helpers |
| Export style | n/a (no JS/TS data) | - | - | insufficient-data |
| Import style | absolute `triggarr.*` imports, explicit (no wildcard) | 100% (28/28) | 0 | named contract |

**Contested hotspots (author's choice):** the CJS<->SDK dual resolver (`bin/lib/**` is CJS `module.exports`/`require`; `sdk/src/**` is ESM `export`/`import`) is the prototype intentional-contested split. Each half is internally consistent per directory and contested only repo-wide. It does not occur in this Python phase. Match the local style of `triggarr/auth.py`, `triggarr/web/routes.py` and `tests/test_auth_*.py`:
- `from __future__ import annotations`
- absolute imports
- Google-style docstrings
- ruff E, F, I, UP, B, SIM at line length 120

## No Analog Found

| File / piece | Role | Data Flow | Reason |
|--------------|------|-----------|--------|
| Thread offload with a per-loop `CapacityLimiter` and shielded inner task (in `triggarr/auth.py`) | utility | CPU offload | The repo has no `anyio.to_thread` use. The nearest, `run_in_executor(None, _atomic_toml_write)` (CONTEXT "Established Patterns"), is the shared default executor, which must NOT be reused. Use RESEARCH.md Pattern 1. |
| Gate-event / heartbeat / cap tests | test | event-driven | No existing thread-gating tests. Use the RESEARCH.md "Code Examples" sections plus the `tests/test_web.py` async-client style above. |

## Metadata

**Analog search scope:** `triggarr/auth.py`, `triggarr/web/routes.py`, `triggarr/web/middleware.py`, `tests/conftest.py`, `tests/test_auth_routes.py`, `tests/test_web.py`, `pyproject.toml`
**Files scanned:** about 8 read in whole or in part, plus grep of the call sites
**Pattern extraction date:** 2026-11-30
