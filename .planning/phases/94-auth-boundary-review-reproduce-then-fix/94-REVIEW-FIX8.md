---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-07T01:11:00Z
depth: standard
review_range: 215d100ee5c5b5fc8fa67e590362c8bfa9c158a8..e7ffbd46a1a38359e6ef5f8dfd84bfc85e93c36c
greptile_4764909827_resolved: true
greptile_4819469670_resolved: true
files_reviewed: 24
files_reviewed_list:
  - triggarr/web/urls.py
  - triggarr/web/routes.py
  - triggarr/web/middleware.py
  - triggarr/templates/base-auth.html
  - triggarr/templates/base.html
  - triggarr/templates/dashboard.html
  - triggarr/templates/login.html
  - triggarr/templates/reset.html
  - triggarr/templates/settings.html
  - triggarr/templates/setup.html
  - triggarr/templates/partials/activity_rail.html
  - triggarr/templates/partials/app_card.html
  - triggarr/templates/partials/connection_pill.html
  - triggarr/templates/partials/health_summary.html
  - triggarr/templates/partials/history_results.html
  - triggarr/templates/partials/log_viewer.html
  - triggarr/templates/partials/migration_banner.html
  - triggarr/templates/partials/security_password.html
  - triggarr/templates/partials/stats_row.html
  - tests/test_app_path.py
  - tests/test_boundary_proxy.py
  - tests/test_root_path.py
  - tests/test_same_origin_pages.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 2
  info: 2
  total: 4
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 8)

**Reviewed:** 2026-12-07T01:11:00Z
**Depth:** standard
**Files Reviewed:** 24
**Range:** `215d100ee5c5b5fc8fa67e590362c8bfa9c158a8..e7ffbd46a1a38359e6ef5f8dfd84bfc85e93c36c` (0d29b609, f2a95b42, 01aaa303, 3d39621d, e7ffbd46)
**Status:** issues_found (two WARNING, two Info; no BLOCKER)

## Summary

The range makes three changes:
- It adds `triggarr/web/urls.py` (`app_path`) and switches every template, handler redirect and `HX-Redirect` header to same-origin paths. These are the cherry-picks of 9f7110cb, d0c4ead1 and b8319293.
- It normalizes `X-Forwarded-For` entries in `_forwarded_host` before the untrusted-proxy check (3d39621d).
- It adds rendered-page regression tests (e7ffbd46).

**Greptile 4764909827 (P1) is resolved.**
- The `routes.py` part of the cherry-pick contains only the import, the `templates.env.globals["app_path"]` registration and the 17 `url_for` call sites. Every #75 addition around them is intact: the `credential_basis` checks, the 401 refusals, the instance-list token and the remove-instance `HX-Redirect`.
- `grep url_for|request.base_url|str(request.url` over `triggarr/` finds no remaining call in any handler or template. The only hits are docstrings, `security.py`'s scheme check and `base.html`'s `request.url.path`, which is a path used for the nav highlight.
- Every `RedirectResponse` and `HX-Redirect` in `routes.py` uses `app_path(...)` or `_safe_next_url(...)`, and both return root-path-prefixed paths. The two middleware redirects (`middleware.py:304,345`) were already `f"{root_path}/..."` paths.
- `app_path` uses `app_root_path` (falling back to `root_path`), as Starlette's `url_for` does. It strips a trailing slash and collapses a leading `//`, so it can never produce a scheme-relative address.
- The navigation highlight still selects exactly one entry with and without `/triggarr`. I checked this with a scratch probe of the dropped Phase 95 `test_nav_highlight_is_the_same_with_and_without_a_sub_path` logic: 6/6 passed.

**Greptile 4819469670 / Codex 59d777e4 F001 is resolved for what was reported (a port or brackets).**
- `_forwarded_host` matches uvicorn 0.54 `_parse_host_port` on the bracket path: no closing `]` returns the value unchanged, `]` followed by something other than `:` returns the value unchanged, and `]:anything` returns the bare host. It also matches on the one-colon path for every decimal port.
- The warning still fires for a genuinely untrusted peer: `test_untrusted_peer_gets_one_warning` and the new `test_untrusted_peer_with_port_form_still_gets_a_warning` pass on both parsers.
- The docstring's blind spot ("a proxy that lists its own address in the header looks trusted") still holds. It now also covers the address written with a port, which is the same blind spot.
- `test_source_reads_x_forwarded_for_on_exactly_one_line` still passes: there is one `headers.get("x-forwarded-for")` line.
- One adjacent parity gap remains (WR-01): a request with more than one `X-Forwarded-For` header line.

**Do the new tests fail without the fixes?** I confirmed both claims in scratchpad copies (`git archive`). I checked that each copy imported its own `triggarr` package, not the repo's:
- **Templates from 215d100e, everything else at e7ffbd46:** all 14 page cases fail (8 in `test_same_origin_pages.py`, 6 in `test_web.py::test_signed_in_pages_use_same_origin_paths`).
- **`_forwarded_host(entry)` replaced with `entry.strip()`:** exactly 8 cases fail, `test_trusted_peer_with_port_or_bracketed_ipv6_gets_no_warning` × 4 forms × 2 parsers. The other 23 pass.
- **All handler redirects reverted to absolute `str(request.url_for(...))`** (templates left on `app_path`): the whole suite still passes. That is 3635 + 1203 passed; the one failure is `test_repository_hygiene`, which also fails in an unmodified archive copy because the copy has no `.git`. See WR-02.

**Secrets.** No new log call. The existing warning logs only `request.client.host`. No token, password, API key or header value is logged. The one case where the logged address comes from the header is noted under WR-01.

Commands run:
- `.venv/bin/ruff check triggarr/ tests/`: all checks passed.
- `.venv/bin/python -m pytest tests/ -q` at e7ffbd46: 4841 passed, 1 skipped.
- Scratchpad probes as described above. I did not use `uv run` or `UV_PROJECT_ENVIRONMENT`. `.venv` still resolves `triggarr` to `/Users/julianamacbook/triggarr/triggarr/__init__.py`. No repository file was changed apart from this report.

Convention checks: no JS/TS files are in scope, so the rule packs do not apply.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A trusted proxy that adds a second `X-Forwarded-For` header line still gets a false "untrusted proxy" warning, and the warning names the end user's address

**File:** `triggarr/web/middleware.py:251-255`
**Issue:** uvicorn reads every `X-Forwarded-For` header line and joins them with `", "` (`ProxyHeadersMiddleware.__call__`, `b", ".join(x_forwarded_for_values)`). It then picks the right-most untrusted entry of the joined list. `request.headers.get("x-forwarded-for")` returns only the first line. Some proxies add their own line instead of extending an existing one; HAProxy `option forwardfor` does this. Behind such a proxy, when the request already carries a forwarded header (for example from a CDN), uvicorn sets the client to an entry from the second line. That entry is never in the set this check builds, so the warning fires for a correctly configured, trusted proxy. This is the same harm 3d39621d set out to remove. Two further effects:
- The message names `peer=<the end user's forwarded address>` and tells the operator to add that address to `TRUSTED_PROXY_IPS` "only if it is your own reverse proxy". That is misleading.
- The logged address came from the header, which contradicts the docstring's "never logged".

Reproduced on a real server, both parsers: trusted peer `127.0.0.1`, headers `X-Forwarded-For: 198.51.100.9` and `X-Forwarded-For: 203.0.113.7` as two lines. Result: one warning, `untrusted_proxy_forwarded_headers peer=203.0.113.7`. The same two values on one line give no warning. This was already the case at 215d100e. It is not a regression, but the fix claims parity with uvicorn's parsing and does not have it here.
**Fix:** Read all lines, the way uvicorn does, and keep the single-read-site test meaningful:
```python
value = ", ".join(request.headers.getlist("x-forwarded-for"))
```
Update `test_source_reads_x_forwarded_for_on_exactly_one_line` to match `getlist(` as well as `get(`; it currently matches only `headers.get(`. Add a `test_boundary_proxy.py` case with a list of two header tuples for a trusted peer.

### WR-02: Nothing in #75 pins the handler redirects to same-origin paths; the dropped Phase 95 test was the only guard

**File:** `triggarr/web/routes.py:818-824, 1016, 1105, 1267, 1502-1508, 1918, 1935, 1976, 2025, 2163, 2194, 2312, 2334, 2732-2733`; tests absent
**Issue:** I made every handler redirect absolute again by shadowing `app_path` in `routes.py` with `str(request.url_for(...))`. The full #75 suite still passes:
- `test_web.py:262` and `:1580` use `.endswith("/settings")`.
- `test_boundary_realserver.py:193` compares only `httpx.URL(location).path`.

The redirect that matters most for the P1 is `reset_confirm_post`. It sets a fresh session cookie and redirects to the dashboard. Behind an unlisted HTTPS proxy, an absolute redirect would send the browser to `http://<upstream>/` with that cookie, and the cookie is not `Secure`, because the app believes the request is plain HTTP. The code is correct today; the gap is that a later edit could reintroduce the problem unnoticed. Two Phase 95 tests guarded against this, and both were dropped in the pick:
- `test_m20_redirects_stay_on_the_page_origin` asserted exact `Location` and `HX-Redirect` values for sign-in, sign-out, setup, the signed-in login page, security save and remove-instance.
- `test_m20_handlers_and_signed_out_templates_no_longer_call_url_for` was a source scan.
**Fix:** Add to `tests/test_same_origin_pages.py`, behind the same `http://triggarr-upstream:9696` base URL with `root_path` in `["", "/triggarr"]`:
1. Exact-`Location` assertions (`== root_path + "/..."`) for `/login` POST, `/logout`, `/setup` GET/POST when configured, `/login` GET with a session, `/settings/security`, `/settings` (stale, rejected and success) and `/reset/confirm` POST (both the dashboard and the login branch). Add an exact `HX-Redirect` assertion for remove-instance.
2. A source scan asserting that no non-comment line in `triggarr/web/*.py` (except `urls.py`) or `triggarr/templates/**` contains `url_for(` or `request.base_url`. This is the Phase 95 `test_m20_templates_and_handlers_no_longer_call_url_for`, and it runs without the compat fixtures.

## Info

### IN-01: `_forwarded_host` accepts a slightly different set of ports from uvicorn's `int(port)`

**File:** `triggarr/web/middleware.py:230-232`
**Issue:** `port.isdigit()` and `int(port)` disagree on some unusual inputs:
- `"²"` passes `isdigit` but `int` rejects it.
- `"+443"`, `"4_43"` and `" 443"` pass `int` but fail `isdigit`.

For these forms the check and uvicorn normalize differently. Every divergence only produces an extra warning or follows the documented blind spot; none can hide a warning for a peer whose address is absent from the header. Only a hand-crafted header can produce them, so this is advisory. The docstring's "the way uvicorn does" is slightly stronger than the code.
**Fix:** Mirror uvicorn exactly: `try: int(port); return host` / `except ValueError: return value`. Alternatively, soften the docstring to "for decimal ports".

### IN-02: Some page states are covered only by the host-string check, and the prefix is not checked in JS strings or `data-` attributes

**File:** `tests/test_same_origin_pages.py:21-39`
**Issue:**
- `_ADDRESS` does not match `data-base-url` (log viewer), the `htmx.ajax(...)` strings (changelog, API-key regenerate) or `hx-put`/`hx-patch`. For these, only `"triggarr-upstream" not in html` applies. That check catches an absolute address but not a dropped `/triggarr` prefix.
- The migration banner (`hx-delete` dismiss) and the tag-autocomplete inputs are not rendered by the `test_app` fixture states, so they have no rendered coverage.

The dropped Phase 95 suite enumerated these states (`_settings_states`, `_history_states`, the migration-notice test).
**Fix:** Extend `_ADDRESS` to `data-base-url` and to `htmx.ajax('VERB', '...')` string arguments. Add a dashboard state that has the migration notice showing.

## Set aside (needs ruling)

### SA-01: The trailing-slash redirect still builds an absolute `http://` address behind an unlisted HTTPS proxy

**Where:** Starlette `redirect_slashes` (pinned by `tests/test_boundary_realserver.py:483-492`, `test_slash_redirect_location_is_absolute_from_host`)
**Why excluded:** The scope note says the Phase 95 fix (95-16) was deliberately not brought into #75.
**Effect if left as is:** A user who types or bookmarks a URL with a trailing slash (`/login/`, `/reset/confirm/`) behind an unlisted HTTPS proxy is sent to `http://<upstream>/...`. Forms no longer post to trailing-slash paths, so no token or password is carried by an app-generated request.
**Needs:** Ruling from the owner: confirm this is deferred to Phase 95 and not needed in #75.

---

_Reviewed: 2026-12-07T01:11:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** fixed in `00c89598`. The check now reads every X-Forwarded-For line. Real-server tests cover a trusted and an untrusted peer sending two lines, under both parsers. Without the change the trusted case fails.
- **WR-02:** fixed in `5fb1367f`. The new tests check that the login, logout and reset-confirm redirects are same-origin paths, with and without a sub-path. A source scan also checks that no handler or template builds an absolute in-app address. All 7 tests fail on the 215d100e routes and templates.
- **IN-01, IN-02:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule.
- **SA-01 (trailing-slash redirect, 95-16):** stays in Phase 95 as planned. It is presented to the owner for confirmation with the #75 acceptance request.
