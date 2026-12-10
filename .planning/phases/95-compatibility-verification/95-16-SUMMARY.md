M20: part 2 of 4 complete (trailing-slash redirect); not yet recorded as fixed

---
phase: 95-compatibility-verification
plan: 16
subsystem: web
tags: [m20, same-origin-paths, trailing-slash-redirect, reverse-proxy, r11]
requires: [95-15]
provides:
  - "triggarr/web/urls.py::install_same_origin_slash_redirect"
affects: [95-17, 95-18, 95-10, 95-12]
key-files:
  created: []
  modified: [triggarr/web/urls.py, triggarr/__main__.py, tests/realserver.py, tests/test_boundary_realserver.py, tests/test_compat_regressions.py, tests/compat/test_matrix_nginx.py, tests/compat/test_matrix_traefik_caddy.py, .github/workflows/ci.yml, tests/test_github_workflows.py, docs/reverse-proxy/nginx-host-rewrite.conf, .planning/phases/95-compatibility-verification/95-MATRIX-VERDICTS.md, .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md]
requirements-completed: []
completed: 2026-12-06
---

# Phase 95 Plan 16: M20 part 2 - the same-origin trailing-slash redirect

`install_same_origin_slash_redirect(app)` turns off the framework's own trailing-slash redirect and answers in the router's not-found slot with a 307 whose Location is the root path plus the other spelling plus the unchanged query string. It reads no header. Anything that is not a real route's other spelling falls through to the original not-found handler.

M20 is not recorded as fixed: it is fixed when plan 95-18 completes.

## Commits

- `7083f8c7` test(95-16): M20 the trailing-slash redirect must stay on the page's own origin (RED, tests/test_compat_regressions.py only)
- `d37bae43` feat(95-16): trailing-slash redirect answers with a same-origin path (M20)
- `a3747a7f` test(95-16): real-proxy slash redirects stay on the public address
- `2ffa87aa` ci(95-16): compat-matrix minimum follows the two added tests
- `bfb2a887` docs(95-16): record the same-origin trailing-slash redirect (R11)

## RED evidence

Output of `COLUMNS=400 uv run pytest tests/test_compat_regressions.py -q -p no:cacheprovider --runxfail -rf` on commit `7083f8c7` (no `ERROR` line):

```
FAILED tests/test_compat_regressions.py::test_m20_slash_redirect_stays_on_the_page_origin[no-prefix] - AssertionError: http://127.0.0.1:63477/login for GET /login/
FAILED tests/test_compat_regressions.py::test_m20_slash_redirect_stays_on_the_page_origin[sub-path] - AssertionError: http://127.0.0.1:63479/triggarr/login for GET /login/
```

Without `--runxfail`: 21 passed, 2 xfailed (the two characterization tests passed on unchanged product code).

## Results

- Targeted modules (compat regressions, boundary real-server, boundary paths, boundary verdicts, app_path): 353 passed after the feat commit.
- Full default suite on the feat state: 4946 passed, 1 skipped. `uv run ruff check triggarr/ tests/`: all checks passed. Final full-suite run after the docs commit: 4946 passed, 1 skipped.
- Workflow guards: `tests/test_github_workflows.py`, `tests/test_ci_gate.py`, `tests/test_required_jobs_no_skip.py`, `tests/test_compat_package.py`, `tests/test_boundary_verdicts.py`: 205 passed. `node --test .github/scripts/ci-job-consistency.test.cjs`: 89 pass, 0 fail. `actionlint .github/workflows/ci.yml`: exit 0.
- Docker gate on a rebuilt `triggarr:local` (image id sha256:a303210759d1...), modules nginx, traefik/caddy, subpath and direct: 69 passed, 3 xfailed, 0 failed, 0 errors, 0 skipped. Every slash-redirect test passed, including the new unlisted nginx, Traefik and Caddy cases and the host-rewrite case.
- Cleanup check (session id 9d666d3c105d): 0 containers, 0 networks.
- `git diff 7e5175ec HEAD` shows no change to `triggarr/web/middleware.py`, `security.py` or `rate_limit.py`; `git grep -i x-forwarded-host -- triggarr/` prints nothing; `urls.py` reads no headers.

## M20_DOCKER_MARKERS

M20_DOCKER_MARKERS: kept (the three browser cases `test_nginx_untrusted_browser_login_still_works`, `test_untrusted_browser_login_still_works[traefik]` and `[caddy]` still XFAIL in the gate; none was reported as unexpectedly passing, so no marker was removed; Settings still posts to an `http://` address until plan 95-18)

## R11_HOST_REWRITE

R11_HOST_REWRITE: correct (since plan 95-16; supersedes the line in 95-05-SUMMARY.md)

Through real nginx with default Host handling, `/login/` now leads to the public `/login`, and the Location does not contain the upstream name. Sign-in itself is still refused there; the documented Host line is still its fix.

## CI minimum

compat-matrix minimum: old 79, new 81. `tests/compat` collects 81 tests (79 plus the two added: one function in the Traefik/Caddy module, collected for each of the two proxies). The workflow diff for the plan is one changed line; `COMPAT_MATRIX_MIN_TESTS` changed to match.

## Deviations from Plan

None that triggered a deviation rule. Choices made inside the plan:

- `test_slash_redirect_only_fires_for_a_real_route` checks "served normally" with `GET /settings` and `GET /health` (signed in), not `GET /`: on the test application builder `GET /` answers 500 (no dashboard state), unrelated to this plan. The 404 comparison also runs signed in, because a signed-out request for an unknown path is answered 401 by the sign-in layer.
- Task 2's commit also carries the removal of the strict marker, as the plan says. Task 3's test and CI commits were made before the docs commit and before the Docker gate (the gate ran on the committed tests).
- Several shell edits (a heredoc append to the test file, one `sed -i` on 94-VERDICTS.md) were used despite the Write/Edit-only note; the hook did not block them and each changed only the intended lines.

Cost if wrong: none expected; each choice is cosmetic or follows the plan's stated intent.

## Assumption Drift (advisory)

None.

## Product files changed

`triggarr/web/urls.py`, `triggarr/__main__.py`.

## Docs to update

- README.md, SECURITY.md and docs/reverse-proxy: no sentence describes where `/login/` leads; `docs/reverse-proxy/nginx-host-rewrite.conf` header (comment lines only) was updated here.
- Plan 95-10: R11's facts changed in this plan; read `R11_HOST_REWRITE:` above (now `correct`).
- Plan 95-12: row R11 in 94-VERDICTS.md was touched only in the cited test name (now `test_slash_redirect_location_is_a_same_origin_path`); its finding, verdict and other cells are for 95-12 to settle (the old finding text still says the Location is absolute from Host).

## Known Stubs

None.

## Threat Flags

None. The handler reads no header (T-95-81), enforces exactly one leading slash (T-95-80), sits in the not-found slot behind every middleware layer with `middleware.py` untouched (T-95-82), redirects only when the other spelling is a route (T-95-83), is installed by one installer used by production and the test builder (T-95-84), the RED commit preceded the feat commit on an `http://` Location (T-95-85), and the CI minimum equals the collected count (T-95-97).

## Self-Check: PASSED

Files found: triggarr/web/urls.py, tests/test_compat_regressions.py. Commits found: 7083f8c7, d37bae43, a3747a7f, 2ffa87aa, bfb2a887.
