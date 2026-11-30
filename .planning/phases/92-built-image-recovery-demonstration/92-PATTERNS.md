# Phase 92: Built-Image Recovery Demonstration - Pattern Map

**Mapped:** 2026-11-30
**Files analyzed:** 9 (4 modified, 3 new code/test/fixture, 1 docs modified, evidence files new)
**Analogs found:** 9 / 9 (staging script fixture is role-match only; see "No Analog Found")

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `tests/harness/image_smoke.py` (mod: `_step_f_state_recovery`, `_step_g_failed_upgrade_backups`, `_run` wiring, matchers) | CI driver / test-step | request-response + file-I/O (docker CLI) | same file: `_step_a_first_run`, `_step_c_restart`, `_step_d_missing_static_asset` | exact |
| `tests/harness/stack.py` (mod: helper-run argv builder, `wait_for_health_or_exit`, `seed_volume(dest_name=)`, no-publish start variant, list/hash helpers) | utility (docker argv builders + lifecycle) | request-response | same file: `triggarr_run_args`, `seed_volume`, `wait_for_exit`, `wait_for_http_health` | exact |
| `tests/harness/checks.py` (mod, only if a new reason-coded check is added; likely reused as-is) | utility | request-response | same file: `SmokeCheckError`, `expect_failure` | exact |
| `tests/harness/fixtures/stage_v9_blocked_db.py` (new) | config/fixture (in-container staging script) | batch (one-shot DB write) | `tests/harness/arr_stub.py` (stdlib script run in the image) + inline `python -c` in `_step_d_missing_static_asset` | role-match |
| `tests/test_image_smoke_recovery.py` (new) | test | request-response (monkeypatched, no Docker) | `tests/test_ci_harness_stack.py` (stubbed `run_docker`) | role-match |
| `tests/test_ci_harness_stack.py` (mod: tests for new stack helpers) | test | request-response | same file: `test_seed_volume_creates_copies_and_removes`, `test_wait_for_exit_*` | exact |
| `docs/ci-negative-demonstrations.md` (mod: Recipe 6 + Recipe 7, "When to repeat") | docs | n/a | same file: Recipes 1 and 4, "When to repeat" | exact |
| `.planning/phases/92-.../92-DEMONSTRATIONS.md` + `logs/` + `prefix-*.patch` (new evidence) | docs/evidence | n/a | `.planning/phases/82-ci-tests-what-we-ship/82-DEMONSTRATIONS.md` | exact |

## Pattern Assignments

### `tests/harness/image_smoke.py` (CI driver step, docker-CLI request-response)

**Analog:** itself. New steps mirror `_step_a_first_run` (lines 59-83) for lifecycle, `_step_c_restart` (138-170) for restart + login, `_step_d` (173-183) for negative shape.

**Imports/constants pattern** (lines 21-43): add `hashlib`, `json`, `re` stdlib imports in the sorted block; keep `from tests.harness import checks, stack`. Timeouts are module constants:
```python
from loguru import logger

from tests.harness import checks, stack

_HARNESS_DIR = Path(__file__).resolve().parent
_FIXTURE_PATH = _HARNESS_DIR / "fixtures" / "triggarr-ci.toml"

_FIRST_RUN_EXIT_TIMEOUT = 60.0
_RESTART_HEALTH_TIMEOUT = 90.0
_LOG_TAIL_LINES = 200
```
Add `_STAGE_SCRIPT_PATH = _HARNESS_DIR / "fixtures" / "stage_v9_blocked_db.py"`, compiled matchers (`_RECOVERY_WARNING`, `_MIGRATION_FAILURE`, `_BACKUP_NAME`) per RESEARCH "Meaning matchers", and timeout constants in the same style.

**Step shape** (lines 59-83, `_step_a_first_run`): log `"[smoke] step X: ..."`, create volume via `stack.create_volume(session, role)`, start via `stack.start_triggarr(session, role=..., image=..., volume=..., network=None)`, assert with `raise checks.SmokeCheckError(reason, detail)`, clean up with `stack.stop_and_remove(name)` and `docker volume rm`:
```python
logger.info("[smoke] step A: first-run default-config exit")
volume = stack.create_volume(session, "firstrun-config")
name, _port = stack.start_triggarr(session, role="firstrun", image=image, volume=volume, network=None)
exit_code = stack.wait_for_exit(name, _FIRST_RUN_EXIT_TIMEOUT)
boot_logs = stack.container_logs(name)
if exit_code != 1 or "Default config written to" not in boot_logs:
    raise checks.SmokeCheckError(
        "first-run", f"expected exit 1 with a default-config log line, got exit={exit_code}"
    )
```

**Restart + login pattern** (lines 161-168, `_step_c_restart`) for SMOKE-01 start #2:
```python
stack.wait_for_http_health(base, _RESTART_HEALTH_TIMEOUT)   # F must use stack.wait_for_health_or_exit instead
checks.check_setup_closed(base)
cookie = checks.login(base, username, disposable_password)
checks.check_dashboard(base, cookie)
```
Setup on start #1 follows step B (lines 120-127): `checks.complete_setup(base, username, disposable_password)`.

**Seeding the fixture config** (line 108-109):
```python
config_volume = stack.create_volume(session, "config")
stack.seed_volume(session, "config-seed", image=image, volume=config_volume, config_file=_FIXTURE_PATH)
```
For SMOKE-01 injection call `seed_volume(..., dest_name="state.json")` with a host temp file (use `tmp` via `tempfile.TemporaryDirectory`, written as exact bytes, no trailing newline). Note the fixture points at `http://arr-stub:9696`; with `network=None` that only produces ConnectError warnings (not tracebacks), so no stub is needed (RESEARCH).

**Negative/in-container read pattern** (lines 176-183): use `stack.exec_in(name, ["cat", "/config/state.json"])` and `["sha256sum", "/config/state.json.corrupt"]` while running; `exec_in(..., user="0")` for root.

**Log collection + cleanup on failure** (lines 186-209, 212-264): per-container logs go in `collected_logs[role]` BEFORE removal; register live containers in `known_names` only if they outlive the step. New steps take `session, image, username, disposable_password, collected_logs` (and any `secret_values` consumer is `_dump_logs`). Since cleanup must run on failure, wrap each step body in `try/finally` that stores logs and calls `stack.stop_and_remove` / `run_docker([... "rm", "-f"])` with `check=False`; `session.teardown()` in `_run`'s `finally` (lines 263-264) remains the backstop.

**`_run` wiring** (lines 249-253): insert the new calls between D and E, as module-level names looked up at call time (required for monkeypatching in the wiring test):
```python
_step_d_missing_static_asset(app2_name, app2_base)

_step_f_state_recovery(session, image, username, disposable_password, collected_logs)
_step_g_failed_upgrade_backups(session, image, collected_logs)

_step_e_log_hygiene(known_names, collected_logs, secret_values)
```
**Error handling** (lines 255-262): `SmokeCheckError` -> `logger.error("SMOKE FAILED [{}] {}", exc.reason, exc.detail)` + `_dump_logs` + `return 1`; any other exception -> `"unexpected-error"`, return 1. Do not change this boundary; the new steps rely on it for non-zero propagation (D-06, D-08). Detail strings must carry only file names, hashes, counts, exit codes -- never passwords.

**Convention:** loguru only, never `print`; ruff line length 120.

---

### `tests/harness/stack.py` (utility, docker argv builders)

**Analog:** itself.

**Pure argv builder pattern** (lines 129-169, `triggarr_run_args`): keyword-only args, returns `list[str]`, `"docker"` first, label `f"{SESSION_LABEL}={session_id}"`, the only mount is the named volume. Model the new helper-container builder (for `docker run --rm --user 0 -v VOL:/config --entrypoint python IMAGE -c SCRIPT`) on `stub_run_args` (lines 172-213), which already places `--entrypoint python` before the image:
```python
"--entrypoint",
"python",
image,
"/stub/arr_stub.py",
```
Keep it a separate builder: `test_triggarr_run_args_never_has_entrypoint_or_privileged` applies only to `triggarr_run_args`. For SMOKE-02 attempts add a `publish_port: bool = True` kwarg (or sibling builder) that omits `-p 127.0.0.1::8484`, and a `start_*` variant that skips `published_port` (lines 273-287), because `docker port` on a fast-exiting container can return empty (RESEARCH Pitfall 2).

**`seed_volume` generalization** (lines 239-270): add `dest_name: str = "triggarr.toml"` and change line 269 to `f"{name}:/config/{dest_name}"`. Existing call sites remain valid:
```python
run_docker(["docker", "cp", str(config_file), f"{name}:/config/triggarr.toml"])
```
The container name is recorded with `session.record("container", name)` before `docker rm` (line 268-270); each seed/helper call needs a distinct `role` string.

**Wait helper pattern** (lines 324-370): `wait_for_http_health` (poll loop catching `(SmokeCheckError, OSError)`) and `wait_for_exit` (inspect `{{.State.Running}}` then `{{.State.ExitCode}}`). `wait_for_health_or_exit` combines them (full sketch in RESEARCH "Healthy-or-exited wait"); keep `poll_interval` kwarg and `time.monotonic()` deadline. Raise `SmokeCheckError("container-exited", ...)` with exit code, and have the step re-raise as a recovery-specific reason.

**Read helpers for an exited container:** `exec_in` (lines 373-381) cannot run on an exited container; use the new `docker run --rm` helper builder with `--entrypoint ls|sha256sum`. All calls go through `run_docker` (list argv, `shell=False`, lines 55-70). Note `test_no_shell_true_anywhere_in_stack_module` (test line 586) scans this module: do not introduce `shell=True`.

---

### `tests/harness/fixtures/stage_v9_blocked_db.py` (in-container staging script, batch)

**Analog:** role-match `tests/harness/arr_stub.py` (stdlib-style script executed inside the image) and the inline snippet in `_step_d` (`python -c "from triggarr.web.routes import STATIC_DIR; print(STATIC_DIR)"`).

**Pattern to copy:** RESEARCH "Pattern 2" script verbatim (delete all `d.MIGRATIONS` keys >= 10, `PRAGMA journal_mode=WAL`, `d.init_db(c, DB)`, assert schema version 9, insert sentinel `search_history` row, `CREATE TABLE lifetime_stats_v10 (x INTEGER)`, `ALTER TABLE lifetime_stats ADD COLUMN extra TEXT`, unlink `/config/triggarr.v0-backup`). Read it from disk in the step and pass as the single `-c` argv element (no host mount). Keep ruff clean (it is linted with `tests/`); docstring must say the blocker is the v10 leftover-table guard and the demonstration must be repeated if v10 or the runner changes (Pitfall 8).

---

### `tests/test_image_smoke_recovery.py` (new test, no Docker)

**Analog:** `tests/test_ci_harness_stack.py` for style (module docstring stating "never touch a real Docker daemon", `from __future__ import annotations`, `pytest.MonkeyPatch`, section-banner comments, type-annotated fakes).

**Stubbed run_docker pattern** (test lines 288-316):
```python
def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
    issued.append(args)
    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

monkeypatch.setattr(stack, "run_docker", fake_run_docker)
session = stack.new_session("smoke")
```
**Wiring test pattern** (per RESEARCH "Wiring test"): `from tests.harness import checks, image_smoke, stack`; monkeypatch `image_smoke.stack.assert_image_identity` to a no-op and each module-level step (`_step_a_first_run`, `_step_b_seeded_run` returning `("n", "v", "a", "http://x")`, `_step_c_restart` returning `("a2", "http://x")`, `_step_d_missing_static_asset`, `_step_e_log_hygiene`, `_step_f_state_recovery`, `_step_g_failed_upgrade_backups`) with recorders appending to a shared `calls` list; write `id_file = tmp_path / "id.txt"`; assert `image_smoke._run("img", id_file) == 0`, both F and G present, and `calls.index("f") < calls.index("e")` (same for g). Parametrize F-raises / G-raises with `checks.SmokeCheckError("state-recovery", "x")` and assert `_run(...) == 1` and `image_smoke.main(["run", "--image", "img", "--expected-image-id-file", str(id_file)]) == 1`; add a non-`SmokeCheckError` case also returning 1. `session.teardown()` with nothing recorded runs no Docker.

**Pure-function tests:** matchers (warning matches `State file /config/state.json held a list where a JSON object was expected; ... reset to defaults`, not unrelated lines), backup-name regex, expected-final-set computation (`{canonical} | created[-3:]`), new argv builders (list of `str`, no `--privileged`, only the named volume mounted, `--entrypoint` before the image).

Existing guard tests (`tests/test_github_workflows.py::test_image_smoke_runs_harness_and_rehearsal` line 549, `tests/test_ci_gate.py`, `tests/test_required_jobs_no_skip.py`) are NOT edited; no existing test imports `image_smoke`.

---

### `tests/test_ci_harness_stack.py` (mod)

**Analog:** itself. Add tests next to the existing ones:
- `seed_volume(dest_name=...)`: copy `test_seed_volume_creates_copies_and_removes` (288-316), then assert some issued call equals `["docker", "cp", str(file), f"{name}:/config/state.json"]` and that the default still targets `triggarr.toml`.
- `wait_for_health_or_exit`: copy the style of `test_wait_for_http_health_times_out` (393), `..._succeeds_once_check_passes` (432) and `test_wait_for_exit_returns_exit_code` (467) with `monkeypatch.setattr(stack.checks, "check_health", ...)` and a fake `run_docker` returning `"false"` / exit code; assert `SmokeCheckError.reason == "container-exited"`.
- Argv builder tests modeled on `test_triggarr_run_args_never_mounts_a_filesystem_path` (67) and `test_stub_run_args_shape` (109).

---

### `docs/ci-negative-demonstrations.md` (mod: Recipes 6 and 7)

**Analog:** Recipe 1 (131-172) and Recipe 4 (248-295). Copy the heading and bold-label structure:
```
## Recipe 6: <title> (<evidence kind>)

**Purpose:** ...
**Mutation:** ... (exact patch, kept as `prefix-87-state.patch` in the phase folder)
**Expected failure:** ...
**Recipe (local, nothing pushed):** numbered steps
**Evidence fields:** ...
**Restore:** ...
**Repeat when (D-09):** ...
```
Content comes from RESEARCH "SMOKE-03 findings": 6-step throwaway image recipe (identify image ID, scratch dir, `FROM IMAGE` + `COPY` of one file, manifest diff via `find /app -type f -exec sha256sum {} + | sort -k2`, run driver with the pre-fix id file, `docker rmi` demo tags). Recipe 6: delete the 3-line non-object guard in `triggarr/state.py` `load_state`; expected failure is the state-recovery crash reason with `AttributeError`. Recipe 7: insert `return` after the docstring of `_prune_timestamped_backups` in `triggarr/db.py`; expected failure is the `upgrade-backup-cap` assertion (6 files instead of 4). Use the evidence wording "verified CI wiring and local failure propagation" (D-08); this is evidence kind (i)-style local demonstration, explicitly NOT gate-enforcement or "observed GitHub rejection". Also update the "When to repeat a demonstration (D-09)" bullets (lines 370-379): add Recipes 6/7 repeat triggers (recovery steps in `image_smoke.py`, `stack.py` helpers, `state.py` load path, `db.py` backup/migration v10 or runner). Link each recipe to `.planning/phases/92-built-image-recovery-demonstration/92-DEMONSTRATIONS.md` and `logs/` (see "Durable evidence location", line 458).

---

### Phase evidence: `92-DEMONSTRATIONS.md`, `logs/`, `prefix-*.patch`

**Analog:** `.planning/phases/82-ci-tests-what-we-ship/82-DEMONSTRATIONS.md`. Copy structure: intro stating evidence kinds and recipes link; "Audited image under test" table (Image ID, revision label, source SHA); per-recipe section with Mutation / Expected / Observed; a control run of the fixed image; manifest proof ("differs only in `/app/triggarr/state.py`" with file count); later "Re-run with recorded image IDs" table pattern (Image | Image ID | Result). Record variant image IDs, exact commands, exit codes and raw logs up front (82's first run had to be redone because it did not). Also record the local failure-propagation run (exit code 1, `SMOKE FAILED` line). New `.planning` files need `git add -f`.

## Shared Patterns

### Reason-coded failures
**Source:** `tests/harness/checks.py` lines 30-42
**Apply to:** every new assertion in steps F and G
```python
class SmokeCheckError(AssertionError):
    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"[{reason}] {detail}")
```
Recommended reasons: `state-recovery`, `state-recovery-crash`, `upgrade-exit-zero`, `upgrade-wrong-failure`, `upgrade-backup-missing`, `upgrade-backup-cap`, `upgrade-original-changed`, `upgrade-original-mismatch`. Details never include secrets (T-82-08).

### Single Docker choke point and exact-name teardown
**Source:** `tests/harness/stack.py` lines 55-70 (`run_docker`), 94-119 (`teardown`)
**Apply to:** all new Docker calls; every created container/volume must be `session.record`ed (via `create_volume`, `start_*`, `seed_volume`, or a recorded helper container), list argv only, `shell=False`.

### Named-failure negative
**Source:** `tests/harness/checks.py` lines 212-235 (`expect_failure`), used at `image_smoke.py` line 182
**Apply to:** only if a permanent in-harness negative is wanted; D-03 forbids a pre-fix implementation in the permanent harness, so recovery negatives are one-time recorded demos, not `expect_failure` steps.

### Log capture and redaction
**Source:** `tests/harness/image_smoke.py` lines 186-209
**Apply to:** F and G. Store logs in `collected_logs[role]` before removal; `disposable_password` is already in `secret_values` (line 222), so F/G must run before `_step_e_log_hygiene` so the scan covers them.

### Fixed-image vs pre-fix demonstration recipe
**Source:** `82-DEMONSTRATIONS.md` + `docs/ci-negative-demonstrations.md` Recipe format
**Apply to:** SMOKE-03 evidence; `FROM` image + `COPY` only, no RUN/LABEL, tag `triggarr-demo:*`, never pushed, removed after capture.

## Conventions

Derivation via `gsd-tools verify conventions --derive --scope tests/harness` returned `{"skipped": true, "reason": "no-app-files"}`; convention derivation skipped (no-app-files). Observed locally in the files read: snake_case files and identifiers, `_leading_underscore` private step functions/constants, `from __future__ import annotations`, absolute imports `from tests.harness import ...`, one `_step_*` function per check, loguru only.

| Axis | Dominant (observed) | Status |
|------|---------------------|--------|
| File-name casing | snake_case (`image_smoke.py`, `artifact_scan.py`); fixture `triggarr-ci.toml` is kebab-case | named contract for `.py` |
| Identifier casing | snake_case functions/vars, UPPER_SNAKE constants, PascalCase classes | named contract |
| Export style | module-level public names, no `__all__` | named contract |
| Import style | absolute `from tests.harness import checks, stack` | named contract |

Contested hotspots (author's choice): the CJS<->SDK dual resolver (`bin/lib/**` CJS `module.exports`/`require`; `sdk/src/**` ESM `export`/`import`) is contested only repo-wide; each half is internally consistent per directory. It does not apply to this Python phase; match the local style of `tests/harness/`.

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `tests/harness/fixtures/stage_v9_blocked_db.py` | in-container staging script | batch | No existing script stages a DB inside the image; use RESEARCH Pattern 2 (verified locally) with `arr_stub.py` as only stylistic reference |
| Helper `docker run --rm --entrypoint ...` volume reader | utility | request-response | Closest is `stub_run_args`; no existing helper inspects an exited container's volume |

## Metadata

**Analog search scope:** `tests/harness/`, `tests/test_ci_harness_stack.py`, `tests/test_github_workflows.py`, `docs/ci-negative-demonstrations.md`, `.planning/phases/82-ci-tests-what-we-ship/`
**Files scanned:** 8 read in full or in relevant ranges
**Pattern extraction date:** 2026-11-30
**Do not touch:** `.github/**`, `tests/test_required_jobs_no_skip.py`, `tests/test_ci_gate.py` (classification-sensitive; D-05)
