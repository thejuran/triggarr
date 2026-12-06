M20: fixed (b8319293a1981f5395c2947465f8b5937e4c67af, plan 95-18)

---
phase: 95-compatibility-verification
plan: 18
subsystem: web
tags: [m20, same-origin-paths, settings, history, every-page-test, reverse-proxy]
requires: [95-17]
provides:
  - "tests/test_compat_regressions.py: settings_client, history_client, World, Probe, walk_routes, classify_routes, judge_probe, run_probes"
affects: [95-09, 95-10, 95-12]
key-files:
  modified: [triggarr/templates/settings.html, triggarr/templates/partials/history_results.html, triggarr/templates/partials/security_password.html, tests/test_compat_regressions.py, tests/test_root_path.py, tests/test_web.py, tests/compat/test_matrix_nginx.py, tests/compat/test_matrix_traefik_caddy.py, .planning/phases/95-compatibility-verification/95-MATRIX-VERDICTS.md]
requirements-completed: [COMPAT-03]
completed: 2026-12-06
---

# Phase 95 Plan 18: M20 part 4 - Settings, History and the every-page proof

Settings, the password form and the History page and fragment now build every in-app address with `app_path` (16 uses swapped in three templates, nothing else changed). One test walks the application's route table and judges every GET route, with and without `/triggarr`. The three real-proxy browser sign-in tests (nginx, Traefik, Caddy behind an unlisted HTTPS proxy) now pass with no marker, and M20 is recorded as fixed.

M20 Resolution cell: `fixed (b8319293a1981f5395c2947465f8b5937e4c67af, plan 95-18)`

## M20_DOCKER_MARKERS

M20_DOCKER_MARKERS: removed (all three, here: `test_nginx_untrusted_browser_login_still_works`, `test_untrusted_browser_login_still_works[traefik]` and `[caddy]` pass on a rebuilt `triggarr:local`; no `REPRODUCED M20` text and no `pytest.mark.xfail(` remain under tests/)

## Commits (this plan)

- `8a16f3d7` test(95-18): M20 every page's addresses must stay on the page's own origin (RED, tests/test_compat_regressions.py only)
- `b8319293` feat(95-18): Settings and History use same-origin paths; browser sign-in works behind an unlisted HTTPS proxy (M20)
- `22e8f2e1` docs(95-18): record M20 as fixed

## Commits of all four M20 fix plans

| Plan | test (RED) | feat | other |
|---|---|---|---|
| 95-15 | `f06aad69` | `9f7110cb` | `53364bf8` test, `fac35a52` docs |
| 95-16 | `7083f8c7` | `d37bae43` | `a3747a7f` test, `2ffa87aa` ci, `bfb2a887` docs |
| 95-17 | `89c6b8f0` (fixtures), `be228d97` (RED) | `d0c4ead1` | `1cf08f0c` summary |
| 95-18 | `8a16f3d7` | `b8319293` | `22e8f2e1` docs |

## RED evidence

Output of `COLUMNS=400 uv run pytest tests/test_compat_regressions.py -q -p no:cacheprovider --runxfail -rf` on commit `8a16f3d7` (lines cut at 330 characters here; no `ERROR` line; without `--runxfail`: 53 passed, 5 xfailed):

```
FAILED tests/test_compat_regressions.py::test_m20_settings_and_history_addresses_stay_on_the_page_origin[no-prefix] - AssertionError: http://testserver/settings/security (not a path under /) on the settings with no instance; http://testserver/settings/password (not a path under /) on the settings with no instance; http://testser
FAILED tests/test_compat_regressions.py::test_m20_settings_and_history_addresses_stay_on_the_page_origin[sub-path] - AssertionError: http://testserver/triggarr/settings/security (not a path under /triggarr) on the settings with no instance; http://testserver/triggarr/settings/password (not a path under /triggarr) on the settings
FAILED tests/test_compat_regressions.py::test_m20_every_page_address_stays_on_the_page_origin[no-prefix] - AssertionError: http://testserver/settings/security (not a path under /) on GET /settings (rich); http://testserver/settings/password (not a path under /) on GET /settings (rich); http://testserver/settings (not a path unde
FAILED tests/test_compat_regressions.py::test_m20_every_page_address_stays_on_the_page_origin[sub-path] - AssertionError: http://testserver/triggarr/settings/security (not a path under /triggarr) on GET /settings (rich); http://testserver/triggarr/settings/password (not a path under /triggarr) on GET /settings (rich); http://tes
FAILED tests/test_compat_regressions.py::test_m20_templates_and_handlers_no_longer_call_url_for - AssertionError: url_for or request.base_url still used at templates/settings.html:131, templates/settings.html:171, templates/settings.html:186, templates/settings.html:238, templates/settings.html:251, templates/settings.html:289,
```

## Results (observed)

- `uv run pytest tests/test_compat_regressions.py tests/test_app_path.py tests/test_root_path.py tests/test_boundary_paths.py -x -q`: 288 passed.
- Full default suite on the final code: `uv run pytest tests/ -x -q -p no:cacheprovider`: 4981 passed, 1 skipped (the same one skipped before this plan), exit 0. `uv run ruff check triggarr/ tests/`: all checks passed.
- Integration gate on a rebuilt `triggarr:local` (image sha256:84e95efdfc05...), `EXPECTED_IMAGE_ID` set:
  - nginx, traefik/caddy, sub-path and direct modules: 72 passed, 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 XPASS (69 passed + 3 expected failures before this plan). The three M20 browser cases are among the passes.
  - `tests/e2e -m credential_pages`: 11 passed, 1 deselected (by the marker), 0 failed, 0 errors.
- Cleanup check, scoped by session id: `12d840b57c11` (compat modules) 0 containers, 0 networks; `7e381fcd3a84` (e2e) 0 containers, 0 networks.
- Collected test counts unchanged: tests/compat/test_matrix_nginx.py 24, tests/compat/test_matrix_traefik_caddy.py 20 (only decorators and one docstring changed there).
- `git diff 7e5175ec HEAD -- triggarr/web/middleware.py triggarr/web/security.py triggarr/web/rate_limit.py` prints nothing; `git grep -i x-forwarded-host -- triggarr/` prints nothing; no `url_for(` under triggarr/templates; no Python file under triggarr/ changed in this plan.

## Product files changed, by plan

95-15: six files (`triggarr/web/urls.py`, handlers and signed-out templates as recorded in its SUMMARY); 95-16: two (`triggarr/web/urls.py`, `triggarr/__main__.py`); 95-17: nine templates; 95-18: three templates (`settings.html`, `partials/history_results.html`, `partials/security_password.html`).

## Existing tests changed

- `tests/test_root_path.py::test_templates_have_no_root_absolute_attribute_literals`: now looks in sub-folders of triggarr/templates (`rglob`); it passes, so no fragment has a hard-coded root-absolute attribute. Not weakened.
- `tests/test_web.py`: two comments (about line 475 and 543) and one comment (about line 480) that said `url_for` produced a full URL now say addresses are paths on the page's own origin. No assertion changed.
- `tests/compat/test_matrix_nginx.py` and `test_matrix_traefik_caddy.py`: the expected-failure markers on the three browser tests removed; the docstring of `test_nginx_untrusted_cookie_is_not_secure` corrected. No test added or deleted.
- `tests/test_compat_regressions.py`: `address_problems` gained an optional `extra_allowed_prefixes` argument (default unchanged); `dashboard_client` gained an optional `auth` argument; the three expected-failure markers removed.

## Tests added (tests/test_compat_regressions.py)

- `test_settings_and_history_states_render_their_own_addresses` (settings, history; both root paths): 10 Settings and password-form states and 8 History states each answer 200, show a text marker proving the state rendered, and show the addresses specific to it (both instances' remove and tag-lookup addresses, twice each; filter addresses carrying the active filters; one filter address per instance; previous, numbered and next links on the middle of three pages).
- `test_m20_settings_and_history_addresses_stay_on_the_page_origin`, `test_m20_every_page_address_stays_on_the_page_origin`, `test_m20_templates_and_handlers_no_longer_call_url_for`: the three RED tests, now unmarked.
- `test_framework_docs_pages_keep_internal_addresses_on_the_page_origin` (no marker; passed before and after), `test_documentation_allow_list_does_not_apply_to_other_pages`.
- Mutation tests, unmarked, passing in RED and after: `test_every_page_check_catches_an_absolute_address`, `test_every_page_check_catches_a_dropped_prefix`, `test_every_page_check_rejects_an_unclassified_route`. Checked by hand once: with each test's replacement (or the extra route) removed, all three fail (3 failed); restored, all pass.

## The every-page test

It walks the route table (including the nested router the framework now builds, which `app.routes` shows as one entry) and puts each GET route in a kind. Kind 1 (address pages and fragments, 14 probes): must answer 200, show its named address, and have no bad address. Kind 2 (`/changelog` heading, tag lookup `<option>` elements): real content, any address present is judged. Kind 3 (`/login` signed in, `/setup` when configured): exact Location. Kind 4 (the four documentation routes): counted here, judged by their own test. Kind 5 (`/health`, the `/static` mount): skipped by named reason. A GET route in none of these fails by name, and every classified route and every `partial_` handler name must be found in the walk.

External hosts found on the documentation pages (the allow-list names exactly these, for those pages only): `https://cdn.jsdelivr.net/`, `https://fastapi.tiangolo.com/`, `https://fonts.googleapis.com/` (the last is a font stylesheet on `/redoc`). Their internal addresses are exactly `P/openapi.json` (read from the page text on `/docs` and `/redoc`), `/docs/oauth2-redirect` carries no address, and `/openapi.json` has `servers` `[{'url': '/triggarr'}]` under the sub-path and none without it.

## Deviations from Plan

None that triggered a deviation rule. Choices inside the plan:

- `GET /settings` with sign-in turned off needs an `AuthConfig` that still has credentials (`_configured_auth(method="Disabled")`); one with none answered 401. Only the test set-up differs.
- The Edit tool dropped the trailing space of `app_path(request, ` again; a second Edit pass restored it in the three templates (final diff is the intended swap only, 16 lines).
- Two small helper scripts were run from the scratchpad to inspect the docs pages and a History fragment; no product code or file in the repository was written by shell.

Cost if wrong: none expected; cosmetic.

## Assumption Drift (advisory)

- **Found during:** Task 1. **Planned:** the documentation pages load external assets only from `https://cdn.jsdelivr.net/` and `https://fastapi.tiangolo.com/`. **Actual:** `/redoc` also loads a font stylesheet from `https://fonts.googleapis.com/`. **Why:** the framework's own page. **Cost if wrong:** the allow-list would fail the docs test; it names all three hosts and applies to those routes only. The same address on any other page is still reported (pinned by a test).
- **Found during:** Task 1. **Planned:** walk the route table. **Actual:** this framework version nests the application's router as a single entry in `app.routes`; the walk recurses into it. **Cost if wrong:** the walk would see none of the application's own routes and the "must find" check would fail loudly.

## Observations

- Pre-existing, not M20, not changed: an instance name containing a space appears unescaped in addresses (for example `/partials/app-card/radarr/4K Movies`, `/api/instance/remove/radarr/4K Movies`, `/api/tags/radarr/4K Movies`). The Settings and History tests state this form (the fixtures use `4K Movies`).
- The History pagination addresses are HTML-escaped (`&amp;`) inside the attribute, as they were before; the test compares them after unescaping.

## Docs to update

Collected from the earlier plans and this one; plan 95-10 makes the edits (this plan touched neither README.md nor SECURITY.md).

- From 95-15: none. From 95-17: none.
- From 95-16 (R11): README.md, SECURITY.md and docs/reverse-proxy have no sentence about where `/login/` leads; the header of `docs/reverse-proxy/nginx-host-rewrite.conf` was already updated. Plan 95-10: R11's facts changed (`R11_HOST_REWRITE: correct` since plan 95-16); plan 95-12: row R11 in 94-VERDICTS.md still has old finding text that says the Location is absolute from Host.
- README.md, section "Proxy in another Docker container", paragraph beginning "If the proxy is not trusted": it lists only the degraded behaviours, so a reader can conclude an unlisted proxy breaks sign-in. Proposed addition after the first sentence: "Browser sign-in, saving settings and signing out still work in that setup, because every address Triggarr writes into a page or a redirect is a path on the page's own origin. What stays degraded:" followed by the existing two consequences (one shared sign-in limit; HTTPS not detected, so the session cookie is not marked Secure).
- README.md, row `ROOT_PATH` of the environment variable table: "so links and assets resolve correctly" is still accurate; optionally add "Links, forms and redirects are paths under this prefix." (no change required).
- SECURITY.md, "Session cookies" bullet: accurate as written (Secure only when the request scheme is HTTPS and the proxy is listed). Optionally add "An unlisted proxy still gets a working sign-in, but its cookie is not marked Secure."
- No other sentence in README.md, SECURITY.md, docs or CHANGELOG.md mentions the unlisted-proxy sign-in failure (searched for "cannot sign in", "form posts to", "M20").

## Known Stubs

None.

## Threat Flags

None. The templates call only `app_path` (T-95-91); no Python file changed and the cross-site, limiter and cookie rules are untouched, with the Host-rewriting and port-dropping negative cases still refusals in the gate (T-95-92); no `safe` filter or escaping change, fixtures use an instance name with a space (T-95-93); every state and every classified route is rendered under `/triggarr` and the dropped-prefix mutation test fails when its replacement is removed (T-95-94); the unlisted-proxy cookie stays not Secure, pinned by `untrusted_cookie_is_not_secure` (T-95-95); the RED commit preceded the feat commit and each failure was on an `http://testserver` address or a `url_for` call, and the Resolution was written only after the unmarked real-browser tests passed (T-95-96).

## Self-Check: PASSED

Files found: the three templates, tests/test_compat_regressions.py, tests/test_root_path.py, tests/test_web.py, the two compat test modules, 95-MATRIX-VERDICTS.md. Commits found: 8a16f3d7, b8319293, 22e8f2e1. Row M20 reads `fixed (b8319293a1981f5395c2947465f8b5937e4c67af, plan 95-18)`; 95-FIX-ROUTING.md unchanged; STATE.md, ROADMAP.md and REQUIREMENTS.md not edited.
