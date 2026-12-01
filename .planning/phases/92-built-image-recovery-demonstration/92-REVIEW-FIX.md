---
phase: 92-built-image-recovery-demonstration
fixed_at: 2026-11-30T00:00:00Z
review_path: .planning/phases/92-built-image-recovery-demonstration/92-REVIEW.md
iteration: 1
findings_in_scope: 2
fixed: 2
skipped: 0
rejected: 0
status: all_fixed
---

# Phase 92: Code Review Fix Report

**Fixed at:** 2026-11-30
**Source review:** .planning/phases/92-built-image-recovery-demonstration/92-REVIEW.md
**Iteration:** 1

**Scope:** warnings only (owner decision). IN-01..IN-06 were not touched; they go to the backlog.

**Summary:**
- Findings in scope: 2
- Fixed: 2
- Skipped: 0
- Rejected: 0

Both fixes were test-first: the new tests were run and seen failing before the code change, then passing after it. Only the smoke driver and its unit tests changed; nothing under `triggarr/` or `.github/` was modified.

## Fixed Issues

### WR-01: Blocked-upgrade matcher does not require the migration error itself to name the blocker

**Files modified:** `tests/harness/image_smoke.py`, `tests/test_image_smoke_recovery.py`
**Commit:** 97660056
**Applied fix:** `_is_blocked_upgrade_failure` now passes only when a single log line both matches the v10 rollback pattern and names `lifetime_stats_v10`. Confirmed in the product's migration code that this costs nothing today: the migration runner's rollback error line includes `MigrationRecoveryError: <message>`, and the leftover-table guard's message starts with `lifetime_stats_v10 exists but ...`, so both appear on the one rollback line. Wording beyond the pattern and table name is still not pinned (D-14 "matched by meaning").
**Test evidence:**
- `test_is_blocked_upgrade_failure_tolerates_reworded_tail` now uses a reworded rollback line that names the table on the same line (still passes).
- New `test_is_blocked_upgrade_failure_rejects_blocker_named_only_on_another_line`: a rollback line for another reason plus a separate leftover-discard warning naming the table returns `False` (failed before the fix).
- New `test_is_blocked_upgrade_failure_rejects_rollback_and_table_split_across_lines`: the old cross-line input that the previous test accepted now returns `False` (failed before the fix).
- Existing step G tests (which feed the real-format rollback line) still pass.

### WR-02: Step F treats any failed `docker run` as a recovery crash, or as an undiagnosed exit timeout

**Files modified:** `tests/harness/image_smoke.py`, `tests/test_image_smoke_recovery.py`
**Commit:** bcca0f44
**Applied fix:** In `_start_recovered`, a `CalledProcessError` whose command is `docker run` (container never created, or created but never started) now raises `state-recovery-start-failed` with only the value label, the start phase and the exit code, plus "setup error, not a recovery crash". It no longer waits on a possibly missing container (which ended as `exit-timeout`) and no longer reports the Phase 87 `state-recovery-crash` reason. Docker's stdout/stderr are not included, keeping the driver's existing no-echo discipline. A `CalledProcessError` from the port lookup (`docker port`) and an `IndexError` (container already exited) still go to the crash path, as before. Cleanup is unchanged: the per-value `finally` still captures logs and force-removes the container name.
**Test evidence:**
- New `test_step_f_docker_run_failure_is_a_setup_error_not_a_crash`, parametrised over exit 125 (create/daemon failure, no container) and 127 (created but not startable) and over both the recovered start and the next-restart start: reason is `state-recovery-start-failed`, detail has the label and exit code but neither raw stdout nor stderr, no exit-wait happens, and the container is still force-removed (4 cases, all failed before the fix).
- New `test_step_f_port_lookup_called_process_error_is_state_recovery_crash`: a failing `docker port` still reports `state-recovery-crash`.

## Verification

- `uv run pytest tests/ -x -q`: 4081 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: all checks passed.
- No Docker build was run; the built-image smoke is re-run separately against the fixed commit.

---

_Fixed: 2026-11-30_
_Fixer: Claude (bm-code-fixer)_
_Iteration: 1_
