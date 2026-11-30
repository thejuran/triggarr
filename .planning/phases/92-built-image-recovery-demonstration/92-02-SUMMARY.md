---
phase: 92-built-image-recovery-demonstration
plan: 02
subsystem: testing
tags: [ci-harness, docker, image-smoke, state-recovery, tdd]
requires: ["92-01"]
provides:
  - "image_smoke step F: non-object state file recovery (list, number, null) on the built image, run before log hygiene"
affects: [92-03, 92-04]
tech-stack:
  added: []
  patterns: ["scripted Docker double for step-level tests", "crash reported with its own reason instead of a health timeout"]
key-files:
  created:
    - tests/test_image_smoke_recovery.py
  modified:
    - tests/harness/image_smoke.py
key-decisions:
  - "Only container-exited is relabelled as state-recovery-crash, and only for starts after injection; a setup failure keeps its own reason"
  - "The crash path asks Docker for the exit code and log markers; details carry labels, counts and exit codes only"
requirements-completed: [SMOKE-01]
duration: 40min
completed: 2026-11-30
---

# Phase 92 Plan 02: Non-object state recovery in the image-smoke driver Summary

Step F injects `[]`, `42` and `null` as `/config/state.json`, each on its own volume and containers, and proves on the real image that the app comes back healthy, the admin can log in, `state.json` becomes an object, `state.json.corrupt` holds exactly the injected bytes, exactly one recovery warning is logged with no traceback, and a further restart is quiet. It runs inside the existing entry point, between the static-asset negative and log hygiene.

## Tasks

| Task | Name | RED commit | GREEN commit |
|------|------|-----------|--------------|
| 1 | Matchers and step F body | c00ea2f6 | 0bdf9a47 |
| 2 | Wire step F into `_run`, wiring tests | (see below) | a5aa8d6b |

Task 2 RED commit is the `test(92-02): wiring and failure propagation tests for state recovery` commit directly before a5aa8d6b.

## RED evidence (observed)

- Task 1: all 29 tests failed, kind `interface` (no `_count_recovery_warnings`, `_has_crash_markers`, or `time` attribute on `image_smoke`).
- Task 2 selector `-k "run_ or main_"`: 6 failed, 1 passed. The six failed on `assertion` (step not called: `'f' in calls`, `0 == 1`) or its direct consequence on the recorder (`KeyError: 'f'`, `ValueError: 'f' is not in list`). `test_run_returns_0_when_every_step_passes` is the PASS pin (true before and after).

## GREEN evidence (observed)

- Task 1: `tests/test_image_smoke_recovery.py` 29 passed; ruff clean; no host-side `print()` (AST check exit 0).
- Task 2: `tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py` 148 passed; ruff clean.
- Plan-end gate: `uv run pytest tests/ -x -q` 4038 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.
- `git diff --stat 3dd55a70 -- triggarr .github tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` printed nothing.

## Local built-image run (observed)

- Build: `docker build -t triggarr:local .`; image ID `sha256:ff372d38b16016ff652a0243fabfa282224f20194e7f1af124133d58ead7209f`.
- Command: `uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file <scratch>/id.txt`
- Exit code 0. Output contained `[smoke] step F: non-object state file recovery`, `value list recovered`, `value number recovered`, `value null recovered`, and `SMOKE PASSED`.
- Wall time of the whole run: 47 s (step F alone was not timed separately).
- After the run `docker ps -a --filter label=org.triggarr.ci.session -q` and `docker volume ls --filter label=org.triggarr.ci.session -q` both printed nothing; the scratch directory was removed. The run log was not committed (Plan 92-04 records durable evidence).

This run confirms the passing path only. It did not exercise the pre-fix crash path on a real image; the crash reasons are covered by scripted tests alone.

## Deviations from Plan

None - plan executed as written. `_raise_recovery_crash` is a small extra helper (typed `NoReturn`) shared by the two crash paths of `_start_recovered`; the crash exit code comes from `stack.wait_for_exit` in both paths.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None. T-92-01, T-92-02, T-92-03, T-92-05 and T-92-08 mitigations are implemented: new container logs go into `collected_logs` before removal and step F runs before the hygiene scan; failure details carry labels, counts, exit codes and hashes only.

## Self-Check: PASSED

Commits c00ea2f6, 0bdf9a47, a5aa8d6b and the Task 2 RED commit exist on the phase branch; `tests/harness/image_smoke.py` and `tests/test_image_smoke_recovery.py` exist.
