---
phase: 95-compatibility-verification
reviewed: 2026-12-06T21:18:38Z
depth: standard
files_reviewed: 79
files_reviewed_list:
  - .github/scripts/ci-job-consistency.cjs
  - .github/scripts/ci-job-consistency.test.cjs
  - .github/scripts/release-policy.cjs
  - .github/scripts/release-policy.test.cjs
  - .github/workflows/ci.yml
  - .gitleaksignore
  - docs/reverse-proxy/Caddyfile
  - docs/reverse-proxy/nginx-host-rewrite.conf
  - docs/reverse-proxy/nginx.conf
  - docs/reverse-proxy/README.md
  - docs/reverse-proxy/subpath-Caddyfile
  - docs/reverse-proxy/subpath-nginx.conf
  - docs/reverse-proxy/subpath-traefik-dynamic.yml
  - docs/reverse-proxy/swag-style-custom-port.conf
  - docs/reverse-proxy/swag-style.conf
  - docs/reverse-proxy/traefik-dynamic.yml
  - docs/reverse-proxy/traefik-static.yml
  - README.md
  - SECURITY.md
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
  - tests/test_app_path.py
  - tests/test_boundary_realserver.py
  - tests/test_boundary_verdicts.py
  - tests/test_ci_gate.py
  - tests/test_ci_harness_net_client.py
  - tests/test_ci_harness_stack.py
  - tests/test_ci_harness.py
  - tests/test_compat_burst.py
  - tests/test_compat_docs_in_sync.py
  - tests/test_compat_envs.py
  - tests/test_compat_package.py
  - tests/test_compat_regressions.py
  - tests/test_compat_verdicts.py
  - tests/test_fix_routing.py
  - tests/test_github_workflows.py
  - tests/test_legacy_fixture.py
  - tests/test_required_jobs_no_skip.py
  - tests/test_root_path.py
  - tests/test_web.py
  - triggarr/__main__.py
  - triggarr/templates/base-auth.html
  - triggarr/templates/base.html
  - triggarr/templates/dashboard.html
  - triggarr/templates/login.html
  - triggarr/templates/partials/activity_rail.html
  - triggarr/templates/partials/app_card.html
  - triggarr/templates/partials/connection_pill.html
  - triggarr/templates/partials/health_summary.html
  - triggarr/templates/partials/history_results.html
  - triggarr/templates/partials/log_viewer.html
  - triggarr/templates/partials/migration_banner.html
  - triggarr/templates/partials/security_password.html
  - triggarr/templates/partials/stats_row.html
  - triggarr/templates/reset.html
  - triggarr/templates/settings.html
  - triggarr/templates/setup.html
  - triggarr/web/routes.py
  - triggarr/web/urls.py
findings:
  critical: 0
  warning: 2
  info: 4
  total: 6
status: issues_found
---

# Phase 95: Code Review Report

**Reviewed:** 2026-12-06T21:18:38Z
**Depth:** standard
**Files Reviewed:** 79
**Status:** issues_found

Scope: only what the Phase 95 commits changed (`git log --grep='(95' 7e5175ec^..HEAD`). Phase 93/94 code in the same files was treated as context.

## Summary

The M20 app change (plans 95-15..95-18) got the closest look. It replaces every `request.url_for(...)` in handlers and templates with `app_path(...)` (`triggarr/web/urls.py`), and it replaces Starlette's trailing-slash redirect with one that answers with a same-origin path.

**Security checks (all passed):**

- **Open redirects:** none found. `app_path` reads only the route table and `root_path`. It never reads Host or `X-Forwarded-*`, and it collapses a leading `//`.
- **Slash-redirect target:** the target is built from the router's own match. It rejects targets that start with `//` or do not start with `/`, and `RedirectResponse` percent-encodes `\`.
- **Route prefixes:** every parameterized route starts with a fixed segment, so an attacker-controlled first segment cannot match.
- **Request ordering:** the auth middleware runs before the router's not-found slot, so the new redirect is reachable only where the old one was.
- **Probes:** I sent `//evil.com/`, `/%2F%2Fevil.com/`, `//login/`, CRLF in the query and `/static`, both with and without `/triggarr`. All came back safe.
- **Auth redirects** (login, setup, reset, logout, `next` handling and the cookie path) are unchanged apart from the address helper.
- **Templates:** nothing still calls `url_for`. The `current_path == dashboard_url` nav comparison is still correct, because `request.url.path` includes `root_path` under uvicorn.

**Test runs:** `ruff check` is clean. `tests/test_app_path.py`, `tests/test_compat_regressions.py` and `tests/test_root_path.py` pass (209 tests).

**Defects found:**

- **WR-01:** the new slash redirect re-encodes its target differently from the Starlette code it replaces. This is real but low-impact.
- **WR-02:** the production app assembly is hand-copied. The new required step was added to `__main__` and `tests/realserver.py`, but not to the roughly 20 test app builders.
- **Info:** the remaining items are documentation and tooling nits.

**Other checks:**

- CI wiring for `compat-matrix` is consistent across the `needs` list, the Python required set, `REQUIRED_JOBS` and the always() allowlist.
- The `.gitleaksignore` additions point at a disposable fixture.
- The convention rule packs (run on the four `.cjs` files) returned no findings.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Same-origin slash redirect mis-encodes the query and does not re-escape `?` / `#` in the path

**File:** `triggarr/web/urls.py:43-53`

**Issue:** `_slash_redirect_target` builds `Location` from the decoded `scope["path"]` and from the raw query decoded as **latin-1**. It then hands the string to `RedirectResponse`, which percent-encodes non-ASCII characters as **UTF-8**. The Starlette code it replaces (`URL(scope=...)`) does two things this code does not: it decodes the query as UTF-8, and it re-escapes `?`, `#` and `\` in the path.

I checked both cases by calling the function directly:

- Query `q=é` sent as raw UTF-8 bytes produces `Location: /login?q=%C3%83%C2%A9`, which is mojibake. Starlette would answer `/login?q=%C3%A9`.
- Path `/api/tags/radarr/a%3Fb/` produces `Location: /api/tags/radarr/a?b`. The redirect now points at instance `a` with a query string `b`, not at instance `a?b`. `#` is truncated the same way.

The effect is small. Browsers percent-encode non-ASCII in the query. Instance names validated through the UI cannot contain `?` or `#`. The parameterized routes are behind auth. Still, this is new redirect code whose docstring says it replaces the framework redirect in place, and it is not faithful to that redirect. It is also the only place in the M20 change that turns decoded request data back into a URL.

**Fix:** encode the way Starlette does:
```python
target = root_path + get_route_path(other_scope)
if not target.startswith("/") or target.startswith("//"):
    return None
target = target.replace("?", "%3F").replace("#", "%23").replace("\\", "%5C")
query = scope.get("query_string", b"")
return target + ("?" + query.decode() if query else "")
```
Add unit cases to `tests/test_compat_regressions.py` for a non-ASCII raw query and for `%3F` / `%23` in a path parameter.

### WR-02: The production app assembly is copied by hand, and most test apps skip the new M20 step

**File:** `triggarr/__main__.py:69-73`, `tests/realserver.py:31-35`

**Issue:** M20 makes `install_same_origin_slash_redirect(app)` a required part of building the production app. The build sequence is duplicated in `__main__._run` and `tests/realserver.build_production_app`, and the step had to be added to both by hand. About 20 other test modules build their own `FastAPI()` + `include_router(router)` without it. Examples: `tests/test_web.py:57`, `tests/test_auth_routes.py:86`, `tests/test_auth_integration.py:76`, `tests/test_middleware.py:175`. Those apps still use Starlette's absolute `http://testserver/...` slash redirect.

The result is that a test in those modules that touches a trailing-slash path checks behavior production no longer has. Any future assembly step (middleware, mounts) can drift the same way, and nothing would catch it.

**Fix:** move the build into one factory in the package, for example `triggarr/web/app.py: def build_app(settings, state_path, config_path) -> FastAPI`. It should run `install_security_middleware`, the static mount, `include_router` and `install_same_origin_slash_redirect`. Then:

- Call it from `__main__._run` and from `tests/realserver.py`.
- Switch the ad-hoc test builders over when they are next touched. At minimum, add a test asserting that `__main__` and `realserver` produce the same `router.default` wrapper.

## Info

### IN-01: The reverse-proxy guide says no example sets `X-Forwarded-Host`, but both SWAG-style files set it

**File:** `docs/reverse-proxy/README.md:28` (contradicted by `docs/reverse-proxy/swag-style.conf:34` and `docs/reverse-proxy/swag-style-custom-port.conf:35`)

**Issue:** The guide says "`X-Forwarded-Host` is not trusted and ignored by Triggarr, and none of these files sets it." Both SWAG-style files contain `proxy_set_header X-Forwarded-Host $host;`. It is harmless, because Triggarr ignores it. But the guide sells these files as the exact tested files, and `tests/test_compat_docs_in_sync.py` does not cover this claim.

**Fix:** reword it to "Triggarr ignores `X-Forwarded-Host`; the SWAG-style files set it only because SWAG does", or drop the line from both `.conf` files. If you keep the claim, add a docs-in-sync assertion for it.

### IN-02: `urls.py` imports `get_route_path` from Starlette's private module

**File:** `triggarr/web/urls.py:12`

**Issue:** `from starlette._utils import get_route_path` uses a private module. `triggarr/web/middleware.py:15` already imports the same function from the public re-export, `starlette.routing`. A Starlette bump (dependency updates are routine here) can move or rename `_utils` without notice.

**Fix:** `from starlette.routing import Match, Router, get_route_path`.

### IN-03: The Traefik sub-path example also matches `/triggarrfoo`

**File:** `docs/reverse-proxy/subpath-traefik-dynamic.yml:18`

**Issue:** `PathPrefix(`/triggarr`)` is a plain string-prefix match. `/triggarrlogin` is routed and stripped to `/login`, and `/triggarr` without a slash is served as `/` rather than redirected. The nginx and Caddy sub-path examples both redirect `/triggarr` to `/triggarr/` and match only `/triggarr/`. Nothing breaks, because every in-app address carries `/triggarr/`. But the three "tested" sub-path setups behave differently.

**Fix:** use `PathPrefix(`/triggarr/`)` plus a `redirectRegex` (or a separate `Path(`/triggarr`)` router) that sends `/triggarr` to `/triggarr/`, to match the other two files.

### IN-04: `fix_routing.main` reports success when the routing file is missing

**File:** `tests/harness/fix_routing.py:124-127`

**Issue:** If `95-FIX-ROUTING.md` does not exist, the check prints "nothing routed" and exits 0. A renamed or accidentally deleted routing record therefore reads as a clean result. This is process tooling, not shipped code.

**Fix:** require the file once routing has started. For example, fail when `95-MATRIX-VERDICTS.md` has any row whose class is not `pass` but no routing file exists. Or take an explicit `--allow-empty` flag.

## Set aside (needs ruling)

### SA-01: An untrusted HTTPS proxy now gives a working sign-in, with no visible sign that the session cookie is not Secure

**Where:** `triggarr/web/urls.py` / `triggarr/web/routes.py` (M20 as a whole); documented in `README.md:294` and `SECURITY.md:24`

**Why excluded:** this is the intended M20 outcome, which the owner decided in-phase and which is documented, so it is a product decision and not a defect.

**Effect if left as is:** before M20, an unlisted HTTPS proxy broke browser sign-in, which pushed operators to set `TRUSTED_PROXY_IPS`. Now sign-in works, but the session cookie is issued without `Secure` and every user shares one sign-in limit. The only signal is the rate-limited `untrusted_proxy_forwarded_headers` log line. A user who also reaches the same host over plain `http://` (for example an HTTP-to-HTTPS redirect hop) can send the session cookie in clear text on a hostile network.

**Needs:** a ruling on whether to accept as is, or add a cheap signal. The app can tell when a sign-in POST has an `https://` Origin while it sees the request as `http`; at that point it could log a warning, or show a banner on the Settings/health view saying the proxy is not trusted and cookies are not marked Secure.

---

_Reviewed: 2026-12-06T21:18:38Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** the path half (re-escaping `?`, `#` and `\\`) was fixed in `ef212109` and `8b1f2309`. Correction (95-REVIEW-FIX1 WR-01): the query half (latin-1 decoding) was still open at that point, and is fixed in the FIX1 round.
- **WR-02:** fixed in `381bd62b`. `triggarr/web/app.py` `build_app`/`install_routes` assemble the app in one place, and `tests/test_app_assembly.py` guards it.
- **IN-01 to IN-04:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule.
- **SA-01:** owner decision 2026-12-06: log an `insecure_session_cookie` warning. Done in `530405d9`.
- **Codex `e5ac0daa` F001 (login race):** owner decision 2026-12-06: fix in Phase 95 after #72 merges. Fixed in `0efd35a8`.
