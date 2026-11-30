---
phase: 92-built-image-recovery-demonstration
plan: 01
subsystem: testing
tags: [ci-harness, docker, image-smoke, tdd]
requires: []
provides:
  - "tests/harness/stack.py helpers: publish_port keyword, start_triggarr_unpublished, seed_volume dest_name, volume_helper_run_args, run_volume_helper, list_volume_files, sha256_volume_file, wait_for_health_or_exit"
affects: [92-02, 92-03, 92-04]
tech-stack:
  added: []
  patterns: ["short-lived root helper container on the named volume for exited-volume inspection", "healthy-or-exited wait reporting a crash with its exit code"]
key-files:
  created: []
  modified:
    - tests/harness/stack.py
    - tests/test_ci_harness_stack.py
key-decisions:
  - "Volume helper is a separate builder from triggarr_run_args with an entrypoint allowlist (python, ls, sha256sum); the app under test never gets an entrypoint override"
  - "run_volume_helper records the container in a finally block so a hung helper is still removed at teardown"
  - "volume-read failure details carry the file name and exit code only, never helper output"
requirements-completed: [SMOKE-01, SMOKE-02]
duration: 25min
completed: 2026-11-30
---

# Phase 92 Plan 01: Docker helpers for recovery checks Summary

Docker-free-tested helpers in `tests/harness/stack.py` for injecting a file under any plain name, waiting for "healthy or exited", starting without a published port, and listing/hashing a volume after its container has exited.

SMOKE-01 and SMOKE-02 are only partly enabled here: the steps that use these helpers arrive in Plans 02 and 03, so the requirements are not yet demonstrated.

## Tasks

| Task | Name | RED commit | GREEN commit |
|------|------|-----------|--------------|
| 1 | Argv builders: port-less start, named seeding, volume helper | 63be4a2a | 15ee12c3 |
| 2 | Crash-aware health wait and exited-volume readers | 88f068e2 | df0fce67 |

## RED evidence (observed)

Task 1 selector: 14 failed, 1 passed.
- Failed, kind `interface` (unknown keyword or missing function): `publish_port_false_omits_port_flag`, `default_still_publishes_port` (explicit `publish_port=True`), four `volume_helper_run_args` tests (shape, read_only mount, never privileged, rejects unlisted entrypoint x2 params), `seed_volume_dest_name_targets_named_file`, five `seed_volume_rejects_path_like_dest_name` params, `start_triggarr_unpublished_records_and_never_reads_port`.
- PASS pin (regression guard, not RED evidence): `test_seed_volume_default_dest_is_triggarr_toml` passed before and after.

Task 2 selector: 13 failed (all kind `interface`, missing function): four `wait_for_health_or_exit` tests, three `run_volume_helper` tests, two `list_volume_files` tests, four `sha256_volume_file` tests. The 5 passes in that selector were the Task 1 `volume_helper_run_args` tests matched by `-k volume_helper`.

## GREEN evidence (observed)

- Task 1 verify: `uv run pytest tests/test_ci_harness_stack.py -x -q` 53 passed; ruff clean.
- Task 2 verify: `uv run pytest tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` 112 passed; ruff clean; `-k "health_or_exit or volume"` 27 passed (>= 17 required).
- Plan-end gate: `uv run pytest tests/ -x -q` 4002 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.
- `git diff --stat 3dd55a70 -- .github triggarr tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` printed nothing; removed/changed existing test lines in `tests/test_ci_harness_stack.py`: 0.

Not verified: none of these helpers was run against a real Docker daemon; that happens when Plans 02 and 03 drive the built image.

## Deviations from Plan

None - plan executed as written. (Two test call sites were reflowed to satisfy the 120-column ruff limit before the RED commit.)

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None. T-92-02, T-92-03, T-92-05 and T-92-06 mitigations are implemented and each has a named test.

## Self-Check: PASSED

Commits 63be4a2a, 15ee12c3, 88f068e2, df0fce67 exist on the phase branch; `tests/harness/stack.py` and `tests/test_ci_harness_stack.py` modified as listed.
