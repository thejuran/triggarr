---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-11-30T23:59:00Z
depth: standard
files_reviewed: 1
files_reviewed_list:
  - .planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 92: Code Review Report (round 4, after the round-3 plan-text fix)

**Reviewed:** 2026-11-30T23:59:00Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (info only, no warnings)

## Summary

Scope: the only change since `11f054c4` is commit `ea8a2447`, which edits the 92-02 plan to address round-3 WR-01. It adds two RED test bullets (plan lines 152-153) and a "record `live[role]` before starting" clause to action steps 4 and 8 (lines 168, 172). The plan was read as executable instructions and checked against `tests/test_image_smoke_recovery.py` and `tests/harness/image_smoke.py`.

**Round-3 WR-01 is fixed.**
- Test names match exactly: `test_step_f_docker_run_failure_is_a_setup_error_not_a_crash` (test file :305) and `test_step_f_port_lookup_called_process_error_is_state_recovery_crash` (:323).
- The expectations match the first test. It is parametrized over exit 125 and 127 (:297-303) and over both starts, `recovered` and `again` (:304). The plan's "on the start after injection and on the next restart" covers both. The other matching expectations are: reason `state-recovery-start-failed` (:312), no raw `RAW-STDOUT`/`RAW-STDERR` in the detail (:315-316), no `wait_for_exit` on that container (:318), and a `docker rm -f` still issued for it (:320).
- The second test's expectations also match: a `CalledProcessError` from `docker port` on the `recovered` start gives `state-recovery-crash` (:324-327).
- The commit and label (`bcca0f44`, WR-02) are correct (`git log`: "fix(92): WR-02 report a failed docker run in step F as a setup error").
- Steps 4 and 8 now say to record `live[role] = session.name(role)` before calling `_start_recovered`. That matches `image_smoke.py`, which sets `live[recovered_role]` immediately before `_start_recovered(... "after injection")` and `live[again_role]` immediately before `_start_recovered(... "on the next restart")`. Step 9's cleanup of "every container still in `live`" therefore covers a container that `docker run` created but never started. I also checked that this cleanup is safe for exit 125, where no container exists. `stack.container_logs` is documented "never raises; tolerant of a missing container" (`stack.py:552-555`, `check=False`), and the `rm -f` uses `check=False`. So the `finally` block cannot mask the `state-recovery-start-failed` error.
- Nothing in the edit contradicts the GREEN `_start_recovered` bullet (line 161) or the general rule on detail contents (line 175).

What remains are two small precision gaps, both Info. Neither would let the WR-02 behavior regress, because the prescribed tests still pin it.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The new docker-run test bullet leaves out the test's detail-content assertion

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md:152`
**Issue:** The test also asserts that the detail names the value label and the exit code (`assert "list" in error.detail`, `assert str(returncode) in error.detail`, test file :313-314). The bullet only says "no raw Docker output in the detail". The neighbouring crash bullet (line 142) does spell out "detail names the value label and exit code 3". An executor writing the test from this bullet would probably omit the positive detail check. The implementation would still pass, but the detail could lose its label or exit code without any test failing. A smaller wording point: the bullet says "no `wait_for_exit` / health wait", but the test asserts only on `wait_for_exit`. The behavior holds either way.
**Fix:** In line 152, change "no raw Docker output in the detail" to "the detail names the value label and the exit code and contains neither raw stdout nor raw stderr". Optionally drop "/ health wait", or add an assertion for it.

### IN-02: Step 2 (first start) still does not say to register `live` before the start, which the code does

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md:166`
**Issue:** Steps 4 and 8 now state the ordering explicitly. Step 2 still only says "drop it from `live`", without saying when to add the container. In the code, `live[first_role] = session.name(first_role)` is set before `stack.start_triggarr` on the first start too. Because the rule now appears only in steps 4 and 8, an executor could read the ordering as specific to the recovery starts and register the first container after `start_triggarr` returns. If `docker run` then failed with 127 on the first start, the container would be left to the `session.teardown()` backstop instead of being removed by the step. The reported reason is unchanged (a raw `CalledProcessError`, which is a setup error, as `test_step_f_first_clean_start_failure_keeps_its_own_reason` intends for that start), and teardown still removes the container. The only effect is that the per-value cleanup is weaker and diverges from the code.
**Fix:** Start step 2 with "Record `live[role] = session.name(role)` before starting, then first start, ...". The simpler alternative is to state the rule once in the `live` description on line 164: "every container is recorded in `live` before its `docker run`".

## Set aside (needs ruling)

None.

Round-3 IN-01 and IN-02 (the 92-02 interface/must-have wording and the 92-03 test-name mapping) are deliberately not re-reported. They are in the backlog under the owner rule "warnings fixed, info to backlog".

---

_Reviewed: 2026-11-30T23:59:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
