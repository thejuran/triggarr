---
phase: 95-compatibility-verification
reviewed: 2026-12-07T03:30:08Z
depth: standard
review_range: 0aa4181a70f4477880b2d89a268b993fa87dbf2b..5a6c1bf86d79faad71f91f87dd673f9bb5b33873
codex_0aa4181a_f001_resolved: true
files_reviewed: 4
files_reviewed_list:
  - docs/reverse-proxy/subpath-nginx.conf
  - tests/compat/test_matrix_subpath.py
  - .github/workflows/ci.yml
  - tests/test_github_workflows.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 95: Code Review Report (FIX3, review after the Codex 0aa4181a F001 fix)

**Reviewed:** 2026-12-07T03:30:08Z
**Depth:** standard
**Files Reviewed:** 4
**Status:** issues_found (Info only)

Scope: `git diff 0aa4181a..5a6c1bf8 -- docs tests .github triggarr`. That covers commits `477844d7` (the nginx fix and the new matrix test) and `f529b995` (the pinned minimum in the workflow test). `5a6c1bf8` changes only `.planning/` (FIX2 disposition and Codex evidence), so it adds nothing to this range. I read its FIX2 section only to confirm what the author claimed.

Docker was not run. The matrix test was judged statically. The claim that it fails without the fix (`https://127.0.0.1/triggarr/`) and passes with it was not reproduced.

## Summary

**Codex `0aa4181a70f4:a1:F001` is resolved.**

- **Without the fix:** `return 301 /triggarr/;` gives nginx a Location that starts with `/`. With `absolute_redirect` on (the default), nginx's header filter rewrites it as `https://<server name or Host>:<listening port>/triggarr/`, and `port_in_redirect` drops `:443`. Behind a published port such as 8443 -> 443, the browser is sent to port 443.
- **With the fix:** `absolute_redirect off;` sends the relative `/triggarr/` unchanged. The browser resolves it against the address it actually used, so the redirect can no longer leave that address. The same change also covers `server_name_in_redirect` and the host-name half of the problem.
- The new comment in the file describes this accurately.

**The other examples have no redirect with the same flaw.**

- `nginx.conf`, `nginx-host-rewrite.conf`, `swag-style.conf` and `swag-style-custom-port.conf` contain no `return`, `rewrite` or `error_page` redirect, and no `location` whose implicit trailing-slash redirect could fire. Each has a single `location /`.
- The two SWAG files' `proxy_redirect http:// $scheme://;` only rewrites absolute upstream Locations. Its result does not start with `/`, so nginx does not make it absolute.
- The Caddy `redir /triggarr /triggarr/` sends the relative Location as written.
- Traefik does not redirect the bare prefix. `PathPrefix(`/triggarr`)` plus `stripPrefix` forwards it as `/`. That behaviour is backlog item 95-REVIEW IN-03 and is unchanged here.
- `README.md` contains no inline nginx sub-path snippet that could repeat the bug. It points to the shipped file.

**The hop loop is sound for all three rows.** The client is `flows.http_client()`: no redirects followed, no certificate check, fresh cookies. `base_url` is `https://127.0.0.1:<Docker-assigned port>/triggarr` (`tests/compat/envs.py:353`). The proxies listen on 443 (`proxies.HTTPS_PORT`), so the published port and the listening port always differ, which is what the test needs.

Expected chains (the app's unauthenticated HTML redirect target is pinned by `test_subpath_unauthenticated_redirect_keeps_the_prefix`):

- **nginx:**
  1. `/triggarr` returns 301 `/triggarr/`.
  2. Proxied as `/`, the app returns a redirect to `/triggarr/login`.
  3. That page returns 200.
- **Caddy:** the same chain, through `redir` and then `handle_path`.
- **Traefik:** `/triggarr` is forwarded as `/`. The app redirects to `/triggarr/login`, which returns 200.

Each hop is resolved with `urljoin` against `response.request.url`. That is correct for both relative and absolute Locations. Each hop's scheme and netloc are compared with the public address, port included.

- **Without the fix,** nginx's first hop resolves to `https://127.0.0.1/triggarr/`. Its netloc is `127.0.0.1`, not `127.0.0.1:<port>`, so the assertion fails. This matches the author's report.
- **The redirect limit** of 5 is generous for a 2-hop chain. The `for`/`else` is correct: `pytest.fail` runs only if every one of the 5 responses was a redirect.
- **The final check** that the end state is 200 runs outside the `with` block, on the last response. This is fine for httpx, because the status is already read.
- **It cannot pass vacuously** on any row as shipped. An unauthenticated `GET /` always redirects, so every row makes at least one hop and the netloc assertion runs. See IN-01 for making that explicit.
- **Test placement:** the new test is placed before `test_subpath_limiter_counts_each_client_separately`. It only issues GETs, so it does not use up the sign-in allowance that the limiter test exhausts.

**The minimum of 84 matches the collected count.** `.venv/bin/python -m pytest tests/compat --collect-only -q` collects 84 tests: the 81 from before plus the new test across 3 rows. `ci.yml:491` and `COMPAT_MATRIX_MIN_TESTS` (`tests/test_github_workflows.py:713`) agree, and `test_compat_matrix_*` asserts the literal `("compat-matrix.xml", 84)`. The gate still requires 0 skipped, 0 failures and 0 errors.

**Other checks pass.**

- `tests/test_compat_docs_in_sync.py` and `tests/test_github_workflows.py` pass (60 passed).
- `ruff check tests/compat/test_matrix_subpath.py` is clean.
- The fix adds no file, renames none, changes no tested version and drops no README needle, so the docs-in-sync contract is unaffected.
- The guide row for `subpath-nginx.conf` remains accurate.
- No secrets, logging or product code are touched.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The new test does not state its own preconditions

**File:** `tests/compat/test_matrix_subpath.py:80-91`

**Issue:** The test depends on three facts it does not assert. It is not vacuous today, but each of these could weaken it silently later:

- **At least one hop.** If a row ever answered 200 directly at `<base>`, for example after a future change that serves the dashboard to anonymous users, the loop would make no hop and the address check would never run. The test would still pass.
- **The prefix check.** `hop.path.startswith(SUBPATH_PREFIX)` also accepts `/triggarrfoo`. That is the same looseness as backlog IN-03.
- **The Location header.** A redirect without a Location raises `KeyError` instead of a readable assertion message.

**Fix:**

```python
hops = 0
...
            location = response.headers.get("location")
            assert location, f"{url} redirected without a Location"
            url = urljoin(str(response.request.url), location)
            hops += 1
            ...
            assert hop.path == SUBPATH_PREFIX or hop.path.startswith(f"{SUBPATH_PREFIX}/"), ...
...
assert hops >= 1, f"{subpath_env.base_url} answered without redirecting; the address check never ran"
```

### IN-02: `absolute_redirect off` covers only the exact `/triggarr` location

**File:** `docs/reverse-proxy/subpath-nginx.conf:24-27`

**Issue:** The directive sits inside `location = /triggarr`. Absolute redirects stay on in `location /triggarr/`, and in nginx's implicit default location for any other path.

In `location /triggarr/`, `proxy_pass http://triggarr:8484/` implies `proxy_redirect default`, that is, `http://triggarr:8484/` to `/triggarr/`. When that rewrite matches, nginx makes the result absolute with its own host and listening port, the same problem as F001.

This is not reachable with the shipped file. Host is `$http_host`, so the app never builds `http://triggarr:8484/...` Locations, and the default root has no subdirectories that would trigger a trailing-slash redirect. A user who adapts the example, for example by changing the Host line or adding a location, could bring the bug back.

**Fix:** Move `absolute_redirect off;` to the `server` block, right after the certificate lines, with the same comment. This makes every nginx-generated redirect in the example relative, and `location = /triggarr` keeps only the `return`. The new matrix test already covers either placement.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-07T03:30:08Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **IN-01, IN-02:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule. The round has no blocker or warning.

## Paired Codex pass on 9e16a853 (contract run, pre-merge a1)

- **Status:** complete on `9e16a85339b58be79ac65789b1ced5dcd8b075cf` (base `6212e471`), trusted mode. Evidence is in `codex/9e16a85339b5-pre-merge-a1.*`. The transcript is withheld.
- **Codex `9e16a85339b5:a1:F001` (low): `collect_addresses` in `tests/test_compat_regressions.py` misreads single-quoted HTML attributes.** It takes the empty double-quote capture. It was reproduced, and it is test-only: today's templates use double quotes. It goes to the backlog under the stopping rule, since a low finding is not fixed in-phase.

## Vibe-check pass 3 on 9e16a853 (deep, range `6212e471..HEAD`, `.planning/` excluded)

- **Warning: private Starlette import at `triggarr/web/urls.py:12`.** It was 95-REVIEW IN-02, and three reviewers raised it. It is fixed in `eb350fdb` (`fix(review-pass-3)`) by switching to the public `starlette.routing` import. ruff is clean, and the full suite gave 5135 passed and 1 skipped (pytest rc 0).
- **Medium: a fourth copy of the login.html error response in `routes.py`.** It is deferred as a refactor and backlogged.
- **Sub-threshold, backlogged:** the browser password-reset test has no positive wait for success after "Reset Password".
- Vibe-check's own Codex step was skipped (`phase-diff-has-uncommitted-tail`, the owner's unrelated `.planning/config.json` edit). The contract Codex pass above covers this commit.
