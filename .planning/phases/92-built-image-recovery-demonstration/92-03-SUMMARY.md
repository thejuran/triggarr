---
phase: 92-built-image-recovery-demonstration
plan: 03
subsystem: testing
tags: [ci-harness, docker, image-smoke, failed-upgrade, backups, tdd]
requires: ["92-01", "92-02"]
provides:
  - "image_smoke step G: six failed upgrade attempts on a staged v9 database keep the original backup plus the three newest retries, run before log hygiene"
affects: [92-04]
tech-stack:
  added: []
  patterns: ["in-image staging script passed as one -c argument", "backup file names diffed per attempt, not counted"]
key-files:
  created:
    - tests/harness/fixtures/stage_v9_blocked_db.py
  modified:
    - tests/harness/image_smoke.py
    - tests/test_image_smoke_recovery.py
key-decisions:
  - "Blocker is migration v10's own leftover-table guard (lifetime_stats_v10 plus a changed lifetime_stats); no product switch (D-11)"
  - "Each attempt container is removed right after its logs are stored; the forced removal exists only in finally"
requirements-completed: [SMOKE-02]
duration: 35min
completed: 2026-11-30
---

# Phase 92 Plan 03: Bounded backups after repeated failed upgrades Summary

Step G stages a genuine schema-v9 database (built by the image's own migrations) with a real obstacle, runs six failing upgrade attempts on one volume, and asserts that each attempt exits non-zero, logs the v10 rollback naming `lifetime_stats_v10`, and adds exactly one new backup name. After attempt 6 it requires exactly the original plus the three newest retries, the original's checksum unchanged and equal to the pre-upgrade database, and the source database unchanged. It stops there and never removes the obstacle. It runs after step F and before log hygiene.

## Tasks

| Task | Name | RED commit | GREEN commit |
|------|------|-----------|--------------|
| 1 | Backup-set helpers, matcher, staging script | ddc10b7f | aff6d2f2 |
| 2 | Step G body and wiring | ea10260a | 52d5dcb9 |

## RED evidence (observed)

- Task 1: 14 tests failed, all kind `interface` (no `_backup_names`, `_expected_final_backups`, `_is_blocked_upgrade_failure`; fixture file missing).
- Task 2: 29 failed, 43 passed across the file. Every step G test failed on kind `interface` (`_step_g_failed_upgrade_backups` absent). The plan expected the wiring tests to fail on `assertion`; they failed on `interface` instead, because the extended `_install_recorded_steps` helper patches the missing attribute. For the same reason the Plan 92-02 wiring tests, which share that helper, also failed before the change instead of staying as pass pins.

## GREEN evidence (observed)

- Task 1: `tests/test_image_smoke_recovery.py` 50 passed; ruff clean.
- Task 2: `tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py` 184 passed before a line-wrap fix; after it the recovery file had 72 passed; ruff clean; no host-side `print()` (AST check exit 0).
- Plan-end gate: `uv run pytest tests/ -x -q` 4074 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.
- `git diff --stat 3dd55a70 -- triggarr .github tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` printed nothing.

## Local built-image run (observed)

- Build: `docker build -t triggarr:local .`; image ID `sha256:ba7b7a44e2bb22afacc28386df283cf27935e14c04a4ccd2419bc1d57ae5a4e8`.
- Command: `uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file <scratch>/id.txt`
- Exit code 0, final line `SMOKE PASSED`. Wall time of the whole run: 67 s (steps F and G were not timed separately; the six attempt log lines are about 1.6-2 s apart per the backup timestamps).
- Attempt lines:
  - attempt 1 exit 3 new backup `triggarr.v9-backup`
  - attempt 2 exit 3 new backup `triggarr.v9-backup-20261130T222545751984Z`
  - attempt 3 exit 3 new backup `triggarr.v9-backup-20261130T222547553317Z`
  - attempt 4 exit 3 new backup `triggarr.v9-backup-20261130T222549571080Z`
  - attempt 5 exit 3 new backup `triggarr.v9-backup-20261130T222551129257Z`
  - attempt 6 exit 3 new backup `triggarr.v9-backup-20261130T222552753484Z`
- After the run, `docker ps -a --filter label=org.triggarr.ci.session -q` and `docker volume ls --filter label=org.triggarr.ci.session -q` printed nothing; the scratch directory was removed. The run log was not committed.
- The run confirms the passing path only. The cap assertion's failure path (more than four backups) is covered by scripted tests, not demonstrated on a real image; the negative demonstration is for Plan 92-04.

## Deviations from Plan

None. The RED failure kinds for the wiring tests differed from the planned kind (see above); that is an observation, not a change to any test.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None. T-92-02, T-92-03, T-92-05, T-92-06 and T-92-08 mitigations are implemented: the staging script is a static file passed as one argv element, attempt containers are removed after their logs are stored, details carry file names, counts, exit codes only, and an unrelated crash cannot pass because the rollback line and a new backup name are both required.

## Self-Check: PASSED

Commits ddc10b7f, aff6d2f2, ea10260a and 52d5dcb9 exist on the phase branch; `tests/harness/fixtures/stage_v9_blocked_db.py`, `tests/harness/image_smoke.py` and `tests/test_image_smoke_recovery.py` exist.
