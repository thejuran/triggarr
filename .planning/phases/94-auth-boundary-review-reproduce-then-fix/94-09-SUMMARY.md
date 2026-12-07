---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 09
subsystem: auth
tags: [exempt-paths, root-path, sub-path, open-redirect, tdd]

requires:
  - phase: 94-08
    provides: Sec-Fetch-Site rule and normalized Origin comparison (kept intact)
provides:
  - is_exempt_path(): exact-or-slash matching on the root_path-stripped route path
  - Prefix-aware sign-in and setup redirects built from the scope root_path
  - _safe_next_url(next, root_path) with sub-path containment and dot-segment rejection
  - reset.html and settings.html URLs built with url_for
affects: [94-11, 94-12]

key-files:
  modified:
    - triggarr/web/middleware.py
    - triggarr/web/routes.py
    - triggarr/templates/reset.html
    - triggarr/templates/settings.html
    - tests/test_boundary_paths.py
    - tests/test_boundary_realserver.py
    - tests/test_root_path.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md

key-decisions:
  - "Redirects are relative paths built from the scope root_path, not absolute url_for URLs (a Host-rewriting proxy cannot point them at an internal host)"
  - "EXEMPT_PREFIXES keeps its name and gains /reset; all five entries use one exact-or-slash rule"
  - "No environment variable is read in the middleware; the prefix comes from the ASGI scope"

requirements-completed: []
completed: 2026-12-02
---

# Phase 94 Plan 09: Exact exempt-path matching and sub-path sign-in Summary

**Look-alike paths (`/loginx`, `/healthz`, `/setup-x`, `/staticx`) are now gated, and under a `ROOT_PATH` sub-path behind a prefix-stripping proxy sign-in, setup, reset, health and static files work, redirects carry the prefix exactly once, and the post-login return address cannot leave the app.**

## Commits

| Commit | Message |
| ------ | ------- |
| e2c4ebf2 | test(94-09): exact exempt matching and sub-path sign-in (RED) |
| 8c68baf3 | feat(94-09): exact exempt-path matching on the route path, prefix-aware auth redirects |
| 244a1846 | test(94-09): give the sub-path flow test a database and app state so the dashboard step can render |
| 6ba557b0 | feat(94-09): keep the post-login return address inside the app and make templates sub-path aware |

## RED then GREEN (observed)

RED (`pytest tests/test_boundary_paths.py tests/test_boundary_realserver.py tests/test_root_path.py`): 59 failed, 106 passed, no collection error. Representative messages:
- `ImportError: cannot import name 'is_exempt_path' from 'triggarr.web.middleware'`
- `TypeError: _safe_next_url() takes 1 positional argument but 2 were given`
- `AssertionError: assert 401 == 200` (sub-path public pages) and `assert 204 == 401` (look-alike paths skipped sign-in)

GREEN after Task 2: boundary_paths + auth_middleware 97 passed; real-server file left 6 expected failures (return-address, reset page, flow), all closed by Task 3; task-end gate (auth_integration, reset, sec_fetch, basic_rate_limit, verdicts) 182 passed.
GREEN after Task 3: task-end gate (realserver, auth_routes, reset, web, verdicts) 433 passed. Plan-end: `uv run pytest tests/ -x -q` 4575 passed, 1 skipped, 5 xfailed (157 s); `uv run ruff check triggarr/ tests/` all checks passed. The 5 remaining xfails are other plans' rows, none from this plan.

Three-engine evidence suite (`uv run python -m tests.browser_boundary.run_engines`, 21 passed): chromium 7 passed, firefox 7 passed, webkit 7 passed. These tests do not cover the sub-path; the sub-path evidence is the real-server tests on h11 and httptools.

## Verdict rows changed

- R2b: Resolution `pending` -> `fixed (plan 94-09)` (Verdict stays `reproduced`).
- R3: Resolution `pending` -> `fixed (plan 94-09)` (Verdict stays `reproduced`).

## Deviations from Plan

**1. [Rule 1 - Test bug] The RED sub-path flow test lacked app state.** After the RED commit the flow test's dashboard step (step 5) raised `AttributeError: 'State' object has no attribute 'db'` / `triggarr_state` because `build_production_app` has neither. This was a defect in the test fixture, not in the product, so the test was edited in its own commit (244a1846, fixture only: it opens an initialized database and sets `triggarr_state`; assertions unchanged). The edit was made before any implementation of the return-address work and the flow test still failed for sub-path reasons afterward.
- **Cost if wrong:** a reviewer may want the fixture change folded into the RED commit; history cannot be amended here.

Otherwise the plan was executed as written.

## Notes

- `_safe_next_url` call sites in `routes.py` (four) all pass `request.scope.get("root_path", "")`. No bare root-absolute `RedirectResponse` literals were found in `routes.py`; every other redirect uses `request.url_for(...)`.
- Reachable-without-sign-in set is unchanged (`PUBLIC_ROUTES` pin passes unedited). The twelve existing `test_safe_next_url_*` tests in tests/test_auth_routes.py are untouched and pass.
- BNDRY-04 is not marked complete here: its acceptance includes the documentation owned by 94-12.
- Escalations for 94-11: none.

## Known Stubs

None.

## Threat Flags

None. No new endpoints, auth paths or storage; redirects stay relative.

## Self-Check: PASSED

Commits e2c4ebf2, 8c68baf3, 244a1846 and 6ba557b0 exist; `test(94-09)` precedes both `feat(94-09)` commits; full suite, lint and the three-engine suite green as above.
