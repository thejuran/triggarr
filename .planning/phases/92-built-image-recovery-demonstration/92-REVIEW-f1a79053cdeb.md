---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-11-30T00:00:00Z
depth: standard
files_reviewed: 6
files_reviewed_list:
  - docs/ci-negative-demonstrations.md
  - tests/harness/fixtures/stage_v9_blocked_db.py
  - tests/harness/image_smoke.py
  - tests/harness/stack.py
  - tests/test_ci_harness_stack.py
  - tests/test_image_smoke_recovery.py
findings:
  critical: 0
  warning: 2
  info: 6
  total: 8
status: issues_found
---

# Phase 92: Code Review Report

**Reviewed:** 2026-11-30T00:00:00Z
**Depth:** standard
**Files Reviewed:** 6
**Status:** issues_found

## Summary

Reviewed the changes since `7672815c`: the new SMOKE-01 (step F, non-object state file) and SMOKE-02 (step G, bounded backups after six failed upgrades) checks in `tests/harness/image_smoke.py`, the new volume-helper / unpublished-start / health-or-exit helpers in `tests/harness/stack.py`, the v9 staging fixture, their unit tests, and Recipes 6 and 7 in `docs/ci-negative-demonstrations.md`. Cross-checked against product code (`triggarr/state.py` warning text, `triggarr/db.py` backup naming, rollback log line and the v10 leftover-table guard, `docker-entrypoint.sh` chown) and the locked decisions in 92-CONTEXT.md.

Docker argv safety is sound: every call is a list argv through `run_docker` (`shell=False`), the helper entrypoint is allowlisted, file names passed into paths are validated with `fullmatch`, and failure details never echo helper stdout/stderr. Cleanup runs on every path (per-check `finally` that captures logs before `rm -f`, plus session teardown that also catches hung `--rm` helpers). Step G's backup assertions follow D-13..D-15 closely (name-diff per attempt, original checksum vs. source, source unchanged at the end, creation-order expectation). Ruff is clean and the 138 targeted unit tests pass.

The two warnings are about how precisely failures are attributed: the step G "blocked upgrade" matcher accepts the blocker name anywhere in the log rather than in the migration error itself (weaker than D-14 states, and a unit test locks the weaker behaviour in), and step F labels any failed `docker run` as a recovery crash, or as an exit timeout with no diagnostic. Neither lets a build that lacks a fix pass the cap/recovery assertions, but both weaken the "fails for the expected defect, not a setup error" guarantee (D-02, D-14).

No hardcoded secrets, home-directory paths or host names appear in the reviewed files. The convention checker returned no findings (no Python rule pack).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Blocked-upgrade matcher does not require the migration error itself to name the blocker

**File:** `tests/harness/image_smoke.py:397-405` (test that locks this in: `tests/test_image_smoke_recovery.py:782-784`)
**Issue:** `_is_blocked_upgrade_failure` passes when `lifetime_stats_v10` appears *anywhere* in the log and *any* line matches `Migration v10\b.*rolled back`. D-14 asks for "a migration error identifying the chosen blocker". The two conditions are checked independently, so a v10 rollback caused by something unrelated (a locked or read-only database, a different statement failing) still counts as the staged blocker whenever another line mentions the table. The product itself emits such a line: if the v9-shape check in `_v10_resolve_leftover_lifetime_stats` ever started accepting the staged extra column, it would log `Discarded a leftover lifetime_stats_v10 partial copy ...` and continue. Any later v10 failure would then pass as "the blocker", and the step would silently stop proving that the obstacle is the one documented in the fixture and in Recipe 7. A loguru traceback that shows source lines from the guard would also satisfy the table-name half. `test_is_blocked_upgrade_failure_tolerates_reworded_tail` explicitly asserts that a rollback line and the table name on *different* lines is a pass, which locks in the weaker behaviour. Today's product puts both on the same rollback line (`... rolled back; ... (MigrationRecoveryError: lifetime_stats_v10 exists but ...)`), so matching on that one line costs nothing.
**Fix:** Require the meaning on the rollback line itself, still without pinning exact wording:
```python
_MIGRATION_ROLLED_BACK = re.compile(r"Migration v10\b.*rolled back")

def _is_blocked_upgrade_failure(logs: str) -> bool:
    return any(
        _MIGRATION_ROLLED_BACK.search(line) and _BLOCKER_TABLE in line
        for line in logs.splitlines()
    )
```
Replace the cross-line positive test with a negative one, where a rollback line without the table name plus a separate `Discarded a leftover lifetime_stats_v10 ...` line must return `False`.

### WR-02: Step F treats any failed `docker run` as a recovery crash, or as an undiagnosed exit timeout

**File:** `tests/harness/image_smoke.py:231-257`
**Issue:** `_start_recovered` catches every `subprocess.CalledProcessError` from `stack.start_triggarr`, including failures of `docker run` itself (daemon error, name conflict, OCI/runtime start failure, image problem), and routes them to `_raise_recovery_crash`. Two wrong outcomes follow:
1. If the container was never created, `wait_for_exit` polls `docker inspect` on a missing name (empty stdout, never `"false"`) for 15 s and then raises `exit-timeout`. The step fails with a misleading reason and the `docker run` stderr, the only diagnostic, is discarded.
2. If the container was created but failed to start (runtime error, exit 127/128), the step reports `state-recovery-crash`, the reason reserved for the Phase 87 defect, even though the app never ran. The `crash markers in log: False` detail is the only hint.

D-02 requires the pre-fix failure to be "the expected recovery defect, not a build or setup error". The negative demonstration was correct only because a human read the marker flag and the log. A CI failure on a fixed image would send whoever investigates looking for a state-loading regression that does not exist.
**Fix:** Separate "`docker run` failed" from "port lookup failed because the container already exited", and give the crash reason only when the evidence supports it:
```python
try:
    _name, port = stack.start_triggarr(...)
except subprocess.CalledProcessError as exc:
    if exc.cmd[1:2] == ["run"]:  # docker run itself failed: setup error, not a recovery crash
        raise checks.SmokeCheckError("state-recovery-start-failed", f"value {label}: docker run exited {exc.returncode}") from None
    _raise_recovery_crash(name, label, phase_word)
except IndexError:
    _raise_recovery_crash(name, label, phase_word)
```
Alternatively, have `_raise_recovery_crash` use `state-recovery-crash` only when `_has_crash_markers(...)` is true, and use a distinct reason (for example `state-recovery-exited`) otherwise. Add a unit test for each branch.

## Info

### IN-01: Crash markers are bare substrings matched across the whole log

**File:** `tests/harness/image_smoke.py:64, 226-228`
**Issue:** `"TypeError"` and `"AttributeError"` match anywhere in the log, including handled errors that the product logs by class name (it often logs `type(exc).__name__`), so an unrelated, harmless log line can fail the required `image-smoke` job. D-10 asks for no *recovery-related* traceback. This can cause a false failure but not a false pass.
**Fix:** Match `Traceback (most recent call last)` plus lines that start with `AttributeError:`/`TypeError:` (e.g. `re.compile(r"^(AttributeError|TypeError): ", re.M)`), or limit the scan to the startup window before the recovery warning or health OK.

### IN-02: Step F/G logs are captured before shutdown, so shutdown output never reaches the log-hygiene step

**File:** `tests/harness/image_smoke.py:308, 335, 344-357` (and step G attempt loop)
**Issue:** `collected_logs[role]` is taken before `stop_and_remove`, and those containers are gone by step E, so step E's secret scan never sees what they print during shutdown. The risk is low today, but it is a gap in the "every container's logs are free of every disposable credential" claim.
**Fix:** In step F, fetch `container_logs` again after `docker stop` and before `docker rm` (for example `docker stop` → `container_logs` → `docker rm`), or add a `stop_collect_remove` helper.

### IN-03: The volume-helper allowlist includes `python`, and the volume argument is not validated

**File:** `tests/harness/stack.py:41, 223-262`
**Issue:** The entrypoint allowlist suggests a constrained helper, but `python` plus a free-form `command` runs arbitrary code as root with a writable mount. `volume` is also interpolated unchecked into `-v {volume}:/config`, so a value beginning with `/` would become a root, read-write bind mount of a host path, which contradicts the docstring's "mounts nothing but the named volume". All current callers pass names from `create_volume`, so nothing is exploitable now.
**Fix:** Validate `volume` against the session naming pattern (or `_PLAIN_FILE_NAME`) in `volume_helper_run_args`, and add a builder test that rejects `/`, `.` and `~` prefixes. Optionally restrict `python` to `read_only=False` with `command[0] == "-c"`.

### IN-04: Recipe 6 step 6 cannot be reproduced from the recipe alone

**File:** `docs/ci-negative-demonstrations.md:397-399`
**Issue:** "run the same check once per value ... in isolation" does not say how. The driver has no per-value option, and the throwaway script that calls `_recover_one_state_value` per value exists only in 92-DEMONSTRATIONS.md. The recipe also calls itself "the unchanged driver command", but per-value isolation needs a different entry point.
**Fix:** In step 6, name the method (call `image_smoke._recover_one_state_value` per value with a fresh session, as recorded in 92-DEMONSTRATIONS.md) and link that section.

### IN-05: The test module docstring is stale

**File:** `tests/test_image_smoke_recovery.py:1-6`
**Issue:** The docstring says the module tests "the non-object state file recovery step", but it also covers step G and the D-08 wiring.
**Fix:** Change it to cover SMOKE-01, SMOKE-02 and the entry-point wiring.

### IN-06: The second restart in step F checks health only

**File:** `tests/harness/image_smoke.py:344-357`
**Issue:** The "again" restart checks health, the absence of a warning, the absence of crash markers and the set-aside copy, but not login or that `state.json` is still an object. D-10's "starts cleanly" is arguably met, but a regression that clobbered state on the second start would go unnoticed.
**Fix:** Call `_wait_for_state_object(name, label)` (and optionally `checks.login`) after the second start.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-11-30T00:00:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
