---
phase: 95-compatibility-verification
plan: 02
subsystem: testing
tags: [e2e, playwright, password, legacy-fixture, ci-gate]
requires: []
provides:
  - "tests/harness/fixtures/triggarr-v2.14.0.toml: settings file written by the released v2.14.0 image"
  - "tests/e2e/conftest.py: LEGACY_FIXTURE_PATH/LEGACY_USERNAME/LEGACY_PASSWORD, legacy_credentials, legacy_container, read_reset_token"
  - "five browser tests (legacy sign-in/out, password change x2, password reset x2)"
affects: [95-08]
tech-stack:
  added: []
  patterns: ["_run_container helper shared by triggarr_container and legacy_container"]
key-files:
  created:
    - tests/harness/fixtures/triggarr-v2.14.0.toml
    - tests/test_legacy_fixture.py
    - tests/e2e/test_legacy_hash.py
    - tests/e2e/test_password_change_reset.py
  modified:
    - tests/e2e/conftest.py
    - .gitleaksignore
    - .github/workflows/ci.yml
    - tests/test_github_workflows.py
key-decisions:
  - "Fixture produced by the released image (ghcr.io/thejuran/triggarr:v2.14.0), never hand-written"
  - "Browser job credential minimum raised from 6 to 11 (observed local total 11)"
requirements-completed: [COMPAT-01]
duration: ~25min
completed: 2026-12-02
---

# Phase 95 Plan 02: Password change, reset and pre-v2.15 sign-in in the browser Summary

A settings file written by the released v2.14.0 image now signs in, changes its password and resets it in a real browser on the built image, alongside a fresh v2.15 account, and the required browser job refuses to pass without those five tests.

## Commits

- b76ff191 `test(95-02)` pin the pre-v2.15 settings fixture (RED: 5 failed)
- 31c8b65c `test(95-02)` add v2.14.0 settings fixture and legacy fixtures (GREEN)
- 2bec820f `test(95-02)` acknowledge disposable fixture fingerprints (first attempt, entries malformed by a shell expansion slip)
- fix commit `test(95-02)` fix fixture fingerprint entries (corrected format; scanner then clean)
- f90d6e80 `test(95-02)` browser password change, reset and pre-v2.15 sign-in
- RED `test(95-02)` browser job must require the COMPAT-01 tests (1 failed)
- 379eec16 `ci(95-02)` raise the browser-suite minimum for COMPAT-01

## v2.14.0 image source

Local tag `triggarr:v2.14.0-local` had no revision label, so it was not used. Pulled `ghcr.io/thejuran/triggarr:v2.14.0`: revision label `f94a3aa8457f99222d9029532b9629d85e33ef4b` equals `git rev-parse v2.14.0^{commit}`; image ID `sha256:751628af7e2bdb5422a1da75d6ecb62289057ee8159bf01157e52d0bfd2c46fe`. The fixture was generated with the harness (seed CI fixture, start, `complete_setup`, `docker cp`); the hash is `$2b$12$` (bcrypt cost 12).

## Verification (observed)

- `uv run pytest tests/ -x -q`: 4707 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: all checks passed.
- Local image `triggarr:local` built from the current tree; credential run against it (`-m credential_pages`, capture off): 11 passed, 1 deselected, 0 failed, 0 xfailed (6 existing + 5 new). Artifact scan: none withheld.
- `tests/test_legacy_fixture.py`, `tests/test_e2e_secret_hygiene.py`, `tests/test_e2e_capture_guard.py`: passed.
- `tests/test_github_workflows.py`, `tests/test_required_jobs_no_skip.py`, `tests/test_ci_gate.py`: 163 passed; `node --test .github/scripts/*.test.cjs`: 614 pass, 0 fail.
- gitleaks (local, `--redact`) over the plan's commits: first run 2 findings, both in the fixture (`generic-api-key`, lines 40 and 41, the API key and session secret); acknowledged in `.gitleaksignore`; re-run: no leaks found.
- No file under `triggarr/` was changed by this plan's commits.
- CI-only: the `browser-e2e` job itself, the minimum-count gate running against real junit output, and the gitleaks GitHub action were not run here; only their local equivalents were.

## Deviations from Plan

**1. [Rule 1 - Bug] Malformed .gitleaksignore entries**
- **Found during:** Task 1 (scanner re-run)
- **Issue:** zsh treated `$C:t` as a modifier, so the entries lost their `:t` and did not match.
- **Fix:** corrected in a follow-up commit (amend is not allowed on this branch); re-run showed no leaks.
- **Cost if wrong:** none beyond one extra commit.

Otherwise the plan was executed as written. The reset test passes the "no error shown" check and then verifies by signing in from a fresh browser context, rather than asserting a specific post-reset page.

## Reproduced items

Reproduced items: none.

## Urgent items

None triggered; no 95-02-URGENT.md written.

## For later plans

- `legacy_container` / `legacy_credentials` / `read_reset_token` are in `tests/e2e/conftest.py`; the fixture and constants are also importable from there for the compatibility suite.
- Browser job credential minimum is now 11.
- Evidence for 95-08 (COMPAT-01): pre-v2.15 hash signs in, changes and resets on the built image; a fresh account does too.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

Created files exist (fixture, test_legacy_fixture.py, test_legacy_hash.py, test_password_change_reset.py); commits listed above exist on the branch.
