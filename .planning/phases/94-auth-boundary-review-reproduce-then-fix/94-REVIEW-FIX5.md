---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-06T23:52:15Z
depth: standard
review_range: 59d777e4ebe2da7c105c26e0806c7889ce20bb3a..222d18fc504f8f125c24d6c608f766f0be0a9bd8
files_reviewed: 7
files_reviewed_list:
  - triggarr/web/credential_basis.py
  - triggarr/web/middleware.py
  - triggarr/web/routes.py
  - tests/test_stale_credentials_under_lock.py
  - tests/browser_boundary/engines.py
  - tests/browser_boundary/run_engines.py
  - tests/test_browser_boundary_runner.py
findings:
  critical: 0
  warning: 1
  info: 4
  total: 5
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 5)

**Reviewed:** 2026-12-06T23:52:15Z
**Depth:** standard
**Files Reviewed:** 7
**Range:** `59d777e4ebe2da7c105c26e0806c7889ce20bb3a..222d18fc504f8f125c24d6c608f766f0be0a9bd8` (2c1e0933 Greptile 4764909822 P1; 222d18fc Greptile 4764909830 P2)
**Status:** issues_found (one WARNING, four Info)

## Summary

Both fixes do what they claim. Fix 1 (2c1e0933): every non-exempt path through the middleware that calls `call_next` records a basis. The `still_current` comparisons match what the middleware would accept now, for every kind. The new tests reproduce the race: with `still_current` forced to `True` through a pytest plugin, 6 of the 10 new tests fail, and with the fix in place all pass. Fix 2 (222d18fc): `check_junit` now requires each expected name to pass in each requested engine. The AST pin matches the 7 module-level tests. Dropping `PYTEST_ADDOPTS` is correct, and the name check would catch a deselection anyway.

There is one WARNING. The same "revoked credential queued on `search_lock`" race still reaches `save_settings`, which can point an instance at a new host while keeping its stored Radarr/Sonarr API key. That effect outlasts the revocation, which is exactly the harm the fix's own docstring describes. The Info items cover the 401 user experience, test-coverage gaps, return annotations, and the scope of the AST pin.

`uv run pytest tests/test_stale_credentials_under_lock.py tests/test_browser_boundary_runner.py tests/test_auth_routes.py tests/test_audit_lock_coverage.py -q`: 106 passed. `uv run ruff check triggarr/ tests/`: clean. `verify conventions --check`: no findings.

## Narrative Findings (AI reviewer)

### Fix 1: credential basis

**Every admitting path records a basis** (`middleware.py:268-330, 422`):
- Exempt paths (`/health`, `/static`, `/login`, `/setup`, `/reset`) call `call_next` without a record. None of their routes calls `still_current`. `setup_post` and `reset_confirm_post` have their own checks under the lock: `needs_setup` for setup, and the token compared under the lock for reset.
- Step 1 (`needs_setup`) and step 7 (fallback) never call `call_next`.
- Steps 2, 3, 4 and 5 (disabled, external, session, api_key) each record a basis right before `call_next`.
- Step 6 (Basic) records `"basic"` with the verified snapshot right before `call_next`, after `same_basic_credentials(auth, current)` has passed. The snapshot and the live config therefore agree on username and hash at that point.

No path is missing a record. A missing record fails closed with a 401.

**Request state reaches the handler.** Starlette 1.10 `Request.state` is backed by `scope["state"]`. `BaseHTTPMiddleware.call_next` passes the same scope through, so the handler's `Request` sees the record. This was confirmed empirically: the non-rotating tests return 200.

**`still_current`, kind by kind** (`credential_basis.py:61-80`), compared with the middleware's admission order:
- `needs_setup` is checked first. This mirrors middleware step 1, which comes before everything else.
- `disabled` → `current.is_disabled`. `save_security` cannot set Disabled, so this case only matters if the config is reloaded from disk.
- `external` → `current.method == "External"`. A switch to Forms or Basic while the request waits refuses it. Correct.
- `session` → refused if the method is now Disabled or External, otherwise the session secret is compared. The middleware accepts a session cookie in both Forms and Basic mode, so a switch between Forms and Basic correctly does not refuse a session request. `change_password` and `reset_confirm_post` both rotate `session_secret`, so a session request queued behind either is refused.
- `api_key` → the snapshot key is compared with the live key, and an empty live key is refused. This matches step 5, which accepts a key in any non-External, non-Disabled method.
- `basic` → `same_basic_credentials`, which requires `method == "Basic"` plus the same username and hash. This matches step 6, which only checks Basic in Basic mode. An unrelated API-key rotation does not refuse a Basic request, and a test pins this.

**Timing safety.** `_same_secret` and the username comparison use `secrets.compare_digest` on bytes, which avoids the TypeError on non-ASCII text. These comparisons are between two values the server holds, not attacker input, so timing safety is defence in depth here.

**No secret leaks.** `refused()` logs fixed text plus `basis` and `client_ip`. The response body is fixed text. In `regenerate_api_key_endpoint`, `new_key` is generated before the lock but only rendered after the check passes. A refused response never contains it, and the test checks `current_key not in resp.text`. `CredentialBasis` keeps an `AuthConfig` on `request.state`, and its repr masks the `SecretStr` fields. In the Basic path, after a refusal the middleware sees `same_basic_credentials(auth, latest)` is False and returns without setting a cookie, which the test also checks.

**Atomicity.** The check runs after the lock is acquired and the write happens under the same lock, so the check and the write cannot be split by another change.

**The tests reproduce the race.** The test holds `search_lock`, so the only possible waiter on `lock._waiters` is the route. `_queued_on_lock` therefore proves the request was admitted and is parked in the handler. It depends on a private attribute (CPython 3.11-3.13 `asyncio.Lock._waiters`). If that attribute were renamed, the test would time out (fail) rather than pass vacuously.

### Fix 2: browser-boundary evidence

- `check_junit` (`run_engines.py:89-98`) builds a set of passing `name` values and requires `f"{name}[{engine}]"` for every expected name in every requested engine. Any skip, failure or error anywhere is still a problem. Cases from unrequested engines neither help nor hurt. If pytest-playwright's parameter id format changed (for example `[chromium-x]`), the gate would fail closed.
- The AST pin (`test_browser_boundary_runner.py:79-88`) compares the sorted module-level `test_` functions of `test_browser_boundary.py` with `EXPECTED_TESTS` and checks for duplicates. The suite has 7 module-level tests and they match.
- Dropping `PYTEST_ADDOPTS` is redundant now that names are checked, but harmless. It also stops an inherited `-x`, `--lf` or `-k` from shaping the run.

## Warnings

### WR-01: `save_settings` still runs for a credential revoked while it waited on `search_lock`, and it can redirect a stored arr API key

**File:** `triggarr/web/routes.py:784-800` (lock acquired at 799), `triggarr/web/routes.py:755-758` (key preserved when the field is blank)
**Issue:** The fix's own docstring (`credential_basis.py:1-14`) states the harm: a request admitted just before a password change or reset runs after it, and "what it does there ... outlives the revocation." `save_settings` has the same shape. It parses the form before the lock, waits on `search_lock` (which `change_password` and `reset_confirm_post` hold), then writes config without checking `still_current`. A request admitted with an old session cookie, API key or Basic password can, after the owner rotated credentials, change an instance's `url` and leave `api_key` blank. `_settings_from_form` then keeps the stored Radarr/Sonarr key (`submitted_key = current_cfg.api_key`), and every later scheduled search sends that key to the new host. That is lasting exfiltration of a secret by a revoked credential, which is the same class of harm as the API-key regeneration this fix closes. `add_instance` (line 1064) can also add an instance after revocation, though it cannot exfiltrate an existing key. The window is narrow: the attacker must be admitted while the owner's rotation holds the lock. It is the same window Greptile rated P1 for regenerate.
**Fix:** Apply the same guard in every handler that persists config under `search_lock` for an authenticated caller, at minimum `save_settings`. Consider `add_instance` and `remove_instance` too, for consistency:
```python
async with request.app.state.search_lock:
    if not credential_basis.still_current(request):
        return credential_basis.refused(request)
    current_settings = request.app.state.settings
```
Extend `tests/test_stale_credentials_under_lock.py` with a `save_settings` case that rotates while the request is queued and asserts that the instance URL is unchanged and no TOML was written. Alternatively, record an owner ruling that only credential-issuing routes are in scope (see SA-01).

## Info

### IN-01: The 401 from `refused()` is a dead end in the browser

**File:** `triggarr/web/credential_basis.py:83-97`, `triggarr/templates/settings.html:348-353`, `triggarr/templates/settings.html:131`
**Issue:** The API-key regeneration is sent with `htmx.ajax`, and htmx 2 does not swap on a 4xx response by default. On a refusal the confirm panel stays open, nothing changes, and no message appears. The security form is a plain POST, so the user sees a bare text page with no link to `/login`. The middleware's unauthenticated browser path redirects to `/login?next=...` instead. If the request was admitted by a session cookie while the method is Basic, the response carries no `WWW-Authenticate` challenge, so the browser does not prompt. None of this is a security problem, and the htmx behaviour matches the existing 401 handling noted at `settings.html:376`.
**Fix:** For browser requests (`text/html` in Accept), answer with a 303 to `{root_path}/login?next=/settings`, and send an `HX-Redirect` header for htmx requests. Optionally send the Basic challenge whenever `current.method == "Basic"`, not only when the basis kind is `basic`.

### IN-02: The race tests cover only three of the five basis kinds and none of the method changes

**File:** `tests/test_stale_credentials_under_lock.py:67-139`
**Issue:** The tests cover session, api_key and Basic rotation. Nothing tests the `disabled` or `external` basis, a method change while the request is queued (for example a session request while another request switches to External, which must refuse), `needs_setup`, or the fail-closed branch with no recorded basis (route reached without the middleware). There is no positive (200) case for `save_security` under the lock either. Separately, `_send_while_locked` takes a `method` argument it never uses. If `_queued_on_lock` times out, the created task is never awaited or cancelled before the client closes.
**Fix:** Add parametrized cases for External→Forms and Forms→External changes while queued, a direct `still_current` unit test with a bare `Request` (no basis → False), and a non-rotating `save_security` case. Remove the unused `method` parameter, and cancel the task in the `finally` block when the wait fails.

### IN-03: Return annotations no longer match what the two routes return

**File:** `triggarr/web/routes.py:2297` (`-> RedirectResponse`), `triggarr/web/routes.py:2330` (`-> HTMLResponse`)
**Issue:** Both handlers can now return the `PlainTextResponse` from `credential_basis.refused`. FastAPI accepts this at runtime, but the annotations are now wrong for readers and type checkers. Other routes in this file declare unions with `response_model=None`, for example `setup_post`.
**Fix:** Change them to `-> RedirectResponse | Response` and `-> HTMLResponse | Response`, with `response_model=None` on the decorators, as the existing routes do.

### IN-04: The AST pin and the junit name check have narrow scope

**File:** `tests/test_browser_boundary_runner.py:79-88`, `tests/browser_boundary/run_engines.py:89-98`
**Issue:** The pin only reads module-level functions in `test_browser_boundary.py`. A test inside a `class Test...`, or in a new `tests/browser_boundary/test_*.py` file, would run but would not be added to `EXPECTED_TESTS`. If such a test were silently deselected (for example by a conftest hook), it would not be caught. `check_junit` matches on `name` only, ignoring `classname`, so a test with the same name in another module could satisfy an expected entry. The risk is low today: any skip or failure is still a problem, and there is only one test module.
**Fix:** Have the pin collect from every `test_*.py` under `tests/browser_boundary` (including class methods), or run `pytest --collect-only -q` in the pin test. Optionally key the junit set on `(classname, name)`.

## Set aside (needs ruling)

### SA-01: A password change or reset does not revoke the API key, so the window this fix closes is narrower than the simpler path

**Where:** `triggarr/web/routes.py:2254-2260` (`change_password`), `triggarr/web/routes.py:2664-2670` (`reset_confirm_post`)
**Why excluded:** This is a product and threat-model decision about what a password change revokes, not a defect in the fix under review.
**Effect if left as is:** An attacker holding a stolen session cookie can regenerate the API key (`POST /settings/api-key/regenerate`) at any time before the owner changes the password. The new key survives the password change and the reset, because neither rotates `api_key`. That gives lasting access with no race needed. The fix correctly closes the queued-on-lock variant, but an owner who changes the password "because a session may be compromised" (the code comment at line 2250) still has to regenerate the API key by hand to evict the attacker. The same reasoning bears on WR-01's scope.
**Needs:** Owner ruling. Options: rotate the API key on password change and reset (this breaks automation clients, which would need the new key), show a prompt after a password change suggesting a key regeneration, or accept and document it.

---

_Reviewed: 2026-12-06T23:52:15Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** fixed in `5d15e213`. `save_settings` re-checks the admitting credential under `search_lock` and answers 401. A parametrized regression in `tests/test_stale_credentials_under_lock.py` covers it: without the fix, a stale request reaches the settings write. `test_web` fixtures now stand in a signed-in session.
- **IN-01 to IN-04:** backlogged in `.planning/backlog/MAINTENANCE.md` under the owner's Phase 94 stopping rule (only blocker and warning findings are fixed in-phase).
- **SA-01:** owner decision 2026-12-06: backlog, decide later. The backlog entry lists the three options.
