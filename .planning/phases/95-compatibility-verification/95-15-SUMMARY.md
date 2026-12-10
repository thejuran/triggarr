M20: part 1 of 4 complete (handler redirects and signed-out pages); not yet recorded as fixed

---
phase: 95-compatibility-verification
plan: 15
subsystem: web
tags: [m20, same-origin-paths, reverse-proxy, regression-tests]
requires: [95-08]
provides:
  - "triggarr/web/urls.py::app_path and the Jinja global app_path"
  - "tests/test_compat_regressions.py::collect_addresses, address_problems, configured_client, signed_in_client, needs_setup_client"
affects: [95-16, 95-17, 95-18]
key-files:
  created: [triggarr/web/urls.py, tests/test_app_path.py, tests/test_compat_regressions.py]
  modified: [triggarr/web/routes.py, triggarr/templates/login.html, triggarr/templates/reset.html, triggarr/templates/setup.html, triggarr/templates/base-auth.html, tests/compat/test_matrix_nginx.py, tests/compat/test_matrix_traefik_caddy.py, docs/reverse-proxy/nginx-host-rewrite.conf, .planning/phases/95-compatibility-verification/95-MATRIX-VERDICTS.md]
requirements-completed: []
duration: about 50 min
completed: 2026-12-06
---

# Phase 95 Plan 15: M20 part 1 - the `app_path` helper, the redirects and the signed-out pages

One helper, `app_path(request, name, /, **path_params)`, now builds every handler redirect and every address on the sign-in, setup and reset pages as a path on the page's own origin (root path plus route path, built from the route table only, no Host or forwarded header read).

M20 is not recorded as fixed: it is fixed when plan 95-18 completes.

## Commits

- `f06aad69` test(95-15): M20 in-app addresses must stay on the page's own origin (RED, tests/test_compat_regressions.py only)
- `9f7110cb` feat(95-15): handler redirects and signed-out pages use same-origin paths (M20)
- `53364bf8` test(95-15): real-proxy tests state the same-origin sign-in form
- `fac35a52` docs(95-15): record the same-origin sign-in form behind proxies

## RED evidence

Output of `COLUMNS=400 uv run pytest tests/test_compat_regressions.py -q -p no:cacheprovider --runxfail -rf` on commit `f06aad69` (lines cut at 260 characters here; no `ERROR` line; the address-check tests passed):

```
FAILED tests/test_compat_regressions.py::test_m20_sign_in_addresses_stay_on_the_page_origin[no-prefix] - AssertionError: http://testserver/static/favicon.ico (not a path under /) on the sign-in page; http://testserver/static/favicon-32x32.png (not a path under
FAILED tests/test_compat_regressions.py::test_m20_sign_in_addresses_stay_on_the_page_origin[sub-path] - AssertionError: http://testserver/triggarr/static/favicon.ico (not a path under /triggarr) on the sign-in page; http://testserver/triggarr/static/favicon-32
FAILED tests/test_compat_regressions.py::test_m20_redirects_stay_on_the_page_origin[no-prefix] - AssertionError: http://testserver/ on correct sign-in (expected /); http://testserver/login on sign-out (expected /login); http://testserver/login?setup=done on GE
FAILED tests/test_compat_regressions.py::test_m20_redirects_stay_on_the_page_origin[sub-path] - AssertionError: http://testserver/triggarr/ on correct sign-in (expected /triggarr/); http://testserver/triggarr/login on sign-out (expected /triggarr/login); http:
FAILED tests/test_compat_regressions.py::test_m20_handlers_and_signed_out_templates_no_longer_call_url_for - AssertionError: url_for still called at routes.py:809, routes.py:812, routes.py:815, routes.py:1007, routes.py:1096, routes.py:1258, routes.py:1493, ro
```

Without `--runxfail`: 12 passed, 5 xfailed.

## Results

- `tests/test_app_path.py`: first run failed with `ModuleNotFoundError: No module named 'triggarr.web.urls'`; after the helper, 143 passed (every route of the router and the static mount, root path "" and "/triggarr", same path as `request.url_for`; no scheme or host; identical under another Host, `X-Forwarded-Host`, `X-Forwarded-Proto`, `X-Forwarded-For` and an https scheme; trailing slash and leading `//` root paths; unknown name raises the same error type).
- Regression tests with markers removed: all pass (17 across the file).
- Full default suite after the feat commit and again after the last test edits: 4940 passed, 1 skipped (the Docker-backed modules skip without an image). `uv run ruff check triggarr/ tests/`: all checks passed.
- Docker gate on a rebuilt `triggarr:local`: `tests/compat/test_matrix_nginx.py`, `test_matrix_traefik_caddy.py`, `test_matrix_subpath.py` with `TRIGGARR_E2E_IMAGE=triggarr:local`: 61 passed, 3 xfailed (exactly the three M20 browser cases), 0 failed, 0 errors, 0 skipped.
- Cleanup check (session ids a5a43e7593a3 and 9c10a2ec458c): 0 containers and 0 networks each.
- Middleware, security and limiter code untouched: no file under `triggarr/web/middleware.py`, `security.py` or `rate_limit.py` changed.

## Negative cases on the image

- nginx-host-rewrite: the sign-in form action is `/login`; the browser's form POST is answered 403, the browser holds no session cookie, and the application log gains exactly one `cross_site_request_blocked rule=origin` line. Still a refusal that leaves the person signed out.
- swag-style on a non-standard port: form action `/login`; the browser's form POST answered 403, no session cookie; the direct POST with the browser's Origin is still 403.

## M20_DOCKER_MARKERS

M20_DOCKER_MARKERS: kept (still failing at saving Settings: the sign-in succeeds, then the Settings form still posts to an `http://` address and the proxy answers 400 or 404 and the page ends on `http://.../settings`; seen with `--runxfail` for nginx, Traefik and Caddy; `settings.html` is fixed by plan 95-18)

## Deviations from Plan

None - plan executed as written. Small implementation choices, no rule triggered:

- `GET /login` with a valid session answers 302 (the handler's existing status), not 303; the test asserts 302 with Location `P/`.
- The `test_m20_redirects_...` test also covers a valid `POST /settings/security` (re-stating Forms) and a rejected value (`Disabled`), because they hit two different redirect sites.
- No existing test needed an assertion change (the deviation rule for absolute in-app addresses was not used).
- Template branches no handler reaches: none found. The 429 sign-in page uses the same `login.html` markup as the wrong-entry page and is not tested separately.

## Assumption Drift (advisory)

None.

## Product files changed (six)

`triggarr/web/urls.py` (new), `triggarr/web/routes.py`, `triggarr/templates/login.html`, `triggarr/templates/reset.html`, `triggarr/templates/setup.html`, `triggarr/templates/base-auth.html`.

## Notes for later plans

- Still `request.url_for` in templates: `base.html`, `dashboard.html`, the seven dashboard partials (plan 95-17), `settings.html`, `partials/history_results.html`, `partials/security_password.html` (plan 95-18). Swap is mechanical: `request.url_for(` becomes `app_path(request, `.
- Shared test pieces for 95-16 to 95-18 live in `tests/test_compat_regressions.py`: `collect_addresses(html)`, `address_problems(html, prefix)`, `configured_client(tmp_path, name, root_path)`, `signed_in_client(...)`, `needs_setup_client(...)`. Each client builds a private app and config file, so limiter and reset-token state never leak between states.
- `tests/test_compat_regressions.py` currently has no `xfail` markers and no text `REPRODUCED M20`; the only `REPRODUCED M20` text under `tests/` is in the three Docker-backed markers in `tests/compat/test_matrix_nginx.py` and `tests/compat/test_matrix_traefik_caddy.py`, which plan 95-18 removes.
- The `/login/` trailing-slash redirect and its tests (`test_nginx_untrusted_slash_redirect_observation`, `test_nginx_host_rewrite_slash_redirect_observation`) are unchanged for plan 95-16; the `nginx-host-rewrite.conf` comment still says `/login/` redirects to `https://triggarr:8484/login`.
- Renamed tests: `test_nginx_untrusted_login_form_posts_to_the_page_origin`, `test_untrusted_login_form_posts_to_the_page_origin` (replaced the `..._posts_to_plain_http` names in the verdicts record). `docs/reverse-proxy/nginx-host-rewrite.conf` header changed on comment lines only.

## Docs to update

Docs to update: none from this plan.

## Known Stubs

None.

## Threat Flags

None. `app_path` reads no request header (T-95-74), always returns one leading `/` and no `://` (T-95-75), middleware, security and limiter files are untouched (T-95-76), every regression case runs with and without `/triggarr` (T-95-77), and the RED commit preceded the feat commit with each failure on its expected assertion (T-95-78).

## Self-Check: PASSED

Files found: triggarr/web/urls.py, tests/test_app_path.py, tests/test_compat_regressions.py. Commits found: f06aad69, 9f7110cb, 53364bf8, fac35a52.
