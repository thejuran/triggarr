---
phase: 95-compatibility-verification
plan: 03
subsystem: testing
tags: [compat, docker, playwright, reverse-proxy, rate-limit]
requires: []
provides:
  - "tests/compat/proxies.py: pinned nginx, traefik and caddy references, ten-row layout"
  - "tests/compat/envs.py: isolated environments (network, stand-in, app, proxy) with ordered teardown"
  - "tests/compat/conftest.py: compat_stack, tls_cert_dir, app_factory, proxy_factory, row_env, net_client"
  - "tests/compat/flows.py: shared row checks, expected_limiter_sequence, DirectEnv"
  - "tests/compat/test_matrix_direct.py: six direct plain-HTTP tests"
affects: [95-04, 95-05, 95-06, 95-08]
tech-stack:
  added: []
  patterns: ["one network and one stand-in per environment", "failure logs attached by a makereport wrapper"]
key-files:
  created:
    - tests/compat/__init__.py
    - tests/compat/proxies.py
    - tests/compat/envs.py
    - tests/compat/conftest.py
    - tests/compat/flows.py
    - tests/compat/test_matrix_direct.py
    - tests/test_compat_package.py
    - tests/test_compat_envs.py
  modified:
    - .planning/phases/95-compatibility-verification/95-03-HANDOFF.md
key-decisions:
  - "A counted wrong form sign-in answers 200 (the sign-in page again), so the expected sequences use 200 and 429, not 401 and 429"
requirements-completed: []
completed: 2026-12-02
---

# Phase 95 Plan 03: Compatibility package and the direct plain-HTTP row Summary

The compatibility package, its isolated environments and the shared row checks exist, and the direct row (no proxy) passes six of six against the locally built shipped image.

## Commits

- 62c272be `test(95-03)` compat package rules (Task 1, RED)
- 2e79ab00 `feat(95-03)` compat package and pinned proxy images
- f93c6eed `test(95-03)` environments are isolated and torn down in order (Task 2, RED)
- 72b3050c `feat(95-03)` isolated compat environments and capture-safe fixtures
- f6456ed9 `docs(95-03)` hand off after task 2
- d7095319 `test(95-03)` expected sign-in limit sequences and capture guard for tests/compat (Task 3, RED: 6 failed; includes the `RESUMED:` line in the hand-off file)
- 4a7f64c1 `test(95-03)` standard row checks and the direct HTTP row (GREEN)

## Resolved proxy digests

- nginx@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae
- traefik@sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17
- caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

## Verification (observed)

- Task 3 fast check parts run separately: ruff on tests/ clean; `tests/test_compat_package.py tests/test_compat_envs.py` 32 passed; collection of `tests/compat/test_matrix_direct.py` with capture off listed 6 tests; own-commit check on `triggarr/` printed 0 commits (and 0 commits of any plan since the baseline, so nothing for the attribution check to account for; 95-FIX-ROUTING.md does not exist and no urgent fix is on record).
- Integration gate on `triggarr:local` built from the current tree (image ID checked through EXPECTED_IMAGE_ID): `6 passed, 1 warning`, 0 failed, 0 errors, 0 skipped, 0 xfailed.
- After the run: 0 containers and 0 networks left with the `triggarr-ci-compat` prefix. Teardown logged "network not found" warnings from the session sweep, which only means the ordered teardown had already removed them.
- `uv run ruff check triggarr/ tests/`: all checks passed. `uv run pytest tests/ -x -q`: 4739 passed, 1 skipped.
- `grep -rn "print(" tests/compat/` found 0 lines; `flows.py` has the 6 required functions.
- Runs only in CI, not run here: the nine proxy rows (none exist yet; later plans), and the CI browser job's invocation of this package. Chromium ran locally for the direct row.

## Reproduced items

None. The direct row behaves as documented.

## Urgent items fixed

None. The urgent stop did not trigger and no 95-03-URGENT.md was written.

## Deviations from Plan

### Auto-fixed issues

**1. [Rule 1 - Bug in plan] A counted wrong sign-in answers 200, not 401**
- **Found during:** Task 3 integration gate (the limiter test saw 200 for every wrong sign-in)
- **Issue:** The plan and its unit tests assume wrong form sign-ins answer 401. The product re-renders the sign-in page with "Invalid username or password" and status 200 (`triggarr/web/routes.py` login handler; the existing `tests/test_boundary_realserver.py` limiter test also expects 200 then 429). 401 is only the Basic-auth answer.
- **Fix:** `flows.py` names the answers `COUNTED = 200` and `REFUSED = 429`; the sequence unit tests and the direct limiter test expect them. The structure (separate versus shared allowance, the position of the first refusal, 10 counted total when shared) is exactly as planned. Later plans keep using `expected_limiter_sequence` and `check_limiter_buckets` unchanged; any plan text that says "401" for a form sign-in means this 200.
- **Cost if wrong:** If a proxy row needed Basic-mode counting, the 401 would have to be reintroduced per mode; no current row does.
- **Commit:** 4a7f64c1 (the RED commit d7095319 still pins 401; this commit supersedes it)

**2. [Rule 3 - Blocking] `check_*` functions accept a duck-typed environment, and `DirectEnv` was added**
- **Found during:** Task 3
- **Issue:** The direct row has no proxy, so it cannot build a `RowEnv`, but the checks need `base_url`, `app` and `net`.
- **Fix:** `flows.DirectEnv` and `flows.direct_env(app)`; proxy rows pass their `RowEnv` as is. `flows.wrong_sign_in` was also added (one wrong sign-in) and `extra_headers` may map a header to `None` to omit it (used for the cross-site-with-no-Origin case).
- **Cost if wrong:** None for later plans; the named interface functions are unchanged.
- **Commit:** 4a7f64c1

### Deviations reported from Task 2 (earlier executor)

- `open_net` and `open_app_on` helpers were added to `envs.py` (with an optional `on_container` callback); `open_app` composes them.
- Failure logs are attached by a `pytest_runtest_makereport` wrapper in `tests/compat/conftest.py` (redacted last 200 container log lines), not by `add_report_section`.
- `# noqa: F811` on fixture parameters in `conftest.py` that shadow the fixtures imported from `tests.e2e.conftest`.
- The earlier executor's Bash heredoc was blocked once by the holdout hook (a false positive on regex text inside the heredoc); files were then written with the Write tool.

## Notes for later plans

- Second-client address for `check_limiter_buckets` is the full sign-in URL on the environment's network (`http://triggarr:8484/login` direct); an `https://` value adds `--insecure`.
- `check_row_browser_flow` expects `POST /settings` to answer 303 and the person to land on `<base>/settings` without a `stale` or `rejected` query.
- `ruff format --check` is not project policy; `proxies.py` and one line in `flows.py` differ from it.

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

All created files exist and commits d7095319 and 4a7f64c1 are on `phase-95-compatibility-verification`.
