---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-11-30T23:30:00Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - .planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md
  - .planning/phases/92-built-image-recovery-demonstration/92-03-PLAN.md
findings:
  critical: 0
  warning: 1
  info: 2
  total: 3
status: issues_found
---

# Phase 92: Code Review Report (round 3, after plan-text fixes)

**Reviewed:** 2026-11-30T23:30:00Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found

## Summary

Scope: the only non-evidence change since `637e961f` is commit `11f054c4`, which edits one action bullet in each plan in response to Codex F001 (92-02, the docker run classification fixed as WR-02 in `bcca0f44`) and F002 (92-03, the same-line rule fixed as WR-01 in `97660056`). Both plans were read as executable instructions and checked against `tests/harness/image_smoke.py` and `tests/test_image_smoke_recovery.py`.

What now matches the code:
- 92-03 `_is_blocked_upgrade_failure` action (line 157): "one and the same log line both matches `_MIGRATION_ROLLED_BACK` and contains `_BLOCKER_TABLE`". This matches `image_smoke.py:419` exactly. The 92-03 test bullet (line 138) no longer accepts the table name "later in the log", and it prescribes the cross-line negative. No other line in 92-03 still allows the table name anywhere in the logs: the truth at line 17, the interface at line 97, the behavior at line 110, step G at line 219 and T-92-08 at line 271 all describe the rollback line naming the table. The WR-01 pre-fix rule does not survive anywhere in the plan.
- 92-02 `_start_recovered` action (line 161): a failed `docker run` gives `state-recovery-start-failed`, never `state-recovery-crash` or `exit-timeout`. Any other `CalledProcessError` or an `IndexError` gives `state-recovery-crash` after `wait_for_exit`. This matches `image_smoke.py:240-254`, including the reason name. The general rule that failure details carry only "labels, counts, exit codes and hashes" (line 173) also covers the start-failed detail, which matches the test asserting that Docker's raw output is absent. No action step still sends a failed `docker run` down the crash path. The truth at line 18 ("never as a health timeout or a setup failure") describes the crash case and still holds.
- The commit IDs and WR labels in both edits are correct: `bcca0f44` is WR-02 and `97660056` is WR-01. Codex's own F001/F002 text has the two WR numbers swapped, but neither plan copied that mistake.

What is left: the 92-02 fix changed the GREEN action only. The plan's RED test list (it is a `tdd="true"` task) and its `live`-tracking steps were not updated, even though Codex F001's suggested fix asked for the required tests to be revised too. An executor re-running 92-02 from this text would write the fixed behavior with no test that pins it. Its cleanup of a container that was created but never started is also left underspecified.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: 92-02 still prescribes no RED test for the docker run setup-error path, and does not say to register `live` before the start

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md:140-151` (RED test list), `:161` (action), `:166-171` (steps 4, 8, 9)
**Issue:** Task 1 is TDD. Its `<behavior>` block is the list of tests the executor writes first, and the action says to write "the tests above". The list still names only `test_step_f_port_lookup_failure_after_injection_is_state_recovery_crash` (IndexError). It omits the two tests that now protect the fix:
- `test_step_f_docker_run_failure_is_a_setup_error_not_a_crash` (`tests/test_image_smoke_recovery.py:296-320`): parametrized over exit codes 125 and 127 and over both starts (`recovered`, `again`). It asserts the reason is `state-recovery-start-failed`, the detail names the label and exit code, the detail contains no raw stdout or stderr, no `wait_for_exit` is called for that container, and a `docker rm -f` is still issued for it.
- `test_step_f_port_lookup_called_process_error_is_state_recovery_crash` (`:323-327`): a `CalledProcessError` from `docker port` stays `state-recovery-crash`.

The last assertion of the first test depends on the container being in `live` before `_start_recovered` runs. The code does this at `image_smoke.py:339` and `:359` (`live[role] = session.name(role)` before the call). Plan steps 4 and 8 never say when to add to `live`, and step 9 only cleans up "every container still in `live`". The 92-03 plan states this ordering explicitly (line 217, "record ... immediately, before the wait"), and 92-02 does not. If an executor re-implemented from this plan and registered the container after the start returned, a container created by a failed `docker run` (exit 127) would be left for the session teardown backstop instead of being force-removed by the step, and no prescribed test would catch it. This is the "required tests" half of Codex F001's suggested fix, and it is still open, so the plan does not yet fully protect the WR-02 regression.
**Fix:** In the 92-02 Task 1 `<behavior>` list, add after line 143:
```
- test_step_f_docker_run_failure_is_a_setup_error_not_a_crash: parametrized over returncode 125 (no container created) and 127 (created, never started) and over the start after injection and the next restart; `start_triggarr` raises `CalledProcessError(returncode, ["docker", "run", ...], "RAW-STDOUT", "RAW-STDERR")` -> reason "state-recovery-start-failed"; detail names the value label and the exit code and contains neither raw output; `wait_for_exit` is never called for that container; a `["docker", "rm", "-f", <name>]` call is still issued for it (fix round 1, WR-02).
- test_step_f_port_lookup_called_process_error_is_state_recovery_crash: `start_triggarr` raises `CalledProcessError` from the `docker port` command on the start after injection -> reason "state-recovery-crash".
```
In steps 4 and 8, add: "record `live[role] = session.name(role)` before calling `_start_recovered`, so a container that `docker run` created but never started is still force-removed in `finally`."

## Info

### IN-01: 92-02 interface note and must-haves do not mention the docker run failure

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-02-PLAN.md:88`, `:14-20`, `:111`
**Issue:** The `start_triggarr` interface line says only that "the port read can raise `subprocess.CalledProcessError` or `IndexError`". It leaves out that `run_docker(args)` for `docker run` (`stack.py:343`) also raises `CalledProcessError`, and that distinction is exactly what the action now depends on. No must-have truth and no `<feature><behavior>` line covers the setup-error outcome, so the must-haves verification of a re-run would not check for it.
**Fix:** Change line 88 to "... `docker run` raises `subprocess.CalledProcessError` on a failed start; the later port read can raise `subprocess.CalledProcessError` or `IndexError` when the container already exited". Then add the truth "A failed `docker run` on a recovery start is reported as state-recovery-start-failed (setup error), never as a recovery crash or exit timeout".

### IN-02: 92-03 attaches the cross-line negative to the wrong test name and drops the realistic WR-01 trigger case

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-03-PLAN.md:138`
**Issue:** The plan puts "a rollback line plus the table name only on another line -> False" under `test_is_blocked_upgrade_failure_tolerates_reworded_tail`. In the code, that test only asserts the positive case (`tests/test_image_smoke_recovery.py:821-823`). The negatives are two separate tests: `test_is_blocked_upgrade_failure_rejects_blocker_named_only_on_another_line` (`:826-834`) and `..._rejects_rollback_and_table_split_across_lines` (`:837-839`). The plan also does not prescribe the realistic case behind WR-01: the product's leftover-discard warning naming `lifetime_stats_v10`, followed by an unrelated v10 `OperationalError` rollback line. The negative rule is still pinned, so the behavior cannot silently regress. The mismatch is only in names and in which case is covered.
**Fix:** Replace the appended sentence on line 138 with two named bullets that match the code: `test_is_blocked_upgrade_failure_rejects_blocker_named_only_on_another_line` (a discard warning naming `lifetime_stats_v10` and then an `OperationalError` v10 rollback line -> False) and `test_is_blocked_upgrade_failure_rejects_rollback_and_table_split_across_lines` -> False.

## Set aside (needs ruling)

### SA-01: Codex F001/F002 artifact swaps the WR labels

**Where:** `.planning/phases/92-built-image-recovery-demonstration/codex/637e961fa31f-phase92-fix1-a1.last.json` (F001 "consequence", F002 "consequence")
**Why excluded:** This is committed Codex evidence, not one of the files in scope. Evidence records are not edited after the fact.
**Effect if left as is:** Anyone reading the evidence sees F001 (docker run) described as reinstating "WR-01" and F002 (same-line rule) as "WR-02", which is the reverse of the fix commits and the plans. This could confuse someone tracing a finding to its fix. The plans themselves carry the correct labels.
**Needs:** A ruling: accept it as is, or add a one-line note in the checkpoint record that Codex swapped the WR labels.

---

_Reviewed: 2026-11-30T23:30:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
