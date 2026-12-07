---
phase: 95-compatibility-verification
reviewed: 2026-12-07T02:36:35Z
depth: standard
review_range: 6212e471586cc6a8085c496f213ce540e7bd0975..ae26353f7fcecd9d7e657540c2953c57037ebf2f
files_reviewed: 84
files_reviewed_list:
  - .github/scripts/ci-job-consistency.cjs
  - .github/scripts/ci-job-consistency.test.cjs
  - .github/scripts/release-policy.cjs
  - .github/scripts/release-policy.test.cjs
  - .github/workflows/ci.yml
  - docs/reverse-proxy/Caddyfile
  - docs/reverse-proxy/README.md
  - docs/reverse-proxy/nginx-host-rewrite.conf
  - docs/reverse-proxy/nginx.conf
  - docs/reverse-proxy/subpath-Caddyfile
  - docs/reverse-proxy/subpath-nginx.conf
  - docs/reverse-proxy/subpath-traefik-dynamic.yml
  - docs/reverse-proxy/swag-style-custom-port.conf
  - docs/reverse-proxy/swag-style.conf
  - docs/reverse-proxy/traefik-dynamic.yml
  - docs/reverse-proxy/traefik-static.yml
  - tests/compat/__init__.py
  - tests/compat/burst.py
  - tests/compat/conftest.py
  - tests/compat/envs.py
  - tests/compat/fixtures/triggarr-compat-burst.toml
  - tests/compat/flows.py
  - tests/compat/proxies.py
  - tests/compat/test_direct_and_apikey.py
  - tests/compat/test_matrix_direct.py
  - tests/compat/test_matrix_nginx.py
  - tests/compat/test_matrix_subpath.py
  - tests/compat/test_matrix_traefik_caddy.py
  - tests/conftest.py
  - tests/e2e/conftest.py
  - tests/e2e/test_legacy_hash.py
  - tests/e2e/test_password_change_reset.py
  - tests/harness/arr_stub.py
  - tests/harness/fix_routing.py
  - tests/harness/fixtures/triggarr-v2.14.0.toml
  - tests/harness/net_client.py
  - tests/harness/stack.py
  - tests/realserver.py
  - tests/test_activity_rail.py
  - tests/test_app_assembly.py
  - tests/test_app_cards.py
  - tests/test_attribution_disclosure.py
  - tests/test_auth_hashing_async.py
  - tests/test_auth_integration.py
  - tests/test_auth_routes.py
  - tests/test_boundary_headers.py
  - tests/test_boundary_paths.py
  - tests/test_boundary_realserver.py
  - tests/test_boundary_verdicts.py
  - tests/test_ci_gate.py
  - tests/test_ci_harness.py
  - tests/test_ci_harness_net_client.py
  - tests/test_ci_harness_stack.py
  - tests/test_compat_burst.py
  - tests/test_compat_docs_in_sync.py
  - tests/test_compat_envs.py
  - tests/test_compat_package.py
  - tests/test_compat_regressions.py
  - tests/test_compat_verdicts.py
  - tests/test_delivery_client_path.py
  - tests/test_fix_routing.py
  - tests/test_github_workflows.py
  - tests/test_header_redesign.py
  - tests/test_legacy_fixture.py
  - tests/test_log_viewer.py
  - tests/test_login_stale_credentials.py
  - tests/test_middleware.py
  - tests/test_outcome_upgrade.py
  - tests/test_refresh_counts.py
  - tests/test_required_jobs_no_skip.py
  - tests/test_reset.py
  - tests/test_same_origin_redirects.py
  - tests/test_scheduler.py
  - tests/test_stats_health.py
  - tests/test_tag_scope_e2e.py
  - tests/test_telemetry.py
  - tests/test_ui_foundations.py
  - tests/test_web.py
  - triggarr/__main__.py
  - triggarr/web/app.py
  - triggarr/web/credential_basis.py
  - triggarr/web/routes.py
  - triggarr/web/security.py
  - triggarr/web/urls.py
findings:
  critical: 0
  warning: 1
  info: 2
  total: 3
status: issues_found
---

# Phase 95: Code Review Report (FIX1, pre-merge rerun)

**Reviewed:** 2026-12-07T02:36:35Z
**Depth:** standard
**Files Reviewed:** 84
**Status:** issues_found

Scope: `git diff 6212e471..ae26353f -- triggarr tests .github docs Dockerfile pyproject.toml uv.lock`. `Dockerfile`, `pyproject.toml` and `uv.lock` have no changes in this range. The closest look went to the work added since the earlier review on `e5ac0daa`:

- the merge `cf15a312` and its conflict resolutions;
- the login race fix `0efd35a8`;
- the `build_app`/`install_routes` assembly `381bd62b`;
- the `insecure_session_cookie` warning `530405d9`;
- the slash-redirect fixes `ef212109` and `8b1f2309`.

Info items IN-01 to IN-04, which are already in `.planning/backlog/MAINTENANCE.md`, are not repeated here.

## Summary

**Test runs:**

- `ruff check triggarr tests` is clean.
- 529 tests pass across `test_login_stale_credentials.py`, `test_app_assembly.py`, `test_same_origin_redirects.py`, `test_app_path.py`, `test_compat_regressions.py`, `test_auth_routes.py` and `test_web.py`.
- The convention rule packs, run on the four `.cjs` files, returned no findings.

**Earlier findings:**

- **WR-02** is fixed.
  - Every route-serving app is now built through `triggarr/web/app.py`. `tests/test_app_assembly.py` checks for `include_router` outside that module and finds none.
  - `__main__`, `build_production_app` and a bare `install_routes` app all carry the same-origin slash redirect.
- **WR-01** is only half fixed (see WR-01 below).
  - The path half is fixed: `?`, `#` and `\` in the path are now re-escaped, and a test pins `%3F`/`%23`.
  - The query half is not fixed. The raw query is still decoded as latin-1, which garbles non-ASCII characters.

**Merge resolutions (all justified):**

- **`urls.py`:** keeps Phase 95's file. It is a strict superset of main's 95-15 version (only additions in the diff).
- **`routes.py`:** both imports are kept. Nothing was lost.
- **`test_web.py`:** keeps `install_routes` and main's `credential_basis` import.
- **`test_same_origin_redirects.py`:** adds `_slash_redirect_target` to `_SAFE_CALLS`. This is justified:
  - The helper returns `root_path + route path`.
  - It refuses a result that is empty, does not start with `/`, or starts with `//`.
  - It escapes `?`, `#` and `\`.
  - `RedirectResponse` then percent-encodes control characters, so a tab or newline cannot rebuild `//`.
  - Adversarial `//` targets are pinned behaviourally in `tests/test_compat_regressions.py:367-371`.
  - I probed `//login/`, `/%2F%2Fevil.com/`, `/%5Cevil.com/` and `/login%2F`, with and without `/triggarr`. All came back as a 401 from the middleware or as a same-origin path.
  - The trust is by name only, which is the same trust already given to `app_path` and `_safe_next_url`.

**95-16 slash redirect and #75 same-origin work:** they fit together.

- A signed-out `GET /settings/` returns `302 /login?next=/settings/`.
- Signing in then returns `303 /settings/`, and following that returns `307 /settings`.
- Under `/triggarr` every hop keeps the prefix.
- The auth middleware still runs before the router's not-found slot.

**Login race fix (`0efd35a8`):** correct.

- **Ordering:** the checks run in this order: check aborted, then client gone, then stale credentials, then success. A disconnected client with stale credentials gets the 400, and nobody receives it anyway.
- **No race left after the check:** nothing is awaited between the `same_sign_in` check and `sign_session`, and every write to `app.state.settings` happens on the event loop. So nothing can change the settings in between.
- **No false refusals:** `same_sign_in` compares values, not object identity. A settings reload that keeps the same credentials does not refuse a sign-in.
- **Response:** the 409 is a plain form post, so the browser renders the login page with the message. No cookie is set and `_release_attempt` is not called, so the attempt stays counted. The log line contains no credential.
- **Tests:** they force the race on each of the three fields, fail without the fix, and pin the unchanged success path. One window is not covered (IN-01).

**Other checks:**

- **`insecure_session_cookie` warning:** it reads only `Origin`, fires only on a successful sign-in, never changes a response, and does not log the origin host. Tests cover both the warning and the no-warning cases. Its advice is wrong for one case (IN-02).
- **compat-matrix CI job:** consistent across `needs`, the Python required set, `REQUIRED_JOBS` and the always() upload allowlist.
  - Its minimum of 81 tests equals the collected count exactly (81).
  - Skips, failures and errors are all gated at 0.
  - The audited image is checked against its checksum and image ID.
  - Each pinned proxy image pull is retried up to three times.
- **Security:** no secrets in logs or responses.
  - The harness uses only the disposable `ci-stub-key-not-a-secret` key and a fixed wrong password.
  - Subprocess calls take argument lists, with no `shell=True`.
  - SecretStr values are read only to compare or sign.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: The slash-redirect query is still decoded as latin-1, so non-ASCII queries come back garbled (earlier WR-01 is only half fixed)

**File:** `triggarr/web/urls.py:55-56`

**Issue:** The earlier review's WR-01 named two defects: the path was not re-escaped, and the query was decoded as latin-1. `ef212109` fixed only the path. The disposition in `95-REVIEW.md` records WR-01 as fixed, but the query defect still reproduces on this HEAD:

- `GET /login/?q=é` (raw UTF-8 bytes) returns `307 Location: /login?q=%C3%83%C2%A9`. The same happens under `/triggarr`.
- Starlette 1.10's own redirect, which this code replaces, answers `/login?q=%C3%A9`.

The cause: `RedirectResponse` percent-encodes the latin-1 characters as UTF-8, so each original byte is encoded twice.

The impact is low:

- Browsers percent-encode non-ASCII in the query before sending, so ordinary links are unaffected.
- Scripts and API clients that send raw bytes get a different query after the redirect.

It is a WARNING because the record says this is fixed, and it is not. No test covers a non-ASCII query.

**Fix:** pass the raw bytes through unchanged instead of decoding them. Keep ASCII bytes and percent-encode the rest. `RedirectResponse` keeps `%` as is, so the query arrives byte-for-byte. Unlike `.decode()`, this cannot raise on invalid UTF-8.

```python
query = scope.get("query_string", b"")
encoded = "".join(chr(b) if 0x20 < b < 0x7F else f"%{b:02X}" for b in query)
return target + ("?" + encoded if query else "")
```

Add cases to `tests/test_compat_regressions.py`:

- raw `q=\xc3\xa9` gives `?q=%C3%A9`;
- an invalid UTF-8 byte `\xff` gives `?%FF`.

Then correct the WR-01 disposition in `95-REVIEW.md`.

## Info

### IN-01: `login_post` reads the credentials before parsing the form, which leaves a window the F001 fix does not cover

**File:** `triggarr/web/routes.py:2095-2096`; `tests/test_login_stale_credentials.py:38-49`

**Issue:** `auth` is captured before `await request.form()`. If a password change or reset finishes while the form body is being read, the request goes on to check the password against the old hash.

- **Old password typed:** this is caught (409).
- **New password typed:** a user who types the new password at that moment is answered "Invalid username or password", and the attempt counts against the limit.

The window is narrow and the outcome is fail-safe, since no stale cookie is issued. But the user gets a misleading message. The tests rotate the credentials only inside the stubbed password check, so this window is untested.

**Fix:** read `auth = request.app.state.settings.auth` after `await request.form()`, immediately before the reservation and the check. Add a test that rotates the credentials during form parsing; for example, wrap `request.form` or use a slow body stream.

### IN-02: The `insecure_session_cookie` advice is wrong when the proxy is already trusted but does not send `X-Forwarded-Proto`

**File:** `triggarr/web/routes.py:2193-2198`; `README.md:318`

**Issue:** The warning fires when the browser's `Origin` is `https://` but the request reaches the app as plain http. The message always says the proxy is untrusted and that all users share one sign-in limit, then tells the operator to add the proxy to `TRUSTED_PROXY_IPS`.

A proxy that is already listed in `TRUSTED_PROXY_IPS` but does not set `X-Forwarded-Proto` (for example a hand-written nginx block without `proxy_set_header X-Forwarded-Proto $scheme`) produces the same signal. For that operator:

- the shared-limit claim is false, because per-client addresses are honoured;
- the advice is already followed and changes nothing.

**Fix:** reword the line to name both causes, for example: "...reached Triggarr as plain http, so the session cookie is not marked Secure. Either the reverse proxy is not in TRUSTED_PROXY_IPS, or it does not send X-Forwarded-Proto." Make the same change to `README.md:318` and `SECURITY.md:24`.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-07T02:36:35Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** fixed in `c5f994ce`. The query is passed on byte for byte. The tests use the helper with raw bytes (utf8, invalid-utf8 and hash fail without the fix) and a real server with an already-encoded query. Note: uvicorn's h11 and httptools parsers both answer 400 to a raw non-ASCII request target, so the defect could not be reached over HTTP in this product. It is fixed anyway because the fix is small and correct for any ASGI server. The 95-REVIEW WR-01 disposition is corrected.
- **IN-01, IN-02:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule.
