---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-11-30T00:00:00Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/harness/image_smoke.py
  - tests/test_image_smoke_recovery.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 92: Code Review Report (round 2, after fixes)

**Reviewed:** 2026-11-30T00:00:00Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (info only; nothing blocks)

## Summary

Scope: `git diff f1a79053..HEAD` for `tests/harness/image_smoke.py` and `tests/test_image_smoke_recovery.py` (commits 97660056 WR-01, bcca0f44 WR-02). Cross-checked against `triggarr/db.py` (rollback log line, leftover-table guard), `triggarr/logging.py` (stderr sink format), and `tests/harness/stack.py` (`run_docker`, `start_triggarr`, `triggarr_run_args`). Targeted tests: 79 passed. Ruff: clean.

**WR-01 is fixed, and it does not reject the product's real rollback line.**
- `_is_blocked_upgrade_failure` now needs one line that matches `Migration v10\b.*rolled back` and also contains `lifetime_stats_v10`.
- The product writes that line with a single `logger.error` call (`db.py:173-179`): "Migration v{version} failed and was rolled back; ... ({exc_detail}); ...". For a `MigrationRecoveryError`, `exc_detail` is `"MigrationRecoveryError: <msg>"`. The guard's message (`db.py:611-616`) is built by joining string literals with no newlines and starts with `lifetime_stats_v10 exists but ...`.
- The stderr sink format is `{time} {level:<8} {message}`, which adds no line breaks. Docker reassembles any long lines it splits in its logs, and this line is about 400 characters anyway.
- So the rollback pattern and the table name always land on one physical line. The local built-image run on this head confirmed it: all six step G attempts were recognised.
- The fix is also tight. `db.py:617` is the only `raise MigrationRecoveryError`. Any other exception puts only its type name into `exc_detail`, so a v10 rollback for any other reason can no longer pass as the staged blocker.
- The cross-line positive test was turned into two negative tests, one of which uses the product's real "Discarded a leftover ..." wording, as round 1 recommended.

**WR-02 is fixed, and it cannot let a pre-fix image pass.**
- `run_docker` raises `CalledProcessError` with `cmd = [docker_bin, *args[1:]]`, and `triggarr_run_args` starts with `["docker", "run", "-d", ...]`. So `exc.cmd[1:2] == ["run"]` picks out exactly a failure of `docker run`.
- With `-d`, `docker run` exits non-zero only when Docker cannot create or start the container (125/126/127). A Phase 87 crash happens later, inside the started Python process: `docker run` returns 0, and the crash still reaches `_raise_recovery_crash` through the `IndexError`/`docker port` path or the `container-exited` path, both unchanged and both still tested.
- The new reason is still a `SmokeCheckError`, so the worst case is a mislabelled failure, never a pass.
- Cleanup is unaffected. If the container was created but never started, it is not recorded on the session (`session.record` runs only after `run_docker` succeeds). It is still in `live`, so the per-value `finally` collects its logs and runs `docker rm -f` on it by name; the new test asserts this. Docker's stdout and stderr are kept out of the detail, as the module's no-echo rule requires.

No regressions found. The two info items below are about how tightly the fixes are tied to code outside the reviewed files. In both cases a later change in that code would make a correct build fail or be mislabelled. Neither could make a broken build pass.

## Narrative Findings (AI reviewer)

## Info

### IN-07: The WR-01 matcher now relies on the product keeping the exception text on the rollback line, but only the Docker smoke checks this

**File:** `tests/harness/image_smoke.py:411-419`; fixture text `tests/test_image_smoke_recovery.py:766` (`_BLOCKED_LINE`)
**Issue:** The stricter matcher is correct for today's `db.py`. It does depend on two product details staying as they are: the `isinstance(exc, MigrationRecoveryError)` branch that adds the message to `exc_detail` (`db.py:170-171`), and the guard message naming the table. If either changes (for example, a log-hygiene change that logs only the exception type on the rollback line), step G would report every attempt as "not the blocked upgrade" and fail the required `image-smoke` job on a correct build. The unit tests would not catch it, because `_BLOCKED_LINE` is copied by hand rather than produced by the product. It fails closed, so a broken build could not pass, but the failure would show up only in the slow Docker job.
**Fix:** Add a fast unit test that runs the real v10 migration on the staged v9 database (the `stage_v9_blocked_db.py` shape) in process and captures loguru output into a list sink. Then assert `image_smoke._is_blocked_upgrade_failure(captured)` is True. That ties the matcher to the product's real line instead of a copy.

### IN-08: The WR-02 branch relies on `"run"` being argument 1, and the tests use a made-up command list

**File:** `tests/harness/image_smoke.py:243-252`; test helper `tests/test_image_smoke_recovery.py:291-294`
**Issue:** `list(exc.cmd[1:2]) == ["run"]` is correct for today's `triggarr_run_args` and `run_docker`. The new tests, though, build their own `CalledProcessError` with `["/usr/bin/docker", "run", ...]` instead of going through `stack.run_docker`/`triggarr_run_args`. If the command builder changed to `docker container run ...`, the check would quietly stop matching and fall back to the round-1 behaviour (a crash label, or `exit-timeout`), and no test would notice. A smaller point: the `CalledProcessError` branch now repeats the "container already exited" comment and the `_raise_recovery_crash` call from the `IndexError` branch.
**Fix:** Add a one-line test asserting `stack.triggarr_run_args(...)[:2] == ["docker", "run"]`, or match on `"run" in exc.cmd[1:3]`. Optionally, put the `docker run` check first and handle the shared fallback with `except (subprocess.CalledProcessError, IndexError)` so the crash path appears once.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-11-30T00:00:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
