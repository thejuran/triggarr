---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-07T01:45:00Z
depth: standard
review_range: e7ffbd46a1a38359e6ef5f8dfd84bfc85e93c36c..5fb1367f88493361ea5ce85d6734dcac04c335e4
fix8_wr01_resolved: true
fix8_wr02_resolved: partial
files_reviewed: 3
files_reviewed_list:
  - triggarr/web/middleware.py
  - tests/test_boundary_proxy.py
  - tests/test_same_origin_redirects.py
findings:
  critical: 0
  warning: 1
  info: 3
  total: 4
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 9)

**Reviewed:** 2026-12-07T01:45:00Z
**Depth:** standard
**Files Reviewed:** 3
**Range:** `e7ffbd46a1a38359e6ef5f8dfd84bfc85e93c36c..5fb1367f88493361ea5ce85d6734dcac04c335e4` (00c89598, 5fb1367f)
**Status:** issues_found (one WARNING, three Info; no BLOCKER)

## Summary

The range makes two changes:
- 00c89598 makes the untrusted-proxy check read every `X-Forwarded-For` header line (`",".join(request.headers.getlist(...))`). It widens the one-read-site source pin from `headers.get(` to `headers.get`, and adds two real-server tests (a trusted and an untrusted peer that each send two header lines, under both parsers).
- 5fb1367f adds `tests/test_same_origin_redirects.py`. It has exact-path `Location` tests for sign-in and sign-out (with and without `/triggarr`) and for reset-confirm (without a sub-path), an AST scan of `triggarr/**/*.py` and a regex scan of `triggarr/templates/**/*.html`.

**FIX8 WR-01 is resolved.**
- uvicorn 0.54 `ProxyHeadersMiddleware` joins every `x-forwarded-for` line with `b", "` and splits on `,` with `strip()`. The check joins with `","`, and `_forwarded_host` strips each entry, so the two produce the same entry list. Starlette and uvicorn both decode latin-1.
- With no header, `getlist` returns `[]`, the join gives `""`, and the early `return` fires, as `get()` returning `None` did before. A header line that is empty gives an empty entry in both parsers.
- For a trusted peer, uvicorn's chosen client is now always one of the entries this check builds. So the false warning and the header-sourced `peer=` value from FIX8 WR-01 are gone, and the docstring's "never logged" now holds for the multi-line case too.
- Side effect, consistent with uvicorn: an untrusted peer whose own address appears on any line (not only the first) now gets no warning. This is the documented blind spot ("a proxy that lists its own address in the header looks trusted"), now applied to every line. It is not a new gap.
- The widened pin still asserts exactly one code line reads `X-Forwarded-For` through `headers.get…`. The new comment line is skipped by `_code_lines`. The pin still cannot see `headers["x-forwarded-for"]` or a header name held in a variable; that was already true before this range.

**FIX8 WR-02 is partly resolved.**
- The reproduction FIX8 used (shadowing `app_path` in `routes.py` with `str(request.url_for(...))`) is now caught: `test_no_handler_builds_an_absolute_in_app_address` flags every `.url_for` and `.base_url` attribute.
- Both session-issuing redirects are pinned: sign-in (`routes.py:2164`) and reset-confirm (`routes.py:2733`). Setup POST also issues a session, but it answers with a page, not a redirect. Sign-out is pinned too.
- The rest of FIX8's fix item 1 was not added: setup GET/POST when configured, signed-in `GET /login`, `/settings/security`, `/settings` (stale, rejected and success), the reset-confirm login branch, and the remove-instance `HX-Redirect`. Reset-confirm is pinned only without a sub-path. Mutation probes below show that an absolute address or a dropped sub-path in those handlers still passes every test. See WR-01.
- The scan's docstring claims more than the scan checks. See IN-01.

**Do the new tests fail without the fixes?** I confirmed both claims in scratchpad copies (`git archive` of 5fb1367f), and checked that each copy imported its own `triggarr` package, not the repo's:
- **`middleware.py` from e7ffbd46:** exactly 2 of the 4 new proxy tests fail, `test_trusted_peer_sending_two_header_lines_gets_no_warning[h11]` and `[httptools]`. The untrusted two-line test passes before and after; it is a non-regression guard, as intended.
- **`routes.py` and `templates/` from 215d100e:** all 7 new redirect tests fail.
- Taken one at a time: with only `routes.py` reverted, 6 fail (all except the template scan). With only `templates/` reverted, only the template scan fails. Each scan therefore guards its own half.

**Mutation probes** (one edit per copy of 5fb1367f; the owning test files plus the `same_origin`, `root_path` and `app_path` tests were run against each):

| Mutant | Edit | Result |
|---|---|---|
| m3 | sign-out: `str(request.url.replace(path=app_path(...)))` | caught (scan + 2 sign-out tests) |
| m6 | `login.html` form action: `{{ request.url.scheme }}://{{ request.headers.host }}{{ app_path(...) }}` | caught only by the rendered-page test (`test_same_origin_pages`); the template scan misses it |
| m1 | `/settings/security` success: `f"{request.url.scheme}://{request.headers['host']}" + app_path(...)` | **survives** (`test_auth_routes`, `test_web`: 472 passed) |
| m2 | `/settings/security` success: `str(request.app.url_path_for("settings_page"))` (drops the sub-path) | **survives** (`test_auth_routes`, `test_web`: 472 passed) |
| m4 | signed-in `GET /login`: `str(URL(scope=request.scope).replace(path=app_path(...)))` | **survives** (`test_auth_routes`, `test_auth_integration`, `test_auth_middleware`: 286 passed) |
| m5 | reset-confirm login branch: scheme + `Host` header, as m1 | **survives** (`test_reset`, `test_boundary_cookies`: 213 passed) |
| m7 | remove-instance `HX-Redirect`: scheme + `Host` header, as m1 | **survives** (`test_web`, `test_removed_instance_lifecycle`: 417 passed) |

A direct probe of the scan logic on sample snippets agrees. The Python scan flags `request.url_for`, `request.base_url`, `str(request.url)`, `request.url.replace(...)` and `request.url.netloc`. It misses `request.url.scheme` combined with `request.headers['host']` or `.get("host")`, `URL(scope=request.scope)`, `request.scope["server"]`, `request.url` reached through another name (`req`, `self.request`), and a dropped sub-path (`url_path_for`, a hard-coded `"/login"`). The template regex flags `url_for(`, `request.url`, `request.url.netloc` and `request.base_url`. It misses `request.headers.host` / `request.headers['host']` and a hard-coded path.

**Secrets.** No new log call. The warning still logs only `request.client.host`, which for a trusted peer can no longer be a header-sourced value that reaches the log. No token, password, API key or header value is logged.

Commands run:
- `.venv/bin/ruff check triggarr/ tests/`: all checks passed.
- `.venv/bin/python -m pytest tests/test_same_origin_redirects.py tests/test_boundary_proxy.py -q` in the repo at 3e3d2807 (`triggarr/` and `tests/` identical to 5fb1367f): 42 passed.
- Full suite on the 5fb1367f scratch copy: 4850 passed, 1 skipped, 2 failed. The 2 failures are `test_repository_hygiene` cases, which need a `.git` directory that an archive copy does not have; `tests/test_repository_hygiene.py` passes in the repo (3 passed).
- Scratchpad probes as described above. I did not use `uv run`. `.venv` still resolves `triggarr` to `/Users/julianamacbook/triggarr/triggarr/__init__.py`. No repository file was changed apart from this report.

Convention checks: no JS/TS files are in scope, so the rule packs do not apply.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Most handler redirects are still not pinned to exact same-origin paths, so an absolute address or a dropped sub-path there passes the suite

**File:** `tests/test_same_origin_redirects.py:29-48`; unpinned redirects at `triggarr/web/routes.py:818-824, 1016, 1105, 1267, 1502-1508, 1918, 1935, 1976, 2025, 2312, 2334, 2732`
**Issue:** FIX8 WR-02's fix asked for exact-`Location` assertions for about ten handlers, plus an exact `HX-Redirect` assertion for remove-instance, all with `root_path` in `["", "/triggarr"]`. The commit pins three: sign-in, sign-out and reset-confirm (dashboard branch, no sub-path; `_reset_confirm` takes no `root_path`). The other redirects are covered only by `.endswith("/settings")`, `.endswith("/")` or `"setup=done" in location` assertions in `test_web.py` and `test_auth_routes.py`, always without a sub-path. Those assertions accept `http://<upstream>/settings` and accept `/settings` when the app is mounted at `/triggarr`.

The probes show the effect (table above): every one of m1, m2, m4, m5 and m7 passes its owning test files and the four same-origin test files. Two kinds of harm follow if such an edit lands:
- **Dropped sub-path:** behind a prefix-stripping proxy at `/triggarr`, saving the sign-in method (or settings, or removing an instance) sends the browser to `/settings` on the proxy's root. That is a 404 or a different application.
- **Absolute address:** behind an unlisted HTTPS proxy, the browser is sent to `http://<upstream>/...`. None of these responses carries a session cookie, so the harm is a broken navigation rather than a credential leak.

Neither problem exists in the code today; the gap is that a later edit would not be noticed. The new module's docstring title ("Handler redirects are same-origin paths that keep the sub-path") promises more than the tests check.
**Fix:** Add one parametrized test with `root_path` in `["", "/triggarr"]` that asserts the exact value (`== root_path + "/settings"`, `== root_path + "/login?setup=done"`, and so on) for each redirect listed under **File**, and an exact `HX-Redirect` for remove-instance. Give `_reset_confirm` a `**client_kwargs` pass-through, as `_login` has, and cover both reset-confirm branches with the sub-path. The `test_web.py` app fixtures (`test_app`, `multi_instance_app`) already build these states; the change is mostly replacing `.endswith(...)` with exact equality under both root paths.

## Info

### IN-01: The source scans are narrower than the test docstring says

**File:** `tests/test_same_origin_redirects.py:1-7, 50-84`
**Issue:** The module docstring says the scan "pins that no handler or template builds an absolute in-app address at all". The scans catch the regressions that actually happened (`url_for`, `base_url`, `str(request.url)`, `request.url.replace`, `request.url.netloc`). They do not catch an address built from `request.url.scheme` plus the `Host` header, `URL(scope=...)`, `request.scope["server"]`, or `request.url` reached through another variable name. They also say nothing about the sub-path. In templates, the m6 mutant was caught only because `login.html` is rendered by `test_same_origin_pages`. For a template that no test renders (the migration banner and tag-autocomplete states, FIX8 IN-02), the regex is the only guard, and it misses `request.headers.host`.
**Fix:** Either reword the docstring ("pins that no handler or template uses `url_for`, `base_url` or the full `request.url`"), or extend both scans to flag reads of the `host` header and `URL(` construction outside `urls.py`, for example an `ast.Subscript`/`.get` on `headers` with the constant `"host"`, and `request\.headers\b` in templates.

### IN-02: The Python scan covers the whole package and treats any `.base_url` or `request.url` as an in-app address

**File:** `tests/test_same_origin_redirects.py:52-72`
**Issue:** `_ROOT.rglob("*.py")` includes `triggarr/clients/`, `triggarr/search/` and the rest, not only `triggarr/web/`. There, `request` is typically an outbound `httpx.Request` and `.base_url` an `httpx.Client` attribute. A legitimate future line such as `self._client.base_url` in a client, or an httpx event hook that reads `request.url.host`, would fail this test even though it builds no in-app address. My snippet probe confirmed both are flagged. Nothing in the tree trips this today. FIX8's suggested scope was `triggarr/web/*.py`.
**Fix:** Limit the AST walk to `_ROOT / "web"` (plus any other module that builds responses), or exclude `triggarr/clients/`.

### IN-03: The untrusted-proxy source pin can be satisfied while a second read exists

**File:** `tests/test_boundary_proxy.py:236-245`
**Issue:** The widened `"headers.get" in lowered` match is fine for `.get(` and `.getlist(`. But the pin still counts only lines that contain both the header name and `headers.get`. A second read written as `request.headers["x-forwarded-for"]`, or as `headers.getlist(name)` with the name held in a variable, adds no hit. Then `len(hits) == 1` still passes while OD-2's "read in exactly one place" no longer holds. This predates the range; the widening was the moment to close it.
**Fix:** Count every non-comment line that contains `x-forwarded-for` in `triggarr/` (excluding docstrings, or allowing only the known docstring lines), rather than lines that also contain `headers.get`.

## Set aside (needs ruling)

### SA-01: The trailing-slash redirect still builds an absolute `http://` address behind an unlisted HTTPS proxy (carried from FIX8 SA-01)

**Where:** Starlette `redirect_slashes` (pinned by `tests/test_boundary_realserver.py:483-492`, `test_slash_redirect_location_is_absolute_from_host`)
**Why excluded:** Unchanged in this range. The FIX8 disposition keeps it in Phase 95 (95-16) and presents it to the owner with the #75 acceptance request.
**Effect if left as is:** A user who types or bookmarks a trailing-slash URL behind an unlisted HTTPS proxy is sent to `http://<upstream>/...`. No app-generated request carries a token or password there.
**Needs:** The owner's confirmation, already requested, that it stays deferred to Phase 95.

---

_Reviewed: 2026-12-07T01:45:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01:** fixed in `852ceb0b`. An AST rule now requires every `RedirectResponse` URL and every `HX-Redirect`/`Location` value in `triggarr/web` to come from `app_path`, `_safe_next_url` or the root path. The template scan now also refuses `request.headers`, `request.scope` and any use of `request.url` other than `.path`. All seven mutations in `fix9_mutate.py` are caught (m1-m7).
- **IN-01:** the template part is fixed by the same commit, and the redirect values are covered by the AST rule. The general-construct gap in the first Python scan is backlogged.
- **IN-02, IN-03:** backlogged under the stopping rule.
- **SA-01:** unchanged. It stays in Phase 95 and is presented to the owner with the acceptance request.
