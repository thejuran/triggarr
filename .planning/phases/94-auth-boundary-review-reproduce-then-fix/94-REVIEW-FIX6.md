---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-07T00:21:48Z
depth: standard
review_range: 222d18fc504f8f125c24d6c608f766f0be0a9bd8..5d15e2137ebeec678e83153d7a75fe2655d3d287
fix5_wr01_resolved: true
files_reviewed: 3
files_reviewed_list:
  - triggarr/web/routes.py
  - tests/test_stale_credentials_under_lock.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 1
  info: 3
  total: 4
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 6)

**Reviewed:** 2026-12-07T00:21:48Z
**Depth:** standard
**Files Reviewed:** 3
**Range:** `222d18fc504f8f125c24d6c608f766f0be0a9bd8..5d15e2137ebeec678e83153d7a75fe2655d3d287` (5d15e213, 94 FIX5 WR-01)
**Status:** issues_found (one WARNING, three Info)

## Summary

The production change resolves FIX5 WR-01. `save_settings` checks `credential_basis.still_current` as the first statement inside `async with search_lock`. That is before `request.app.state.settings` is read, before the instance-list token is compared, before `_settings_from_form` runs, and before the TOML write, the state swap, `_sync_auth_state` and the scheduler and client updates. Before the lock, the route only parses the form and reads `config_path`, `state_path` and `scheduler`; none of those is settings. The route returns `credential_basis.refused(request)`, the same 401 used by the other two guarded routes. There is no other behaviour change in `routes.py`.

I ran a correctly shaped reproduction from the scratchpad: an existing `radarr` instance named `main`, the real `radarr__main__url` form keys, a blank key field, a valid instance-list token, and the session credential rotated while the request is queued. With `still_current` forced to `True`, the request returns 303, the instance URL becomes `http://attacker.example:7878`, and the saved key is kept. That is exactly the harm WR-01 described. With 5d15e213 in place, the same request returns 401 and the instance is unchanged. **WR-01 is resolved.**

The regression test that was committed does not reproduce that harm (WR-01 below). Its form keys use dots, which `_settings_from_form` never parses, and the app has no instances, so it never repoints anything. With the check disabled the test still fails, but only because of an `AttributeError` (`triggarr_state`) after the TOML write. Its `radarr == before.radarr` assertion compares `{}` with `{}`.

The `test_web` fixture change is sound:
- **Shared request state.** `_SignedInSession` builds `Request(scope)`, and `Request.state` is backed by `scope["state"]`, which the route's `Request` shares. `scope["app"]` is set by Starlette before the middleware stack runs.
- **No hidden refusals.** I ran `tests/test_web.py` with `credential_basis.refused` patched to raise. All 226 tests passed, so no test_web test reaches a refusal and none passes vacuously because of a 401.
- **No auth-dependent assertions.** test_web has no assertions about logout or login links, setup or reset flows, or 401 responses. The earlier default (`AuthConfig()`, which needs setup) was unrealistic for these routes anyway: in production the middleware would redirect every request to `/setup`.
- **Middleware order.** The Passthrough test adds three `BaseHTTPMiddleware` layers outside the pure-ASGI stand-in, so the cancellation path it pins is unchanged.

Commands run:
- `uv run pytest tests/test_web.py tests/test_stale_credentials_under_lock.py -q`: 239 passed.
- `uv run pytest tests/ -q -x`: 4674 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.

## Narrative Findings (AI reviewer)

### Is WR-01 resolved?

Yes. The check is at `triggarr/web/routes.py:803-804`, inside the lock acquired at 799 and ahead of every settings read and write. The comparison is atomic with the write because both happen under the same lock. The response leaks nothing: fixed text, plus a log line with the basis kind and client IP. A refused save makes no `setup_logging` or `_sync_auth_state` call, so it has no global side effects.

### Does the new test reproduce the race?

Partly. The race mechanics are real: the request is admitted, queued on `search_lock` and the credential is rotated, and the test carries a valid instance-list token for the empty instance list. The test does not exercise the harm itself (see WR-01 below).

### Does the test_web fixture hide real behaviour?

No, for the reasons given in the Summary.

## Warnings

### WR-01: The new `save_settings` regression test never repoints an instance, so it does not pin the harm it names

**File:** `tests/test_stale_credentials_under_lock.py:144-159`
**Issue:** The test is named and documented as "a revoked credential must not repoint an instance and keep its saved API key." Its form uses `"radarr.main.url"` and `"radarr.main.api_key"`. `_settings_from_form` (`routes.py:724-729`) only parses `{app}__{instance}__{field}` keys, so these fields are ignored. The app also has no instances (`_make_route_app` builds `radarr={}`). As a result:
- `assert app.state.settings.radarr == before.radarr` compares `{}` with `{}`, so it holds with or without the fix.
- Without the fix, the test fails only because the route raises `AttributeError: 'State' object has no attribute 'triggarr_state'` at `routes.py:909`. That is after the TOML write and the settings swap, and it comes from the incomplete app fixture, not from the assertions.

The test still turns red if the check is removed, through the crash and through the `triggarr.toml` existence check. But no assertion in it would catch a regression that let the URL change while skipping the TOML write, or one that reordered the check after `_settings_from_form`. The dispositions in FIX5 also overstate the test ("without the fix, a stale request reaches the settings write" is true, but it never reaches a repoint).
**Fix:** Seed an instance and use the real form keys. Give the app the state `save_settings` reads after the write, so a regression fails on an assertion rather than a crash. I verified this shape in the scratchpad: it returns 303 with the URL repointed when the check is disabled, and 401 with the URL unchanged with the fix in place.
```python
app = _app(tmp_path, auth_method)
app.state.state_path = tmp_path / "state.json"
app.state.scheduler = None
app.state.settings = app.state.settings.model_copy(update={"radarr": {
    "main": InstanceConfig(url="http://radarr:7878", api_key="k" * 32, enabled=False, id="a" * 32)}})
app.state.triggarr_state = {"radarr": {}, "sonarr": {}, "lidarr": {}, "search_log": []}
app.state.radarr_clients, app.state.sonarr_clients, app.state.lidarr_clients = {}, {}, {}
app.state.tag_cache = {}
before = app.state.settings
form = {
    routes.INSTANCE_LIST_FIELD: routes._instance_list_token(before),
    "radarr__main__url": "http://attacker.example:7878",
    "radarr__main__api_key": "",
}
...
assert resp.status_code == 401
assert app.state.settings.radarr["main"].url == "http://radarr:7878"
assert not (tmp_path / "triggarr.toml").exists()
```

## Info

### IN-01: `remove_instance` still runs for a credential revoked while it was queued

**File:** `triggarr/web/routes.py:1234-1253` (`remove_instance`), `triggarr/web/routes.py:1044-1069` (`add_instance`)
**Issue:** FIX5 WR-01 suggested considering `add_instance` and `remove_instance` for consistency. Neither got the check. `add_instance` creates an instance with default settings and cannot send an existing key anywhere. `remove_instance` lets a revoked credential delete an instance's configuration after the owner rotated credentials. That damage is visible and recoverable, and it does not exfiltrate a secret, so it is not the WR-01 harm. It is still inconsistent with the stated rule that a revoked credential must not act once it holds the lock.
**Fix:** Add the same two-line guard as the first statement under the lock in both handlers, or record the narrower scope with the owner alongside FIX5 SA-01.

### IN-02: The `save_settings` return annotation no longer matches what the route returns

**File:** `triggarr/web/routes.py:785`
**Issue:** `-> RedirectResponse`, but the route can now return the `PlainTextResponse` from `refused()`. This is the same issue as FIX5 IN-03, which is backlogged, and now covers a third route.
**Fix:** Fold it into the backlogged IN-03 entry: `-> RedirectResponse | Response` with `response_model=None`.

### IN-03: An unrelated blank line was added inside a test function

**File:** `tests/test_web.py:2456`
**Issue:** 5d15e213 inserts an empty line between the docstring and the import in `test_remove_instance_cancelled_through_middleware_stack_still_closes_client`. It changes no behaviour, but it is noise in a fix commit.
**Fix:** Drop it the next time this file is touched.

## Set aside (needs ruling)

None. FIX5 SA-01 (a password change does not revoke the API key) still stands, and the owner deferred it on 2026-12-06. IN-01 above bears on the same scope question.

---

_Reviewed: 2026-12-07T00:21:48Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** fixed in `bac92304`. The test now seeds an instance and sends the real `radarr__main__url` field. Without the check it fails on `303 == 401`. FIX7 confirms this.
- **IN-01, IN-02:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule (IN-02 is FIX5 IN-03 extended to `save_settings`).
- **IN-03:** fixed in `bac92304`.
