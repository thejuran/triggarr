# Phase 94: Boundary review verdicts

Date: 2026-12-01
Evidence gathered on commit: 2e70ea542cbd16e93024beab999342fd9f28d419

No file under `triggarr/` had changed at that commit (`git diff 51c951d5 --stat -- triggarr/` is empty). These verdicts are therefore about the unfixed code.

## Verdicts

Verdict meanings: `reproduced` means a test of the correct behavior was written, marked as a strict expected failure, and was seen failing on the unfixed code. `ruled out` means every test for the item passes and, where a browser is involved, all three engines passed. `needs deployment evidence` means a unit or real-server test cannot settle it and a Phase 95 check must.

| Row | Item | Verdict | Evidence | Settled by | Resolution |
|-----|------|---------|----------|------------|------------|
| R1 | A state-changing request with no Origin/Referer. Browsers always send Origin on a cross-site form post (the value is `null` when the referrer is suppressed) and the server refuses it with 403 in Chromium, Firefox and WebKit. The header-less case that remains is non-browser clients (API key, Basic, curl), which is allowed by design and covered by R1b. | ruled out | tests/test_boundary_origin.py::test_no_origin_no_referer_is_allowed<br>tests/test_boundary_origin.py::test_foreign_origin_rejected_on_every_mutating_method<br>tests/browser_boundary/test_browser_boundary.py::test_r1_cross_site_post_carries_origin_and_is_rejected<br>tests/browser_boundary/test_browser_boundary.py::test_r1_origin_present_even_without_referrer | - | - |
| R1b | A cross-site request that carries no Origin or Referer is accepted in all four auth modes (Forms, Basic, External, Disabled). Browsers do send `Sec-Fetch-Site: cross-site` on the cross-site post, so the information to refuse it exists. | reproduced | tests/test_boundary_sec_fetch.py::test_cross_site_post_without_origin_or_referer_is_rejected<br>tests/browser_boundary/test_browser_boundary.py::test_r1b_cross_site_post_has_sec_fetch_site_cross_site | 94-08 | fixed (5f517580, plan 94-08) |
| R2a | Exempt-path bypass by dot-segments, encoding or doubled slashes. Six real-socket probes on h11 and httptools and five in-process probes never reached the settings page. | ruled out | tests/test_boundary_realserver.py::test_path_probe_exempt_prefix_does_not_reach_settings<br>tests/test_boundary_realserver.py::test_path_probe_doubled_slash_observation<br>tests/test_boundary_realserver.py::test_path_probe_encoded_letter_resolves_to_login<br>tests/test_boundary_paths.py::test_path_probe_in_process_never_reaches_settings | - | - |
| R2b | Exempt prefixes are matched with a bare prefix test, so `/loginx`, `/login-admin`, `/healthz`, `/setup-x` and `/staticx` skip sign-in. `/resetx`, `/settings` and `/` are gated correctly. | reproduced | tests/test_boundary_paths.py::test_look_alike_paths_are_gated<br>tests/test_boundary_paths.py::test_exempt_paths_stay_public<br>tests/test_boundary_paths.py::test_public_routes_are_pinned | 94-09 | fixed (8c68baf3, plan 94-09) |
| R3 | Sub-path (`ROOT_PATH`) deployment behind a prefix-stripping proxy: public pages answer 401, the sign-in redirect lacks the prefix, setup and the reset page are unreachable. Rendered links on `/settings` already carry the prefix. | reproduced | tests/test_boundary_realserver.py::test_subpath_public_pages_reachable<br>tests/test_boundary_realserver.py::test_subpath_setup_reachable_and_redirects_prefixed<br>tests/test_boundary_realserver.py::test_subpath_unauthenticated_redirect_prefixed<br>tests/test_boundary_realserver.py::test_subpath_login_redirects_stay_in_app<br>tests/test_boundary_realserver.py::test_subpath_rendered_links_carry_prefix<br>tests/compat/test_matrix_subpath.py::test_subpath_browser_login_save_logout<br>tests/compat/test_matrix_subpath.py::test_subpath_unauthenticated_redirect_keeps_the_prefix<br>tests/compat/test_matrix_subpath.py::test_subpath_unstripped_prefix_observation | 94-09; confirmed behind real prefix-stripping proxies in Phase 95 (COMPAT-03, plan 95-06) | fixed (8c68baf3 and 6ba557b0, plan 94-09) |
| R4a | Client address behind a proxy that is not listed as trusted: all users are counted under the proxy's address, so they share one sign-in limit. This is how the configuration works, so the remedy is documentation plus a conditional warning (owner decision OD-2). | reproduced | tests/test_boundary_realserver.py::test_client_addr_untrusted_proxy_shares_one_bucket | 94-10 and 94-12 | fixed (3bcb057b, plan 94-10) and documented (plan 94-12) |
| R4b | Trusted proxy and `*` trust behave as documented: with a trusted peer the forwarded address is the limiter key; with `*` trust invented addresses make separate keys (the documented risk of that setting). | ruled out | tests/test_boundary_realserver.py::test_client_addr_trusted_proxy_uses_forwarded_address<br>tests/test_boundary_realserver.py::test_client_addr_trust_everything_allows_spoofed_keys | - | - |
| R4c | Limiter eviction in a supported configuration (direct access, and a trusted appending proxy, no `*` trust). One real address never makes more than one record (F1, F2 pass), so there is no one-address bypass. A used-up address is evicted and gets a fresh allowance once other real addresses fill the table: 4 addresses at the scaled test size, 10,000 at the production size (F3 fails, F4 shows one address short of the table is not enough). Each IPv6 address in a /64 has its own record (F5). | reproduced | tests/test_boundary_realserver.py::test_evict_trusted_proxy_many_addresses_table_full<br>tests/test_boundary_realserver.py::test_evict_direct_access_forged_headers_make_one_record<br>tests/test_boundary_realserver.py::test_evict_trusted_proxy_one_real_address_stays_one_record<br>tests/test_boundary_realserver.py::test_evict_trusted_proxy_many_addresses_one_short_of_table<br>tests/test_boundary_realserver.py::test_evict_ipv6_neighbours_each_get_their_own_record<br>tests/test_boundary_eviction.py::test_used_up_address_gets_a_new_allowance_after_being_dropped | 94-06 | fixed (mitigated; residual owner-accepted per OD-5) (c0ae769c, plan 94-06) |
| R5 | Cookie flags at every set and clear site: HttpOnly, SameSite=lax, path `/`, Secure only over HTTPS, spoofed forwarded protocol adds no Secure, logout clears with the same path. In all three browsers the cookie is HttpOnly, SameSite=Lax, and is not sent on a cross-site POST. | ruled out | tests/test_boundary_cookies.py::test_login_cookie_flags<br>tests/test_boundary_cookies.py::test_basic_signin_cookie_flags<br>tests/test_boundary_cookies.py::test_logout_clears_cookie<br>tests/test_boundary_realserver.py::test_secure_flag_behind_trusted_proxy<br>tests/browser_boundary/test_browser_boundary.py::test_r5_session_cookie_flags_and_samesite_lax | - | - |
| R6a | Security headers and CSP on normal responses. Present on `/login`, `/health`, static CSS and a 404. In all three browsers no violation fires on `/login`, `/` and `/settings`, an un-nonced inline script is blocked, and the login form cannot be framed by another site. | ruled out | tests/test_boundary_headers.py::test_headers_on_normal_responses<br>tests/browser_boundary/test_browser_boundary.py::test_r6a_csp_blocks_unnonced_inline_script<br>tests/browser_boundary/test_browser_boundary.py::test_r6a_page_cannot_be_framed_by_another_site | - | - |
| R6b | Responses generated by the sign-in and Origin middleware (login redirect, 401 JSON, Origin 403, Basic challenge) carry no security headers. | reproduced | tests/test_boundary_headers.py::test_headers_on_login_redirect<br>tests/test_boundary_headers.py::test_headers_on_401_json<br>tests/test_boundary_headers.py::test_headers_on_origin_403<br>tests/test_boundary_headers.py::test_headers_on_basic_challenge_401 | 94-10 | fixed (5e8a4e22, plan 94-10) |
| R6c | The plain 500 response carries no security headers. Its body does not expose error details (that part is correct). | reproduced | tests/test_boundary_headers.py::test_headers_on_500<br>tests/test_boundary_headers.py::test_500_body_does_not_expose_error_details | 94-10 | fixed (5e8a4e22, plan 94-10) |
| R7 | The Origin or Referer check compares against the Host header without normalizing a default port or letter case, so legitimate proxied browsers get a false 403 (10 cases). Correct refusals (`null`, userinfo, look-alike hosts, port mismatch, foreign Referer) are unaffected. | reproduced | tests/test_boundary_origin.py::test_origin_matrix_mutating_post<br>tests/test_boundary_realserver.py::test_client_addr_forwarded_host_does_not_change_origin_check<br>tests/test_boundary_realserver.py::test_client_addr_trusted_proxy_browser_post_not_blocked<br>tests/compat/test_matrix_nginx.py::test_nginx_trusted_browser_login_save_logout<br>tests/compat/test_matrix_nginx.py::test_nginx_host_rewrite_forged_forwarded_host_does_not_change_the_outcome | 94-08; confirmed behind real nginx with and without Host rewriting in Phase 95 (COMPAT-03, plan 95-05) | fixed (5f517580, plan 94-08) |
| R8 | Basic auth has no failed-attempt limit: the 11th wrong-username request is still 401, not 429. | reproduced | tests/test_boundary_basic.py::test_wrong_username_attempts_are_limited | 94-06 | fixed (f3190bf0, plan 94-06); OD-4 exception superseded in review fix round 2 (138c8717): Basic requests with a chunked body or a body over 64 KiB are refused with 413 (owner decision 2026-12-01) |
| R9 | A non-ASCII username returns 500 on the login form and on Basic auth. | reproduced | tests/test_boundary_login.py::test_non_ascii_username_is_a_normal_failure<br>tests/test_boundary_basic.py::test_non_ascii_username_is_a_normal_rejection | 94-06 and 94-07 | fixed (f3190bf0, plan 94-06; 4388c6df, plan 94-07) |
| R10 | The reset-confirm limiter differs from the sign-in limiter on purpose: one request per interval per address, no window. A 43-character random token makes guessing infeasible and a lockout would block recovery. Documented, not changed. | ruled out | tests/test_boundary_login.py::test_reset_confirm_limiter_is_one_per_interval_per_address | - | - |
| R11 | The `/login/` slash redirect used an absolute Location built from the Host header (`http://127.0.0.1:<port>/login` on a bare server). Before plan 95-16 the redirect carried the scheme and host Triggarr believed it had, which sent a browser to the wrong address behind a Host-rewriting proxy and behind an HTTPS proxy not listed as trusted; since plan 95-16 it is a path on the page's own origin and leads to the public page in every tested setup (listed proxy, Host rewritten, unlisted proxy, sub-path). | reproduced | tests/test_boundary_realserver.py::test_slash_redirect_location_is_a_same_origin_path<br>tests/test_compat_regressions.py::test_m20_slash_redirect_stays_on_the_page_origin<br>tests/compat/test_matrix_nginx.py::test_nginx_trusted_slash_redirect_stays_on_the_public_address<br>tests/compat/test_matrix_nginx.py::test_nginx_host_rewrite_slash_redirect_stays_on_the_public_address<br>tests/compat/test_matrix_nginx.py::test_nginx_untrusted_slash_redirect_stays_on_the_public_address<br>tests/compat/test_matrix_subpath.py::test_subpath_slash_redirect_keeps_the_prefix | 95-16; COMPAT-03 (nginx with Host rewriting), observed in plan 95-05 | fixed (d37bae43, plan 95-16) |

## Fail-before evidence

Commit: 2e70ea542cbd16e93024beab999342fd9f28d419

Command 1 (markers disabled, exit 1):

`uv run pytest tests/test_boundary_realserver.py tests/test_boundary_paths.py tests/test_boundary_origin.py tests/test_boundary_headers.py tests/test_boundary_cookies.py tests/test_boundary_login.py tests/test_boundary_eviction.py tests/test_boundary_basic.py tests/test_boundary_sec_fetch.py -q --runxfail -p no:cacheprovider`

`45 failed, 154 passed, 6 warnings in 24.64s`

Command 2 (markers on, same files, `-rx`, exit 0):

`154 passed, 45 xfailed, 6 warnings in 24.69s`

Tests that failed under `--runxfail`, by reproduced row (all 45 are the strict-xfail tests; nothing else failed):

- R1b: `test_cross_site_post_without_origin_or_referer_is_rejected` (Forms, Basic, External, Disabled)
- R2b: `test_look_alike_paths_are_gated` (`/loginx`, `/login-admin`, `/healthz`, `/setup-x`, `/staticx`)
- R3: `test_subpath_public_pages_reachable` (4 paths, both parsers), `test_subpath_setup_reachable_and_redirects_prefixed`, `test_subpath_unauthenticated_redirect_prefixed`, `test_subpath_login_redirects_stay_in_app`, `test_subpath_rendered_links_carry_prefix[/reset/request]` (each on h11 and httptools)
- R4c: `test_evict_trusted_proxy_many_addresses_table_full` (h11 and httptools)
- R6b: `test_headers_on_login_redirect`, `test_headers_on_401_json`, `test_headers_on_origin_403`, `test_headers_on_basic_challenge_401`
- R6c: `test_headers_on_500`
- R7: `test_origin_matrix_mutating_post` (10 cases: default port 80 or 443 and mixed case, for Origin and Referer)
- R8: `test_wrong_username_attempts_are_limited`
- R9: `test_non_ascii_username_is_a_normal_failure`, `test_non_ascii_username_is_a_normal_rejection`

Row R4a has no failing test: its test passes and shows the shared limit as the observed behavior. It is `reproduced` because the observed behavior (both forwarded addresses counted under the proxy's address) is the defect to document and warn about, per the verdict rule; there is no fail-before test for it. Its fix (a warning and documentation) is checked by tests written in plans 94-10 and 94-12.

## Browser evidence (D-06)

From plan 94-04's evidence run (`uv run python -m tests.browser_boundary.run_engines`, exit 0, 21 passed, 0 skipped, macOS arm64, Playwright 1.65.1):

- Chromium: 7 passed.
- Firefox: 7 passed.
- WebKit: 7 passed.

In all three engines a cross-site form POST carries `Origin: http://127.0.0.1:<port>` (the other site's address) and `Sec-Fetch-Site: cross-site`; with the referrer suppressed the Origin value is `null`. Same-origin sign-in and the htmx request carry `Sec-Fetch-Site: same-origin`. `ENGINE_DEVIATIONS` is empty.

Fallback decided by the owner (OD-3): the `browser-boundary` CI job is a required merge and release check and re-runs the suite on every push. If an engine cannot run in CI, that engine is added to `ENGINES_WITHOUT_CI_EVIDENCE` in tests/browser_boundary/engines.py with its Phase 95 check `COMPAT-01 (browser flows on the built image, run in <engine>)`; rows R1, R5 and R6a are then changed to `needs deployment evidence` naming that check, and the job passes without that engine. The consistency test refuses any other combination.

That record is empty today, and every engine ran on the local machine, so R1, R5 and R6a are `ruled out`. The `browser-boundary` job has not yet run on GitHub; its first run is on the phase PR. If it shows an engine cannot run in CI, the record and these three rows change together.

## Built regardless of verdict

- Basic-auth failed-attempt limit (D-01, RLIM-02, plan 94-06).
- Wrong-username counting with documented timing (D-02, RLIM-03, plans 94-06, 94-07, 94-12).
- `Sec-Fetch-Site` rule (D-03, BNDRY-02, plan 94-08).
- SA-01 check on the login form (plan 94-07).

## Severity triage (D-05)

- R1b: a cross-site request with no Origin or Referer is accepted in every auth mode; treated as potentially exploitable and not minor. Browsers send `Sec-Fetch-Site`, so the fix is small and contained (94-08).
- R2b: look-alike paths skip sign-in in the catch-all test app; whether any registered route is reachable this way was not shown, so it is treated as potentially exploitable and not minor. Fix small (94-09).
- R3: not exploitable; breaks sub-path deployments. Not minor for those users. Fix touches several files (94-09).
- R4a: not exploitable; shared limit by configuration. Minor. Fix is a warning and documentation (94-10, 94-12).
- R4c: concerns the sign-in limit; not minor in the D-05 sense. Fixed in this phase (94-06) and never sent to the backlog by an agent.
- R6b, R6c, R9: minor, non-exploitable, small fixes; fixed in this phase.
- R7: not exploitable; false refusal of legitimate users. Fix small (94-08).
- R8: exploitable (unlimited password guessing over Basic). Not minor. Fix contained (94-06).

Escalation rule: if a minor row's fix turns out to need more than its planned files, work on that row stops, the row is recorded under "Sent to the owner", and plan 94-11 (a blocking checkpoint) asks the owner to choose between fixing now and the backlog. No agent makes that choice.

### Fixed in this phase (D-05)

- R1b (94-08), R2b (94-09), R3 (94-09), R4c (94-06, mitigated; residual owner-accepted per OD-5), R6b (94-10), R6c (94-10), R7 (94-08), R8 (94-06; OD-4 exception superseded by the 413 rule, 138c8717), R9 (94-06 and 94-07).
- R4a: the conditional warning was built (94-10) and the shared-limit consequence and the remedy are documented (94-12).

### Sent to the owner (D-05)

none. Plan 94-11 reviewed the escalations on 2026-12-02 and recorded `D05_ESCALATIONS: none` in 94-OWNER-DECISIONS.md.

### Documented only

- R10 (ruled out): the reset-confirm limiter's different timing is documented in SECURITY.md (94-12), not changed.
- The username-timing difference (RLIM-03, D-02, FUT-15) is documented in SECURITY.md (94-12).

## Notes for the owner

(a) The five decisions of 2026-12-01 are recorded in 94-OWNER-DECISIONS.md:

- `SCHEME_COMPARISON: agnostic`
- `UNTRUSTED_PROXY_WARNING: detection-only`
- `BROWSER_CI: required-job-with-d06-fallback`
- `BASIC_DISCONNECT_LARGE_BODY: accepted-exception`
- `LIMITER_TABLE_RESIDUAL: accepted-documented`

(b) Limiter eviction (R4c): the test group covered direct access with forged forwarding headers and a trusted appending proxy (no `*` trust). One real address always stayed one record, so there is no single-address bypass. A used-up address did get its allowance back once other real addresses filled the table: 4 distinct real addresses at the scaled test size, 10,000 at the production size. Plan 94-06 changes the eviction rule, since the row is `reproduced`. By owner decision OD-5 the case the new rule does not close (every tracked address has used all its attempts, so a new address still pushes one out) is accepted and documented. Keying by IPv6 /64 instead of by full address would be new behavior outside this phase if the owner ever wants it.

(c) The reset-confirm limiter (R10) keeps its own timing and is documented.

(d) R11 was reproduced behind a real nginx in Phase 95 (with Host rewritten the redirect led to the upstream name, and behind an unlisted HTTPS proxy to an `http://` address) and was fixed in plan 95-16: the redirect is now a path on the page's own origin, confirmed behind real nginx (listed, Host rewritten, unlisted), Traefik, Caddy and under a sub-path.

(e) In the sub-path tests, a request with the prefix left in the path (proxy not stripping it) got 401 on `/triggarr/health`; this is recorded as an unmarked observation for the COMPAT-03 sub-path row. Phase 95 confirmed it behind real proxies: with no prefix removal `/triggarr/health` still answers 401 (`test_subpath_unstripped_prefix_observation`), while nginx, Traefik and Caddy that remove the prefix pass all seven sub-path checks (plan 95-06).

(f) The SA-01 abort-before-the-check rule was built for the login form as worded and not extended to Basic auth. A Basic sign-in whose client leaves keeps its failed-attempt unit instead. Extending the abort to Basic is a possible follow-up.

(g) Superseded in review fix round 2: the OD-4 exception (a Basic sign-in with a chunked body or a body over 64 KiB released on success without the disconnect check) no longer applies. Since 138c8717 such Basic requests are refused with 413 before any password check (owner decision 2026-12-01, CR-01 in 94-REVIEW-FIX1.md).

(h) Row R4c was fixed with least-loaded eviction. The residual the owner accepted (OD-5): a table in which every tracked address has used all its attempts still drops one record for a new address (10,000 addresses each making 10 failed attempts inside 5 minutes at the production size).

(i) Merge hold: Phase 93's PR #72 merges immediately before this phase's PR once both have passed their checks, and production is redeployed only after both are merged.

## Owner-approved deviations

BNDRY-03 says the cross-site check compares "scheme, host and port". By owner decision OD-1 (2026-12-01) the scheme is deliberately NOT compared; host and port are compared after normalization. Reason: a proxy that ends HTTPS and is not listed as trusted makes Triggarr see plain http, so comparing the scheme would refuse every form post for those users. What stays open: a page served over plain http on the same host name and port, which needs someone who can already tamper with the user's traffic. Pinned by `tests/test_middleware.py::test_post_scheme_mismatch_is_allowed`.

SCHEME_COMPARISON: agnostic

## State at phase end

Commit: 604d19b7 (last change to code under `triggarr/`, review fix round 3; later commits change only documentation, planning files and one docs test). Plan execution ended at 3f13f3f3 (last code and documentation change c2b8ceb1; verdict-table commit cb52b373); the review rounds after it are recorded in 94-REVIEW-FIX1.md, 94-REVIEW-FIX2.md, 94-REVIEW-FIX3.md and 94-OWNER-DECISIONS.md.

- Full suite (`uv run pytest tests/ -x -q`) at the verification head: 4658 passed, 1 skipped (94-VERIFICATION.md).
- `uv run ruff check triggarr/ tests/`: All checks passed!
- Local three-engine run at the verification head (`uv run python -m tests.browser_boundary.run_engines`): 21 passed (chromium 7, firefox 7, webkit 7).

Evidence only CI or Phase 95 can give (status as of PR #75 head `5da2afc0`):

- The `browser-e2e` CI job on the phase PR (BNDRY-02 "existing browser end-to-end tests pass"): observed — passed in CI run 46968974892 on PR #75 head `5da2afc0`.
- The `browser-boundary` CI job on the phase PR: observed — passed with Chromium, Firefox and WebKit in CI runs 46811740892 (`aa47940f`) and 46968974892 (`5da2afc0`); `ENGINES_WITHOUT_CI_EVIDENCE` stays empty, so R1, R5 and R6a stay `ruled out`.
- COMPAT-03 (sub-path deployment; nginx with and without Host rewriting) confirmed R3, R7 and R11 behind real proxies: observed in Phase 95 (R3 in plan 95-06, R7 in plan 95-05, R11 in plan 95-05 and fixed in plan 95-16).
- The browser-engine fallback (D-06) was not needed: `ENGINES_WITHOUT_CI_EVIDENCE` is empty and all three engines ran in CI. COMPAT-01 in Phase 95 ran the browser flows on the built image in Chromium for its own purpose, not to settle a Phase 94 row.
