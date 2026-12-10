---
phase: 95-compatibility-verification
plan: 07
subsystem: ci
tags: [ci, github-actions, compat-matrix, release-policy, guard-tests]
requires: [95-02, 95-04, 95-05, 95-06]
provides:
  - required CI job `compat-matrix` wired into `CI ready`, the release policy and every guard
affects: [95-11]
key-files:
  modified:
    - .github/workflows/ci.yml
    - .github/scripts/release-policy.cjs
    - .github/scripts/release-policy.test.cjs
    - .github/scripts/ci-job-consistency.cjs
    - .github/scripts/ci-job-consistency.test.cjs
    - tests/test_github_workflows.py
    - tests/test_ci_gate.py
    - tests/test_required_jobs_no_skip.py
requirements: [COMPAT-02, COMPAT-03]
completed: 2026-12-02
---

# Phase 95 Plan 07: compat-matrix required CI job Summary

The compatibility suite now runs as a required, unfiltered CI job `compat-matrix` (needs `docker`, 30 min, audited image, proxy images pulled from `tests/compat/proxies.py`, capture off, junit gate, junit-only upload), listed in `ci-ready.needs`, the inline `required` set, `REQUIRED_JOBS` and all guard tests.

## Commits

| Step | Commit |
|------|--------|
| RED python guards | 1c543afe `test(95-07): compat-matrix must be a required, unskippable job` |
| GREEN workflow | f86211d8 `ci(95-07): add the required compat-matrix job` |
| RED node guards | afa08ade `test(95-07): scripts must know the compat-matrix job` |
| GREEN release policy and consistency script | 28e1cde7 `ci(95-07): require compat-matrix for releases` |

## Verification observed (local)

- Python guards (test_github_workflows, test_ci_gate, test_required_jobs_no_skip): 14 failed before the workflow edit, 169 passed after.
- Node: `node --test .github/scripts/*.test.cjs .claude/plugins/planchk-router/test/planchk-router.test.mjs` 12 failed before the script edits, 634 tests / 634 pass / 0 fail after.
- `uv run pytest tests/ -x -q`: 4780 passed, 1 skipped. `uv run ruff check triggarr/ tests/`: clean.
- `actionlint` on the whole workflow set: no findings.
- ci.yml diff removes exactly 2 lines (the `needs` line and the `required` set); no `sha256:` literal in ci.yml; `git status` of `triggarr/` and `tests/compat/` empty.
- Complete local compat run against `triggarr:local`: 79 collected, `76 passed, 3 xfailed` in 299s. Junit: tests=79, skipped=3, failures=0, errors=0.
- NOT verified: the job's first real GitHub run (digest pulls on a runner, 30-minute budget, Playwright install, artifact load). That happens on the phase PR.

## Key facts for later plans

- `COMPAT_MATRIX_MIN_TESTS = 79` in tests/test_github_workflows.py and the same literal (`("compat-matrix.xml", 79)`) in the ci.yml gate step; the guard test compares them. The plan expected 76; the observed total is 79 (76 pass + 3 xfail).
- Step names the guards depend on: "Verify and load audited image", "Pull pinned proxy images", "Run compatibility matrix", "Require a complete compatibility result", "Upload compatibility evidence" (allowlisted in both Python and Node `STEP_IF_ALLOWLIST` with `always()`).
- Guard also asserts `result["skipped"] != 0` literally in the gate script text; plan 95-11 changing the gate must update `test_compat_matrix_junit_gate_requires_a_complete_result`.

## Interaction to resolve in plan 95-11 (reported, not loosened)

The junit gate requires `skipped == 0` as the plan states. The three strict `xfail` rows for item M20 (nginx, Traefik, Caddy) appear in junit as `skipped="3"`. With the gate as written, `compat-matrix` WILL FAIL on the phase PR while those markers remain. I followed the plan text exactly and added no exception mechanism. Plan 95-11 must either fix M20 (xfails turn into passes) or implement its recorded-expected-failure exception for the owner-backlogged item before the PR can go green.

## Branch protection

The main branch ruleset requires only the aggregate checks `CI ready`, `Review acceptance` and `CodeQL`; the classic protection API returns 404. No owner action needed for `compat-matrix`, which is covered through `CI ready`.

## Documentation

`git grep browser-boundary` outside `.planning/` finds only `.github/` and `tests/`; no documentation file lists the required jobs, so none changed (README and docs/reverse-proxy are plan 95-10).

## Deviations from Plan

- [Observation] Test minimum is 79 not 76 (see above). Cost if wrong: gate rejects a legitimate run or accepts a shortened one; the guard test pins constant equality with the workflow.
- Added a few extra release-policy tests (each non-success conclusion and absence of `compat-matrix` blocks a release) beyond the single assertion the plan required. Cost if wrong: none.
- Otherwise none; no Rule 1-4 fixes.

## Self-Check: PASSED

Commits 1c543afe, f86211d8, afa08ade, 28e1cde7 exist on `phase-95-compatibility-verification`; all modified files exist; nothing pushed; STATE.md, ROADMAP.md and REQUIREMENTS.md untouched.
