# Phase 92 demonstrations: recovery checks fail without their fixes

This is verified CI wiring and local failure propagation.

Plain terms: the two new recovery checks in `image-smoke` were run, with the unchanged driver command CI uses, against three local images. One image is the real build and the checks pass. Two images are the same build with exactly one fix taken out, and each check fails for the expected reason.

- Every run here was local. Nothing was pushed, no image was published, no pull request was opened.
- No GitHub rejection of a broken pull request was observed, and none is claimed.
- `CI ready` already requires `image-smoke` (existing guard tests, unchanged). A permanent test, `tests/test_image_smoke_recovery.py`, pins that the image-smoke entry point runs both recovery checks and returns a failure when either one fails.

## Image under test

| Item | Value |
|------|-------|
| Source revision | `ee37020c011094c3b0924e445b998458dbe4f7e4` (working tree clean for `triggarr/`, `Dockerfile`, `entrypoint.sh`, `pyproject.toml`, `uv.lock`) |
| Build command | `docker build -t triggarr-demo:fixed-92 .` |
| Fixed image ID | `sha256:b2d7c07519edc33b6e9722683465804dca82529e0f530397d7e1293660171419` |
| Revision label | empty (a local build sets none; observed, not assumed) |
| Code that runs | `/app/triggarr/` (`import triggarr` printed `/app/triggarr/__init__.py`) |
| Docker server | 29.9.3 |
| Date | 2026-11-30 |

## Control: fixed image

Command, run from the repository root:

```
uv run python -m tests.harness.image_smoke run --image triggarr-demo:fixed-92 --expected-image-id-file <scratch>/fixed.id
```

Exit code: 0. Log: `logs/fixed-control.log`. Quoted lines:

```
[smoke] step F: value list recovered
[smoke] step F: value number recovered
[smoke] step F: value null recovered
[smoke] step G: bounded backups after repeated failed upgrades
[smoke] step G: attempt 1 exit 3 new backup triggarr.v9-backup
[smoke] step G: attempt 2 exit 3 new backup triggarr.v9-backup-20261130T223127257253Z
[smoke] step G: attempt 3 exit 3 new backup triggarr.v9-backup-20261130T223129676411Z
[smoke] step G: attempt 4 exit 3 new backup triggarr.v9-backup-20261130T223131081160Z
[smoke] step G: attempt 5 exit 3 new backup triggarr.v9-backup-20261130T223132666486Z
[smoke] step G: attempt 6 exit 3 new backup triggarr.v9-backup-20261130T223134297763Z
SMOKE PASSED
```

## Without the Phase 87 fix (non-object state file)

Fixing commits: `ead84cb1` and `921dff94`.

Mutation: in `triggarr/state.py`, `load_state`, the two guard lines (`if not isinstance(data, dict):` and the `return _recover_from_bad_state_file(...)` under it) and the blank line after them are removed. Nothing is added. The exact edit is `prefix-87-state.patch` in this folder. It was checked with `git apply --check` and never applied to the repository.

Image (two-line Dockerfile in a scratch directory, no `RUN`, no `LABEL`):

```
FROM triggarr-demo:fixed-92
COPY state.py /app/triggarr/state.py
```

Built with `docker build -t triggarr-demo:prefix-87 <scratch>/prefix-87`. Image ID: `sha256:4fe311b307fb4ff92ce5ffa74fb0a24d6147aa1a5ccc17f5296acb5e75b8f26c`.

Proof that only one file differs: both images hold 172 files under `/app`; the checksum lists differ in exactly one path, `/app/triggarr/state.py` (`logs/manifest-diff-87.txt`). The entry point, command, environment and labels of the two images are identical.

Expected, written down before the run: exit 1; reason `state-recovery-crash`; an `AttributeError` in the crashed container's log; container exit code 3; steps A to D passed first, so it is not a build or setup error.

Command:

```
uv run python -m tests.harness.image_smoke run --image triggarr-demo:prefix-87 --expected-image-id-file <scratch>/prefix-87.id
```

Observed: exit code 1. Log: `logs/prefix-87.log`. Steps A, B, C and D ran before the failure. Quoted lines:

```
[smoke] step D: missing static asset negative
[smoke] step F: non-object state file recovery
[smoke] step F: value list
SMOKE FAILED [state-recovery-crash] value list: container exited after injection with exit code 3; crash markers in log: True
AttributeError: 'list' object has no attribute 'get'
```

Result: matches the expectation.

### Each value on its own

The driver stops at the first failing value, so the same check function was run once per value, each on its own volume. Log: `logs/prefix-87-values.log`.

| Value | Injected bytes | Observed reason |
|-------|----------------|-----------------|
| list | `[]` | `state-recovery-crash` (exit code 3, crash markers in log) |
| number | `42` | `state-recovery-crash` (exit code 3, crash markers in log) |
| null | `null` | `state-recovery-crash` (exit code 3, crash markers in log) |

Command, run from the repository root (exit 0):

```
uv run python <scratch>/per_value.py 2> logs/prefix-87-values.log
```

Script (a throwaway; it holds no password literal and never logs the random one it creates):

```python
"""Run the Phase 87 state recovery check once per injected value, each in isolation."""

import os
import secrets
import sys

sys.path.insert(0, os.getcwd())

from loguru import logger  # noqa: E402

from tests.harness import checks, image_smoke, stack  # noqa: E402

IMAGE = "triggarr-demo:prefix-87"

logger.remove()
logger.add(sys.stderr, format="{message}", level="INFO")

for label, injected in image_smoke._STATE_RECOVERY_CASES:
    session = stack.new_session("smoke")
    try:
        image_smoke._recover_one_state_value(session, IMAGE, "ci-admin", secrets.token_urlsafe(18), {}, label, injected)
        logger.info("value {} ({!r}): passed", label, injected)
    except checks.SmokeCheckError as exc:
        logger.info("value {} ({!r}): failed [{}] {}", label, injected, exc.reason, exc.detail)
    finally:
        session.teardown()
```

## Without the Phase 88 fix (bounded backups)

Fixing commits: `4f646134`, hardened by `5519addc`, `6e94aaea`, `579d734e` and `54c67a12`.

Mutation: in `triggarr/db.py`, `_prune_timestamped_backups`, one bare `return` is added as the first statement after the docstring. Nothing is removed. This switches off both the pruning before and after a backup copy. The exact edit is `prefix-88-db.patch` in this folder (checked with `git apply --check`, never applied to the repository).

Image:

```
FROM triggarr-demo:fixed-92
COPY db.py /app/triggarr/db.py
```

Built with `docker build -t triggarr-demo:prefix-88 <scratch>/prefix-88`. Image ID: `sha256:3d825667bd2e9be7cf4d2dc00b1138661fb574888ded50047df8e100e0f59338`.

Proof that only one file differs: 172 files under `/app`; the checksum lists differ in exactly one path, `/app/triggarr/db.py` (`logs/manifest-diff-88.txt`). Entry point, command, environment and labels are identical to the fixed image.

Expected, written down before the run: exit 1; reason `upgrade-backup-cap`; six backups found where four are expected; the state recovery check and every per-attempt assertion pass first.

Command:

```
uv run python -m tests.harness.image_smoke run --image triggarr-demo:prefix-88 --expected-image-id-file <scratch>/prefix-88.id
```

Observed: exit code 1. Log: `logs/prefix-88.log`. Step F recovered all three values, and all six attempts each exited 3 and added exactly one new backup. Quoted lines:

```
[smoke] step G: attempt 1 exit 3 new backup triggarr.v9-backup
[smoke] step G: attempt 2 exit 3 new backup triggarr.v9-backup-20261130T223332193929Z
[smoke] step G: attempt 3 exit 3 new backup triggarr.v9-backup-20261130T223333638642Z
[smoke] step G: attempt 4 exit 3 new backup triggarr.v9-backup-20261130T223335299436Z
[smoke] step G: attempt 5 exit 3 new backup triggarr.v9-backup-20261130T223336814289Z
[smoke] step G: attempt 6 exit 3 new backup triggarr.v9-backup-20261130T223338248492Z
SMOKE FAILED [upgrade-backup-cap] expected 4 backups, found 6: ['triggarr.v9-backup', 'triggarr.v9-backup-20261130T223332193929Z', 'triggarr.v9-backup-20261130T223333638642Z', 'triggarr.v9-backup-20261130T223335299436Z', 'triggarr.v9-backup-20261130T223336814289Z', 'triggarr.v9-backup-20261130T223338248492Z']
```

Result: matches the expectation.

## Failure propagation

Each pre-fix run ended with exit code 1 from the same command CI runs. The permanent tests that pin this in the entry point are `test_run_returns_1_when_either_recovery_step_fails`, `test_main_returns_1_when_state_recovery_fails` and `test_main_returns_1_when_failed_upgrade_backups_fails` in `tests/test_image_smoke_recovery.py`.

## Summary

| Image | Image ID | Driver exit code | Result |
|-------|----------|------------------|--------|
| fixed (control) | `sha256:b2d7c07519edc33b6e9722683465804dca82529e0f530397d7e1293660171419` | 0 | passed (`SMOKE PASSED`) |
| prefix-87 (no Phase 87 guard) | `sha256:4fe311b307fb4ff92ce5ffa74fb0a24d6147aa1a5ccc17f5296acb5e75b8f26c` | 1 | failed `state-recovery-crash`, as expected |
| prefix-88 (pruning off) | `sha256:3d825667bd2e9be7cf4d2dc00b1138661fb574888ded50047df8e100e0f59338` | 1 | failed `upgrade-backup-cap`, as expected |

No demonstration behaved differently from its expectation.

## Cleanup

The three `triggarr-demo:*` images were removed after capture; `docker images -q triggarr-demo` printed nothing. No labelled container or volume remained. Nothing was pushed or published (no `git push`, `docker push` or `docker login`). The repository's `triggarr/` tree is unchanged and no pre-fix code is in `tests/harness/` or any test. The scratch directory held the pre-fix file copies, build contexts and the per-value script; all were deleted.

## Repeat after review fix round 1 (2026-11-30)

The review fixes WR-01 (`97660056`, upgrade-failure match on one line) and WR-02 (`bcca0f44`, failed `docker run` in step F reported as a setup error) changed both checks after the runs above, which meets this record's own repeat condition. Phase verification repeated Recipes 6 and 7 at `accdf887` (same check code as the last reviewed head `ecb29a4a`), with the same two patches, which still apply cleanly, and the unchanged driver:

| Image | Driver exit | Result | Log |
|---|---|---|---|
| fixed (control) | 0 | `SMOKE PASSED` | `logs/postfix-fixed-control.log` |
| without the Phase 87 guard | 1 | `SMOKE FAILED [state-recovery-crash]` (value list, exit code 3, crash markers present); each value also fails on its own | `logs/postfix-prefix-87.log` |
| with backup pruning disabled | 1 | `SMOKE FAILED [upgrade-backup-cap] expected 4 backups, found 6` | `logs/postfix-prefix-88.log` |

Every Python file in the fixed image matched the tracked tree. Throwaway images were removed and no labelled containers or volumes remained. The logs passed the publication gate (gitleaks, the 32-hex key-shape scan, and a scan for local account, path and host names) before commit.

## What this record does not show

- No GitHub gate evidence: no broken pull request was pushed, so nothing here shows GitHub turning `CI ready` red (D-01).
- Truncated JSON in the state file is not covered (D-09).
- No successful re-upgrade after removing the obstacle (D-16).
- This phase changed `tests/harness/image_smoke.py` and `tests/harness/stack.py`. That meets the written condition to repeat Recipe 1, which is a draft pull request that needs the owner's go-ahead at the time of the push. That repeat was not run as part of this phase, and the decision is the owner's.

## When to repeat

Repeat Recipes 6 and 7 (in `docs/ci-negative-demonstrations.md`) whenever the two recovery checks, their helpers in `tests/harness/`, the staging script, `triggarr/state.py` `load_state`, `triggarr/db.py` backup or migration-runner code or migration v10, or the image-smoke wiring materially change (D-03).
