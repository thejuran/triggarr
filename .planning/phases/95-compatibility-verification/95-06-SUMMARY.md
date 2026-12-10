---
phase: 95-compatibility-verification
plan: 06
subsystem: testing
tags: [compat, traefik, caddy, sub-path, reverse-proxy]
requires: [95-03]
provides:
  - "docs/reverse-proxy/: traefik-static.yml, traefik-dynamic.yml, Caddyfile, subpath-nginx.conf, subpath-traefik-dynamic.yml, subpath-Caddyfile"
  - "tests/compat/test_matrix_traefik_caddy.py (18 tests) and tests/compat/test_matrix_subpath.py (22 tests) on the built image"
affects: [95-08, 95-09, 95-10, 95-12]
key-files:
  created:
    - docs/reverse-proxy/traefik-static.yml
    - docs/reverse-proxy/traefik-dynamic.yml
    - docs/reverse-proxy/Caddyfile
    - docs/reverse-proxy/subpath-nginx.conf
    - docs/reverse-proxy/subpath-traefik-dynamic.yml
    - docs/reverse-proxy/subpath-Caddyfile
    - tests/compat/test_matrix_traefik_caddy.py
    - tests/compat/test_matrix_subpath.py
  modified: []
key-decisions:
  - "Traefik and Caddy need no trust or Host settings: defaults give a working, documented setup"
  - "The untrusted-proxy browser sign-in failure seen behind nginx (M20) reproduces behind Traefik and Caddy and is recorded under the same id"
requirements-completed: []
completed: 2026-12-02
---

# Phase 95 Plan 06: Traefik, Caddy and sub-path examples Summary

Six tested example files ship in `docs/reverse-proxy/`. Behind real Traefik 3.8.0 and Caddy 2.11.9 in front of the built image, a trusted proxy supports browser sign-in, Settings save, sign-out, a Secure cookie, cross-site refusal and one sign-in allowance per client; under `/triggarr`, nginx, Traefik and Caddy that remove the prefix pass all seven checks each. The only failure is the same M20 as behind nginx (untrusted proxy and a browser), pinned as expected failures.

## Commits

- 78cf111d `test(95-06)` Traefik row (RED: example files missing)
- 2cfbea86 `docs(95-06)` tested Traefik example (GREEN)
- 29f33a7d `test(95-06)` Caddy row (RED)
- 19f2ab28 `docs(95-06)` tested Caddy example (GREEN)
- ca5c777a `test(95-06)` sub-path rows (RED)
- 9dd6cb79 `docs(95-06)` tested sub-path examples for nginx, Traefik and Caddy (GREEN)

No file under `triggarr/`, none of conftest, envs, flows, proxies and none of plan 95-05's files changed (own-commit check printed OK).

## Verification (observed)

- `docker build -t triggarr:local .` then both modules together on `triggarr:local` (image ID checked): `38 passed, 2 xfailed, 1 warning in 58.77 s` (0 failed, 0 errors, 0 skipped). Traefik/Caddy module alone: `16 passed, 2 xfailed`; sub-path module alone: `22 passed`.
- `uv run ruff check triggarr/ tests/`: all checks passed. `uv run pytest tests/ -x -q`: 4774 passed, 1 skipped.
- Cleanup scoped to session id 38dc7843f426 (`E2E_SESSION_RECORD`): 0 containers, 0 networks.
- Acceptance greps run: Traefik static non-comment `insecure` 0, `trustedIPs` 0; `http://triggarr:8484` in the dynamic file 1; Caddyfile `reverse_proxy triggarr:8484` 1, non-comment `trusted_proxies` 0; `proxy_pass http://triggarr:8484/;` 1; `stripPrefix` 2; `handle_path /triggarr/*` 1; `ROOT_PATH=/triggarr` 1 in each of the three sub-path files. `caddy validate` on both Caddyfiles with the pinned image: Valid configuration.
- Only in CI, not run here: the CI browser job's invocation of these modules with the pinned browser image.

## Machine-readable lines

R3_REAL_PROXY: confirmed (nginx, Traefik and Caddy, each proxy removing the prefix: test_subpath_browser_login_save_logout, test_subpath_public_pages_and_assets, test_subpath_unauthenticated_redirect_keeps_the_prefix, test_subpath_slash_redirect_keeps_the_prefix, test_subpath_cookie_is_secure_with_root_path, test_subpath_cross_site_post_is_refused, test_subpath_limiter_counts_each_client_separately, all passing for subpath-nginx, subpath-traefik and subpath-caddy)
R3_UNSTRIPPED_OBSERVATION: GET /triggarr/health with no prefix removal answers 401 (test_subpath_unstripped_prefix_observation), as Phase 94 observed in process
M20_TRAEFIK: reproduced (test_untrusted_browser_login_still_works[traefik-chromium], xfail strict; cause pinned by test_untrusted_login_form_posts_to_plain_http[traefik])
M20_CADDY: reproduced (test_untrusted_browser_login_still_works[caddy-chromium], xfail strict; cause pinned by test_untrusted_login_form_posts_to_plain_http[caddy])
R7_REAL_PROXY_TRAEFIK_CADDY: not forged here; the limiter tests use two real source addresses and pass for both proxies (each client has its own allowance when trusted)

## Documented settings

- Traefik and Caddy: none needed beyond the shipped files. No trust setting is added (both overwrite client-sent forwarded headers) and both keep the original Host by default.
- Traefik: `entryPoints.websecure.http.aliasHeadersStrategy: delete` in `traefik-static.yml`. Not needed for any test; added because Traefik 3.8.0 logs a warning that header-name aliases (for example `X_Forwarded_For`) are forwarded as is. Triggarr does not read aliases, so this is hardening only. The tests ran with it in the file.
- Sub-path: Triggarr must start with `ROOT_PATH=/triggarr` and the proxy must remove the prefix (nginx trailing slash on `proxy_pass`, Traefik `stripPrefix`, Caddy `handle_path`). Written into each file's header. Nothing beyond that was required.

## Reproduced items

**M20 (same item as plan 95-05): an HTTPS proxy not listed in TRUSTED_PROXY_IPS leaves a browser unable to sign in.** Now reproduced behind nginx, Traefik and Caddy.
- Tests: `tests/compat/test_matrix_traefik_caddy.py::test_untrusted_browser_login_still_works[traefik-chromium]` and `[caddy-chromium]` (xfail strict, `REPRODUCED M20`).
- What a person sees: the sign-in page loads over HTTPS but its form posts to `http://<host>:<port>/login`; the browser gets a plain-HTTP-to-HTTPS-port error and stays signed out (the page title after submit is empty). Listing the proxy in `TRUSTED_PROXY_IPS` fixes it. Server-side sign-in works. Blocks sign-in in that setup; classification belongs to plans 95-08 and 95-09.
- Passing related pins: `test_untrusted_cookie_is_not_secure` and `test_untrusted_clients_share_one_allowance` for both proxies.
- Exposure: none, urgent stop not triggered.

No sub-path item reproduced (R3 holds behind real proxies).

## Urgent items fixed

None. No 95-06-URGENT.md exists.

## Deviations from Plan

**1. [Rule 1 - Bug in plan] Untrusted browser sign-in does not work (M20)**
- **Found during:** Task 1 gate. **Planned:** `test_untrusted_browser_login_still_works` passes. **Actual:** fails behind Traefik and Caddy as behind nginx.
- **Fix:** marked xfail strict with `REPRODUCED M20` (carry-forward instruction: same id as 95-05).
- **Cost if wrong:** if plans 95-08/95-09 change the product behavior, the strict markers flip to failures and must be removed.
- **Commit:** 2cfbea86

**2. [Rule 2 - Added test]** `test_untrusted_login_form_posts_to_plain_http` per row pins the M20 cause (module has 18 tests, not 16; parametrized over 2 rows, 9 per row).
- **Cost if wrong:** none.

**3. [Rule 1 - Plan constants]** Wrong form sign-ins count as 200 and are refused as 429; the shared flow helpers already use `flows.COUNTED`/`flows.REFUSED`, so no plan 401 appears in these tests.

**4. Acceptance counts:** the Traefik gate selects 9 tests (8 pass+1 xfail), the combined Traefik/Caddy module 18 (16 passed, 2 xfailed), sub-path 22.

**5. Hardening setting added** to `traefik-static.yml` (`aliasHeadersStrategy: delete`), see Documented settings.

## Assumption Drift (advisory)

- **Found during:** Task 1. **Planned:** untrusted proxy still lets a browser sign in. **Actual:** it does not (M20), behind all three proxies. **Cost if wrong:** low; pinned by passing tests.

## Known Stubs

None.

## Threat Flags

None. No dashboard or API in either proxy file (Traefik has none, Caddy `admin off`); no trust-all setting.

## Self-Check: PASSED

All eight created files exist and the six commits above are on `phase-95-compatibility-verification`.
