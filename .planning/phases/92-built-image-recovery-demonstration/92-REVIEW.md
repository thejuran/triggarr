---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-12-01T00:13:39Z
depth: standard
head: b8f3655f90a74fe6f2982c60b14cc681b8ad4312
pr: 69
previous_head: 7126aba176d25fb185f3cc0c78c13eaa6a3d21a0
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
  info: 4
  total: 4
status: issues_found
---

# Phase 92: Code Review Report (PR #69 head `b8f3655f`, review after fixes)

**Reviewed:** 2026-12-01T00:13:39Z
**Head:** `b8f3655f90a74fe6f2982c60b14cc681b8ad4312` (PR #69)
**Previous reviewed head:** `7126aba176d25fb185f3cc0c78c13eaa6a3d21a0` (snapshot `92-REVIEW-7126aba176d2.md`)
**Diff base:** `03a0246bfa05f7c06c895620fd1c6c55b097bbd8`
**Depth:** standard
**Files Reviewed:** 6
**Status:** issues_found (info only; no critical, no warnings)

## Summary

This is a review after fixes. Since `7126aba1`, one commit has changed code: `915d395d`. The head commit `b8f3655f` is planning and evidence only. `915d395d` makes these changes:
- `start_triggarr`, `start_triggarr_unpublished` and `start_stub` (`tests/harness/stack.py:343-347`, `:362-366`, `:389-393`) now call `session.record("container", name)` before `run_docker(args)`.
- Step G (`tests/harness/image_smoke.py:466-469`) puts `live[role] = session.name(role)` before `start_triggarr_unpublished`.
- Step G's final "original changed" message was reworded (`:525-528`).
- 4 regression tests were added: 3 parametrised cases in `tests/test_ci_harness_stack.py:993-1025` and 1 in `tests/test_image_smoke_recovery.py:931-950`.

I also re-read the full file set.

**The fix is correct.** I traced every failure path:
- **`docker run` creates the container, then fails to start it** (exit 125, 126 or 127 with a Created container). The name is now in `session.created`, and for step G also in `live`. Step G's `finally` force-removes the container before `docker volume rm -f`, so the volume removal no longer fails on a container that still uses it. For steps A, B and C and the stub, `session.teardown()` removes in reverse creation order. The container always comes after its volume or network in `created`, so it is removed before them.
- **The recorded name was never created** (image missing, bad argument, daemon refuses before create). Teardown runs `docker rm -f <name>`. Docker either answers "No such container", which `teardown` ignores (`stack.py:118`, covered by `test_teardown_ignores_already_removed_resources`), or, on newer CLIs, exits 0 for `rm -f` on a missing name. Step G's `finally` uses `check=False`. In both cases nothing is raised and nothing unrelated is touched. The only residue: `container_logs` on a never-created name stores Docker's "No such container" error text under that role in `collected_logs`, and `_dump_logs` prints it as if it were container output. This is cosmetic. Step F already behaved this way.
- **Name collision.** Names are `triggarr-ci-<kind>-<12-hex CSPRNG session id>-<role>`, and I checked that every start role in the driver is unique within a session (`firstrun`, `stub`, `app`, `app-2`, `staterec-<label>-{first,recovered,again}`, `upgrade-attempt-<n>`). Recording before the run therefore cannot make teardown remove a container another session or the user owns. A `docker run` that fails on a name conflict could only conflict with this session's own container, which teardown would remove anyway.
- **The new tests are regression tests.** I extracted `7126aba1` into a scratch directory with `git archive`, copied the new test files over it and ran them. All 4 new cases fail there (`4 failed`), and they pass at this head.

Evidence at this head (`b8f3655f`):
- `uv run pytest tests/ -x -q`: 4085 passed, 1 skipped.
- `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py`: 149 passed.
- `uv run ruff check tests/harness/ tests/test_ci_harness_stack.py tests/test_image_smoke_recovery.py`: clean.
- `gsd-tools verify conventions --check` on the changed Python files: no findings.

I did not run the Docker smoke. The fix changes only cleanup registration and one message string, not what steps F or G assert. By the "materially change" condition in D-03, Recipes 6 and 7 do not need repeating. The owner has already ruled on the Recipe 1 repeat (skipped, `92-HUMAN-UAT` item 3).

The four findings are all Info. Two are leftover parts of the previous IN-01 fix plan that were not done: a stale docstring and a stale test comment. To avoid duplicates, I did not re-report items already deferred in `.planning/backlog/MAINTENANCE.md` under "Phase 92 code review info items" or "Phase 92 PR #69 head review info items".

## Narrative Findings (AI reviewer)

## Info

### IN-01: `HarnessSession` and module docstrings still say a failed create is never recorded; the fix makes that false

**File:** `tests/harness/stack.py:80-85` (also `:14-15`, `:505-506`)
**Issue:** The class docstring says "`created` only ever grows after a create command has actually succeeded -- a failed create is never recorded, so teardown can't be asked to remove something that was never made." After `915d395d`, all three start helpers record before `docker run`, and `run_volume_helper` already recorded in a `finally`. So `created` routinely holds names that may never have been made, and teardown is designed to be asked to remove them. The module docstring (`:14-15`, "removes only the exact names a session recorded as created") and `run_volume_helper`'s "unlike the create helpers" (`:505-506`) say the same thing. The previous review's IN-01 fix plan asked for this docstring to be updated, and it was not. Nothing behaves wrongly today. The risk is that a later maintainer trusts the docstring and moves `record` back after the run, or treats a teardown "No such container" as a bug. That would bring back the leak this commit fixed.
**Fix:** Reword it, for example: "`created` holds every name a session asked Docker to create. Names that may not exist yet (the start helpers and `run_volume_helper`) are recorded *before* the command, because `docker run` can create a container and then fail. Teardown ignores 'No such ...' for exactly this reason." In `run_volume_helper`, change "unlike the create helpers" to "like the start helpers; unlike `create_network`/`create_volume`/`seed_volume`".

### IN-02: The test comment "125 ... no container was created" now contradicts the new regression test in the same file

**File:** `tests/test_image_smoke_recovery.py:300` (vs `:940`; also `tests/test_ci_harness_stack.py:1000`)
**Issue:** The parametrise comment still reads `125,  # daemon/create error: no container was created`. The new test at `:940`, and the stack test at `test_ci_harness_stack.py:1000`, raise exit 125 with "created but failed to start". That is the very case this fix exists for. The previous review asked for the comment to read "a container may or may not exist", and that change was not made. Behaviour is unaffected, because 125 and 127 are handled the same way. The comment does misstate the premise of the fix, though.
**Fix:** `125,  # daemon error: a container may or may not have been created`.

### IN-03: Step G's per-attempt `upgrade-original-changed` branch still says "touched", and half of its condition can never be true

**File:** `tests/harness/image_smoke.py:502-505`
**Issue:** The owner's SA-02 ruling reworded the final check (`:525-528`) to say content only, and a byte-identical rewrite is not detected. The per-attempt check under the same reason still reports "attempt {attempt} touched the original backup", which claims more than it can detect. It fires only when the original has disappeared. Its first condition, `new_name == _ORIGINAL_BACKUP`, cannot be true for attempt 2 or later: attempt 1 requires the original in `after`, and every later attempt fails unless the original is in `after`. The original is therefore always in the next `before`, and `new_names = after - before` can never contain it. A reader is left believing the check covers a "re-created original" case when it does not.
**Fix:** Drop the dead clause and make the message match the ruling:
```python
elif _ORIGINAL_BACKUP not in after:
    raise checks.SmokeCheckError("upgrade-original-changed", f"attempt {attempt}: original backup is gone")
```

### IN-04: A failed `docker run` in steps A, B, C or G is reported only as `unexpected-error CalledProcessError`, with no step, role or exit code

**File:** `tests/harness/image_smoke.py:618-619` (paths: `:94`, `:129`, `:142`, `:186`, `:469`)
**Issue:** Thanks to this fix, a failed start in these steps is now cleaned up. However, the `CalledProcessError` reaches `_run`'s catch-all, which logs only `type(exc).__name__`. That rightly keeps raw Docker output out of the log, but it also drops the exit code and which start failed. Step F has a dedicated `state-recovery-start-failed` reason, with the label and exit code, for the same event. The new test `test_step_g_removes_a_container_whose_start_failed` pins that the error escapes step G unwrapped. On CI, a maintainer sees "SMOKE FAILED [unexpected-error] CalledProcessError" and has to infer the step from the last `[smoke] step ...` line. The job still fails correctly, so this costs diagnosis time only.
**Fix:** In `_run`'s generic handler, add the safe fields when present: `if isinstance(exc, subprocess.CalledProcessError): detail = f"docker {exc.cmd[1] if len(exc.cmd) > 1 else '?'} exited {exc.returncode}"` (argv verb and exit code only, never stdout or stderr). Alternatively, wrap step G's start in the same way as step F's `state-recovery-start-failed`, with an `upgrade-start-failed` reason.

## Original vs. refreshed findings

Compared against `92-REVIEW-7126aba176d2.md` (head `7126aba1`).

| Original (7126aba1) | Severity | Status at b8f3655f | Notes |
|---|---|---|---|
| IN-01: start helpers record after `docker run`; half-started containers leak (steps A, B, C, G and the stub) | Info | **Fixed** (`915d395d`) | Record-before-run in all 3 helpers, plus step G's `live` registration. The regression tests fail on `7126aba1` and pass here. The backlog correction to round-4 IN-02 was made. Two follow-up parts of its fix plan were not done: the docstring (now IN-01) and the 125 comment (now IN-02). |
| IN-02: `main()` in-process removes all loguru handlers | Info | Deferred (backlog) | Unchanged; not repeated. |
| IN-03: blocked upgrade that succeeds surfaces as `exit-timeout` | Info | Deferred (backlog) | Unchanged; not repeated. |
| IN-04: `docker port` failure on a running container ends as `exit-timeout` | Info | Deferred (backlog) | Unchanged; not repeated. |
| IN-05: `test_step_g_never_reruns_a_successful_upgrade` misnamed | Info | Deferred (backlog) | Unchanged; not repeated. |
| SA-01: Phase 89 SA-02 not confirmed by step G | Set aside | **Resolved by ruling** | The backlog note was corrected (no phase assigned to confirm it). No code change expected. |
| SA-02: "original changed" cannot detect a byte-identical rewrite | Set aside | **Resolved by ruling** (partly applied) | The final-check message was reworded (`image_smoke.py:525-528`). The per-attempt message under the same reason still says "touched" (now IN-03). |
| Codex `codex:7126aba176d2:a1:F001` (step G partial-start leak) | Low (Codex) | **Fixed** (`915d395d`) | Same fix as IN-01. |
| — | — | New: IN-01 | Stale `HarnessSession` and module docstrings. |
| — | — | New: IN-02 | Stale 125 comment contradicts the new test. |
| — | — | New: IN-03 | Per-attempt "touched" message, with a condition that can never be true. |
| — | — | New: IN-04 | A start failure outside step F gets a generic reason with no exit code. |

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-01T00:13:39Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
_Head: b8f3655f90a74fe6f2982c60b14cc681b8ad4312 (PR #69)_
