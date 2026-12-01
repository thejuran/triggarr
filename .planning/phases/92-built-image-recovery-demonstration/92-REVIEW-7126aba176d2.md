---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-11-30T23:52:49Z
depth: standard
head: 7126aba176d25fb185f3cc0c78c13eaa6a3d21a0
pr: 69
diff_base: 03a0246bfa05f7c06c895620fd1c6c55b097bbd8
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
  warning: 0
  info: 5
  total: 5
status: issues_found
---

# Phase 92: Code Review Report (PR #69 head `7126aba1`)

**Reviewed:** 2026-11-30T23:52:49Z
**Head:** `7126aba176d25fb185f3cc0c78c13eaa6a3d21a0` (PR #69)
**Diff base:** `03a0246bfa05f7c06c895620fd1c6c55b097bbd8`
**Depth:** standard
**Files Reviewed:** 6
**Status:** issues_found (info only; no critical, no warnings)

## Summary

This review covers the full phase diff (base `03a0246b` to head `7126aba1`, 6 files, +2015/-8). It reads the step F (non-object state recovery) and step G (bounded failed-upgrade backups) driver code, the new `stack.py` helpers (`start_triggarr_unpublished`, `wait_for_health_or_exit`, the volume-helper builder and runtime, `seed_volume(dest_name=)`), the staging fixture, the two test modules, and Recipes 6 and 7. I checked each against the product code it depends on: `triggarr/state.py` (`_recover_from_bad_state_file`, the warning text), `triggarr/db.py` (`_run_migration_atomically` rollback line, `_resolve_leftover_lifetime_stats`, `run_migrations` backup and prune), `triggarr/search/scheduler.py` (lifespan `load_state`), `entrypoint.sh` (`chown -R /config`) and the `Dockerfile` (default user root).

Evidence run at this head:
- `uv run pytest tests/ -x -q`: 4081 passed, 1 skipped.
- `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py`: 145 passed.
- `uv run ruff check tests/harness/ tests/test_ci_harness_stack.py tests/test_image_smoke_recovery.py`: clean.
- `gsd-tools verify conventions --check`: no findings.

The Docker smoke itself was not run in this review. The demonstrations record (`92-DEMONSTRATIONS.md`) is the evidence for that.

I tried to find ways for either check to pass on a build that lacks the Phase 87 or Phase 88 fix, and found none.
- Step F fails on a crash, a missing or different set-aside copy, a warning count other than one, a repeated warning, or a state file that never becomes an object.
- Step G fails on a zero exit, an unrelated failure, anything other than exactly one new backup per attempt, a missing or changed original, a changed source database, and a final set other than the original plus the three newest retries.
- Secrets: driver output and failure details carry only labels, exit codes and file names. Raw Docker stdout and stderr never reach a `SmokeCheckError` detail, and every subprocess call is a list argv with `shell=False`.

The five findings are all Info. Most concern cleanup or the precision of failure reasons. One corrects a factual claim in the backlog. To avoid duplicates, I did not re-report items already in `.planning/backlog/MAINTENANCE.md` under "Phase 92 code review info items" (IN-01..IN-08, the round 3 and 4 items, and Codex `ecb29a4abb76:a1:F001`). IN-01 below covers more ground than F001 and corrects the round-4 IN-02 backlog text.

## Narrative Findings (AI reviewer)

## Info

### IN-01: Every `docker run` start helper records its container only after the run succeeds, so a half-started container is never removed by session teardown (wider than Codex F001; backlog round-4 IN-02 text is wrong)

**File:** `tests/harness/stack.py:343-344`, `:359-360`, `:383-384` (also `:80-85` docstring); `tests/test_image_smoke_recovery.py:300`
**Issue:** `start_triggarr`, `start_triggarr_unpublished` and `start_stub` call `run_docker(args)` with `check=True` and only then `session.record("container", name)`. `docker run` both creates and starts a container. When the create succeeds but the start fails, the container stays in Created state and Docker still exits non-zero: 125 for a daemon-side start error such as a port-binding failure, 126 or 127 when the entrypoint cannot be run. The `CalledProcessError` skips `record`. `HarnessSession` assumes "a failed create is never recorded, so teardown can't be asked to remove something that was never made", and that assumption does not hold for `docker run`.

The consequences:
- Step F avoids the problem by registering `live[role]` before each start (`image_smoke.py:318, 339, 359`).
- Steps A, B and C, the stub, and step G (Codex F001) do not. A half-started container from those steps is neither removed by the step nor by `session.teardown()`.
- The container keeps a reference to its volume, so the step's `docker volume rm -f` (with `check=False`, which hides the error) and teardown's volume removal also fail. Teardown logs a warning only for the volume.
- The backlog entry for round 4 IN-02 says such a container "is removed at session teardown instead". That is incorrect: teardown never learns its name.
- The test comment at `test_image_smoke_recovery.py:300` ("125 ... no container was created") is also inaccurate, because 125 can leave a Created container. The code handles 125 and 127 the same way, so behaviour is unaffected.

Effect: on a failed `docker run`, the job still fails correctly, but on a maintainer's machine it leaves labelled containers and volumes behind. GitHub-hosted runners are discarded after the job.
**Fix:** Record before running, as `run_volume_helper` already does. Teardown already ignores "No such container":
```python
name = session.name(role)
args = triggarr_run_args(...)
session.record("container", name)  # docker run can create the container and then fail to start it
run_docker(args)
```
Do this in all three start helpers and update the `HarnessSession` docstring. Then correct the round-4 IN-02 backlog text, mark Codex F001 as covered by this fix, and change the 125 comment to "daemon error; a container may or may not exist".

### IN-02: Two new tests call `image_smoke.main()` in-process, which removes every loguru handler for the rest of the pytest session

**File:** `tests/test_image_smoke_recovery.py:728-737`, `:899-908` (via `tests/harness/image_smoke.py:623-624`)
**Issue:** `main()` runs `logger.remove()` with no handler id, then `logger.add(sys.stderr, format="{message}", level="INFO")`. These two tests are the first in the suite to call `main()` in-process. After either runs, the default loguru handler (and any handler another module or fixture added earlier) is gone for the rest of the session. A stderr sink bound to pytest's capture stream is left behind and never removed. The suite passes today because later tests add and remove their own sinks. The tests still make the rest of the session depend on test order, which is the kind of global state that causes hard-to-trace failures later, for example a future test that relies on `triggarr.logging`'s redacting sink being installed.
**Fix:** In both tests, monkeypatch `image_smoke.logger` methods or snapshot and restore handlers. A simple option is a fixture that calls `logger.remove()` after the test and re-adds the default `logger.add(sys.stderr)`. Better: move the sink setup out of `main()` into the `__main__` block or a small `_configure_logging()` that the tests patch out.

### IN-03: A regression that lets the blocked upgrade succeed surfaces in step G as a generic `exit-timeout`, not a step-G reason

**File:** `tests/harness/image_smoke.py:466-468`
**Issue:** Suppose migration v10's leftover guard is weakened so the staged database upgrades. The attempt-1 container then starts and keeps running. `stack.wait_for_exit(name, 60)` raises `SmokeCheckError("exit-timeout", "<name> did not exit within 60.0s")`, and the step's specific reasons (`upgrade-exit-zero`, `upgrade-wrong-failure`) are never reached. The job still fails, so nothing broken can pass. However, the failure arrives after a 60-second wait under a generic reason. The reader then has to work out from the container name that the upgrade did not fail, even though `_is_blocked_upgrade_failure` and the attempt logs are right there. `test_step_g_force_removes_a_live_container_when_wait_fails` pins `exit-timeout` as the reason, so the generic reason is now the tested behaviour.
**Fix:** Catch `exit-timeout` in the attempt loop and re-raise `SmokeCheckError("upgrade-did-not-fail", f"attempt {attempt} was still running after {_UPGRADE_EXIT_TIMEOUT}s; the staged upgrade was not refused")`. The `live` entry stays, so cleanup is unchanged. Update the test to expect the new reason.

### IN-04: `_raise_recovery_crash` assumes the container has exited; a `docker port` failure on a running container ends as `exit-timeout`

**File:** `tests/harness/image_smoke.py:250-251`, `:265-266`
**Issue:** Any `CalledProcessError` that is not from `run` (in practice, from `docker port`) is treated as "the container already exited". If `docker port` fails transiently while the container is still running, `stack.wait_for_exit(name, 15)` raises `exit-timeout` 15 seconds later. The reported reason then names neither the value label nor recovery, contrary to `_start_recovered`'s "never as a timeout" contract (D-02). This is rare and still a failure, but the reason is wrong.
**Fix:** In `_raise_recovery_crash`, catch `SmokeCheckError` with reason `exit-timeout` from `wait_for_exit` and raise `state-recovery-crash` (or a distinct `state-recovery-port-unreadable`) with the label, saying the container was still running.

### IN-05: `test_step_g_never_reruns_a_successful_upgrade` does not test what its name says

**File:** `tests/test_image_smoke_recovery.py:649-654`
**Issue:** The test runs the passing scenario and asserts one writable helper and six starts. Nothing in it involves a successful upgrade or a re-run. It duplicates `test_step_g_passes_on_capped_listings` (six starts) and `test_step_g_stages_with_the_fixture_script_once` (one writable helper). A reader would believe there is a guard against re-running a successful upgrade when none exists.
**Fix:** Rename it to `test_step_g_stages_once_and_never_writes_the_volume_again`, or delete it as redundant.

## Set aside (needs ruling)

### SA-01: Phase 89 SA-02 ("confirm in Phase 92") is not confirmed by step G

**Where:** `tests/harness/image_smoke.py:466-468`; `.planning/backlog/MAINTENANCE.md` (Phase 89 SA-02)
**Why excluded:** The backlog says Phase 89 SA-02 (a database close hitting the 5-second cap can delay process exit after a failed startup) was "accepted under 89 D-10, confirm in Phase 92". Phase 92's context and verification do not take that on, so I treated it as out of this phase's agreed scope. Step G waits up to 60 seconds for each failed start to exit and records neither the time to exit nor whether exit was prompt, so it does not confirm the item.
**Effect if left as is:** The backlog keeps pointing at Phase 92 for a confirmation that never happened. A slow shutdown after a failed upgrade, up to the 60-second wait, would pass CI unnoticed.
**Needs:** owner ruling. Either (a) in scope: add a timing assertion to step G (for example, each attempt must exit within about 15 seconds) and re-demonstrate per D-03, or (b) defer: update the backlog entry so it no longer says Phase 92 will confirm it.

### SA-02: "original backup changed" cannot detect the canonical backup being rewritten with identical bytes

**Where:** `tests/harness/image_smoke.py:496-503`, `:519-523`; `tests/harness/fixtures/stage_v9_blocked_db.py:11-12`
**Why excluded:** By design the staged database stays byte-identical to its backup, which is what makes `original_sha == source_sha` meaningful. The consequence is that a product regression that rewrites `triggarr.v9-backup` on each retry and also writes a timestamped copy would pass. The bytes are unchanged and the name is not new, so neither the `upgrade-original-changed` sha check nor the `new_name == _ORIGINAL_BACKUP` check sees it. SMOKE-02 as written asks about count and retention, not rewrite detection, so I am not grading this as a defect.
**Effect if left as is:** The reason label `upgrade-original-changed` suggests the check catches "touched the original", but it catches only a content change. The product's "canonical backup is never overwritten" rule has no built-image guard.
**Needs:** owner ruling. Either in scope (also compare the original's inode or mtime via `stat` through the volume helper, which would require allowlisting `stat`), or accept, and reword the detail and docstring to "content changed".

---

_Reviewed: 2026-11-30T23:52:49Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
_Head: 7126aba176d25fb185f3cc0c78c13eaa6a3d21a0 (PR #69)_
