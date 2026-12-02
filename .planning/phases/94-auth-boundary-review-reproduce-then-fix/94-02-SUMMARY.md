---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 02
subsystem: testing
tags: [auth, middleware, origin-check, security-headers, route-pin]

requires: []
provides:
  - "tests/test_boundary_paths.py: PUBLIC_ROUTES pin over the whole app route table, with negative controls; R2a/R2b probes"
  - "tests/test_boundary_origin.py: Origin/Referer versus Host matrix (R1, R7) and client matrix behind AuthMiddleware"
  - "tests/test_boundary_headers.py: security headers on normal, middleware-generated and 500 responses (R6a, R6b, R6c)"
affects: [94-05, 94-08, 94-09, 94-10]

tech-stack:
  added: []
  patterns:
    - "Public set computed by replaying the app's whole route table as 204 stubs behind the real AuthMiddleware"

key-files:
  created: [tests/test_boundary_paths.py, tests/test_boundary_origin.py, tests/test_boundary_headers.py]
  modified: []

key-decisions:
  - "Route inventory flattens FastAPI's included-router entries (installed FastAPI 0.162.5 keeps a router as one `_IncludedRouter` entry in `app.routes`, detected by attributes, not by importing the private class)"

requirements-completed: [BNDRY-01, BNDRY-03, BNDRY-04]

duration: 20min
completed: 2026-12-01
---

# Phase 94 Plan 02: Path, Origin and header characterization Summary

**Public-route list pinned over the app's whole route table (10 entries, three negative controls), with R2b, R7, R6b and R6c reproduced as strict-xfail tests; no production change.**

## Per-row results

| Row | Tests | Marked? | Observed |
|-----|-------|---------|----------|
| R2b exempt over-matching | `test_look_alike_paths_are_gated[/loginx, /login-admin, /healthz, /setup-x, /staticx]` | Yes (5 strict xfail) | These paths get past sign-in today. `/resetx`, `/settings`, `/` are gated (pass). |
| R2a in-process | `test_path_probe_in_process_never_reaches_settings` (5 probes) | No | No probe reaches a literal `/settings`. Evidence is the in-process client only; the real-socket test is in 94-01. |
| R7 Origin false rejection | `test_origin_matrix_mutating_post` | Yes (10 strict xfail: default port 80/443 and mixed case, for Origin and Referer) | Legitimate proxied browsers get 403 today. |
| R7 correct rejections | same matrix | No | `null`, userinfo, look-alike hosts, port mismatch, foreign Referer and `:notaport` all 403 today (malformed port is rejected, no crash). |
| R1 header-less | `test_no_origin_no_referer_is_allowed` | No | POST/PUT/PATCH/DELETE with neither header: 200. GET with foreign Origin: 200. |
| Client matrix | `test_client_kinds_with_origin` (session, API key, Basic) | No | No Origin 200, matching 200, foreign 403 for all three. |
| R6a | `test_headers_on_normal_responses` | No | Headers present on `/login`, `/health`, static CSS, and a 404 with a valid API key. |
| R6b | login redirect, 401 JSON, Origin 403, Basic challenge | Yes (4 strict xfail) | None of these carry any security header. |
| R6c | `test_headers_on_500` | Yes (1 strict xfail) | The 500 carries no security headers. |
| R6c body | `test_500_body_does_not_expose_error_details` | No | Body has no exception text or traceback. |

Pinned public set: GET `/health`, `/login`, `/setup`, `/reset/request`, `/reset/confirm`; POST `/login`, `/setup`, `/reset/request`, `/reset/confirm`; mount `/static`. FastAPI's `/openapi.json`, `/docs`, `/docs/oauth2-redirect`, `/redoc` are present in the route table and protected. Negative controls (`/health/extra`, a mount at `/login/assets`, protected `/new-protected`) behave as specified.

## Verification (observed)

- `uv run pytest tests/test_boundary_paths.py -q -rx`: 26 passed, 5 xfailed (all REPRODUCED R2b). `--runxfail`: 5 failed (exactly the R2b gated cases), 26 passed.
- `uv run pytest tests/test_boundary_origin.py tests/test_boundary_headers.py tests/test_middleware.py -q -rx`: 49 passed, 15 xfailed (10 R7, 4 R6b, 1 R6c). `--runxfail` on the two new files: 15 failed, 32 passed. The failures are the expected reasons (403 where 200 expected; missing `x-frame-options` header).
- `-k "negative or extra or new_public"`: 3 passed.
- `uv run ruff check` on the three files: clean.
- `git diff 51c951d5 --stat -- triggarr/ tests/test_middleware.py`: empty. The full suite was not run (plan 94-05 owns it).

## Task Commits

1. Public-route pin and exempt-path probes: `db8a401c`
2. Origin matrix and security-header coverage: `29bbad19`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Included routers appear as one entry in `app.routes`**
- **Found during:** Task 1
- **Issue:** FastAPI 0.162.5 stores `include_router` as an `_IncludedRouter` entry; the plan's inventory would raise "unclassified route type".
- **Fix:** Inventory recurses into the included router's routes with its prefix.
- **Cost if wrong:** If a future FastAPI changes this again the inventory raises loudly (unclassified type), so the pin fails closed.
- **Commit:** db8a401c

**2. [Rule 1 - Test bug] Headers test used the wrong API key**
- **Issue:** `_production_stack_app` is configured with `tests.test_auth_routes._TEST_API_KEY`, not the `test_auth_middleware` key; the 404 and 500 cases got 401.
- **Fix:** Headers tests import the key and config helper from `tests.test_auth_routes`.
- **Cost if wrong:** None; test-only.
- **Commit:** 29bbad19

**3. [Rule 1 - Test bug] Encoded-slash probe assertion**
- **Issue:** `/login%2F..%2Fsettings` decodes to a path starting `/login`, so the gate is skipped (204 on the catch-all, as with any `/login...` path), which is the R2b over-match, not a route reaching `/settings`. The probe now asserts only that the app never sees the literal path `/settings`.
- **Cost if wrong:** None; the real-router outcome is covered by 94-01's real-server probes.
- **Commit:** db8a401c

No "not reproduced" results among tests expected to be reproduced.

## Known Stubs

None.

## Self-Check: PASSED

The three test files exist; commits db8a401c and 29bbad19 exist.
