---
phase: 95-compatibility-verification
plan: 05
subsystem: testing
tags: [compat, nginx, swag-style, reverse-proxy, host-header]
requires: [95-03]
provides:
  - "docs/reverse-proxy/nginx.conf, nginx-host-rewrite.conf, swag-style.conf, swag-style-custom-port.conf"
  - "tests/compat/test_matrix_nginx.py: 24 tests over four nginx rows on the built image"
affects: [95-08, 95-09, 95-10, 95-12]
key-files:
  created:
    - docs/reverse-proxy/nginx.conf
    - docs/reverse-proxy/nginx-host-rewrite.conf
    - docs/reverse-proxy/swag-style.conf
    - docs/reverse-proxy/swag-style-custom-port.conf
    - tests/compat/test_matrix_nginx.py
  modified: []
key-decisions:
  - "An untrusted HTTPS proxy breaks browser sign-in (form posts to http://); recorded as reproduced item M20, not fixed here"
  - "nginx's default Host handling breaks browser sign-in because the form posts to the upstream name, not because of a 403"
requirements-completed: []
completed: 2026-12-02
---

# Phase 95 Plan 05: nginx example configs and nginx matrix rows Summary

Four tested nginx example files ship in `docs/reverse-proxy/`, and 23 of 24 tests in `tests/compat/test_matrix_nginx.py` pass through real nginx in front of the built image (1 xfailed: reproduced item M20); the recommended Host-forwarding file and the SWAG-style custom-port file both support browser sign-in, Settings save, sign-out, a Secure cookie, cross-site refusal and a separate sign-in allowance per client.

## Commits

- b3f80945 `test(95-05)` nginx row with Host forwarded (RED: example file missing)
- bf805d9a `docs(95-05)` tested nginx example with Host forwarded (GREEN; includes the M20 marker)
- f03914ad `test(95-05)` nginx row with default Host handling (RED)
- 5f309d6c `docs(95-05)` tested nginx default-Host example and observations (GREEN)
- 64f8503d `test(95-05)` SWAG-style nginx rows (RED)
- 1e7dcdec `docs(95-05)` tested SWAG-style nginx examples for port 443 and for other ports (GREEN)

No file under `triggarr/` and none of conftest, envs, flows, proxies changed (own-commit check passed).

## Verification (observed)

- Whole module on `triggarr:local` (built from the current tree, image ID checked): `23 passed, 1 xfailed, 1 warning in 32.29 s`; 0 failed, 0 errors, 0 skipped.
- `uv run ruff check triggarr/ tests/`: all checks passed. `uv run pytest tests/ -x -q`: 4774 passed, 1 skipped.
- Cleanup scoped to session id ef32cdae55a7 (the full-module run with `E2E_SESSION_RECORD`): 0 containers and 0 networks.
- Acceptance greps run: swag-style `Host $host` count 1, resolver 1, custom-port `Host $http_host` 1, non-comment diff between the two SWAG files 2 lines, `Version 20` 0 in both; nginx-host-rewrite has 0 non-comment `proxy_set_header Host` lines and 0 `X-Forwarded-Host`.
- Only in CI, not run here: the CI browser job's invocation of this module with the pinned browser image.

## Machine-readable lines

HOST_REWRITE_DEFAULT: fails-unreachable-form-action (neither 403 nor works-by-default; see deviation 1)
R11_HOST_REWRITE: wrong-address https://triggarr:8484/login (the upstream name, scheme https; test_nginx_host_rewrite_slash_redirect_observation)
R7_REAL_PROXY: confirmed (test_nginx_trusted_browser_login_save_logout and test_nginx_host_rewrite_forged_forwarded_host_does_not_change_the_outcome both pass)
SWAG_NONSTANDARD_PORT: confirmed-403 for a direct POST with the browser's Origin; a real browser fails earlier because the form posts to https://127.0.0.1/login (port dropped), see deviation 2

R11 for the supported setup (Host forwarded, trusted): `test_nginx_trusted_slash_redirect_stays_on_the_public_address` passes, so `/login/` leads to `<base>/login` with the https scheme and the public port. Not marked.

## Documented settings

- Host must reach Triggarr with its port: `proxy_set_header Host $http_host;`. Carried by `docs/reverse-proxy/nginx.conf` (proved by the nine Task 1 tests) and, for SWAG-style nginx on a port other than 443, by `docs/reverse-proxy/swag-style-custom-port.conf` (five proving tests: `test_swag_custom_port_browser_login_save_logout`, `_cookie_is_secure`, `_cross_site_post_is_refused`, `_slash_redirect_stays_on_the_public_address`, `_limiter_counts_each_client_separately`).
- Negative cases pinning the defaults: `test_nginx_host_rewrite_browser_sign_in_default_behavior` (nginx default) and `test_swag_style_default_file_on_a_nonstandard_port_browser_sign_in_behavior` (`Host $host` on a non-standard port). Fixed by the setting above; no marker, no product change.
- SWAG-style on port 443 works with `swag-style.conf` as is: `test_swag_style_standard_port_sign_in_and_state_change` (sign-in, Secure cookie, `POST /settings/security` accepted with 303) and the cross-site refusal.

## Reproduced items

**M20: an HTTPS proxy not listed in TRUSTED_PROXY_IPS leaves a browser unable to sign in.**
- Test: `tests/compat/test_matrix_nginx.py::test_nginx_untrusted_browser_login_still_works` (xfail strict, `REPRODUCED M20`).
- What a person sees: the sign-in page loads over HTTPS; the form's action is built as `http://<host>:<port>/login` (the scheme Triggarr detected), so submitting posts plain HTTP to the HTTPS port and nginx answers "400 The plain HTTP request was sent to HTTPS port". The person cannot sign in.
- Blocks sign-in: yes, in a proxy setup that omits `TRUSTED_PROXY_IPS`. The README says only that the cookie is not marked Secure and the limit is shared, and does not mention this. Server-side sign-in itself works (a direct POST answers 303), and listing the proxy fixes it, so a documented setting exists; classification (documentation versus product change) belongs to plans 95-08 and 95-09. Related pins that pass: `test_nginx_untrusted_login_form_posts_to_plain_http`, `test_nginx_untrusted_slash_redirect_observation` (Location `http://<host>:<port>/login`), cookie not Secure, one shared allowance.
- Exposure: none (nothing readable without signing in, no bypass), so the urgent stop did not trigger.

## Urgent items fixed

None. No 95-05-URGENT.md exists.

## Deviations from Plan

**1. [Rule 1 - Bug in plan] nginx's default Host breaks sign-in by an unreachable form action, not by a 403**
- **Found during:** Task 2 gate (the browser POST never produced a response)
- **Issue:** Research (A11) predicted a 403 from the Origin check. Triggarr builds the form target from the Host it receives, so with Host rewritten the form posts to `https://triggarr:8484/login`, which a browser cannot reach; the app never sees the request. A POST sent directly with the public Origin is refused 403 (R7 test).
- **Fix:** The default-behavior test pins the form action, the failed POST request and the absent session cookie and log line; the file's header states the observation and the one-line fix. Recorded as `fails-unreachable-form-action` instead of the two planned values.
- **Cost if wrong:** Plan 95-08 reads a third value for the line; the supported-with-a-setting conclusion is unchanged.
- **Commit:** 5f309d6c

**2. [Rule 1 - Bug in plan] SWAG default file on a non-standard port: the browser fails before the Origin check**
- **Found during:** Task 3 gate (no response event for the browser POST)
- **Issue:** Same mechanism as deviation 1 (form action at `https://127.0.0.1/login`, standard port, nothing listening). The predicted 403 holds only for a POST that carries the browser's Origin.
- **Fix:** The negative test asserts the form action, the failed browser POST, no cookie, and a direct POST with the browser's Origin answered 403.
- **Cost if wrong:** None for later plans.
- **Commit:** 1e7dcdec

**3. [Rule 3 - Blocking] The swag-style limiter test sends its own sequence**
- **Issue:** On the non-standard published port the runner's wrong sign-ins with a browser Origin are refused 403 before they count, so `flows.check_limiter_buckets` cannot be used on this row.
- **Fix:** The test repeats the `expected_limiter_sequence(expect_shared=False)` sequence with the headers of a browser on port 443 (`Host: localhost`, `Origin: https://localhost`); the second client still goes through the network. Same answers expected and observed. No shared file changed.
- **Cost if wrong:** None.
- **Commit:** 1e7dcdec

**4. [Rule 1 - Bug in plan] A wrong form sign-in answers 200, not 401** (carry-forward from 95-03 and 95-04): the API-key-client test uses `flows.COUNTED`.

**5. Added tests:** `test_nginx_untrusted_login_form_posts_to_plain_http` (cause of M20); the untrusted cookie test checks the sign-in response only, since a browser cannot complete that sign-in. The module has 24 tests, not 23.

**6. Process note:** several test-file edits were made through short Python scripts in Bash; the hook did not block them and every result was verified by a test run.

## Assumption Drift (advisory)

- **Found during:** Tasks 1 to 3. **Planned:** untrusted proxy still lets a browser sign in; default Host gives a 403; SWAG on another port gives a 403. **Actual:** all three fail in the browser because the form action is built from the detected scheme and Host. **Why:** see deviations 1 and 2 and M20. **Cost if wrong:** low; observations are pinned by passing tests.

## Known Stubs

None.

## Threat Flags

None. No example file mentions trusting all addresses or recommends `X-Forwarded-Host`; `swag-style*.conf` forward that header as SWAG's conventions do, and the product ignores it (R7 confirmed).

## Self-Check: PASSED

The four config files and the test module exist and the six commits above are on `phase-95-compatibility-verification`.
