---
phase: 92-built-image-recovery-demonstration
verified: 2026-11-30T23:22:43Z
status: human_needed
score: 28/28 must-haves verified
has_blocking_gaps: false
overrides_applied: 0
human_verification:
  - test: "After the phase branch is pushed, open the `image-smoke` job of the CI run on that head and read the `Run shipped-image smoke test` step log."
    expected: "The job is green and the log shows `[smoke] step F: value list recovered`, `value number recovered`, `value null recovered`, six `[smoke] step G: attempt N exit 3 new backup ...` lines, then `SMOKE PASSED`. The job stays inside its 15-minute limit."
    why_human: "SMOKE-01 and SMOKE-02 are worded as what the built-image check in CI demonstrates. The steps are wired into the required job and pass locally on the real built image, but they have not yet run on a GitHub Actions runner because the branch is not pushed until phase end. Only a real CI run can show that."
  - test: "Decide whether to add the repeat of Recipes 6 and 7 to the durable record (92-DEMONSTRATIONS.md and logs/)."
    expected: "Either the record gains a dated repeat section for the current check code (source revision, image IDs, exit codes, logs), or the owner records that the existing record is accepted as is."
    why_human: "The recorded pre-fix runs were made at revision ee37020c, before review fixes WR-01 (97660056) and WR-02 (bcca0f44) changed both recovery checks. The project's own rule in docs/ci-negative-demonstrations.md says to repeat Recipes 6 and 7 when the recovery checks change. This verification repeated both runs at the current head and both still fail as expected (see Probe Execution), so the behavior is proven; what is missing is only the durable record of that repeat. Whether to commit it is a record-keeping decision, not a code defect."
  - test: "Decide whether to repeat Recipe 1 (broken entrypoint, draft pull request) for this phase."
    expected: "Owner go-ahead or an explicit decision not to repeat it."
    why_human: "This phase changed tests/harness/image_smoke.py and tests/harness/stack.py, which meets Recipe 1's written repeat condition. 92-DEMONSTRATIONS.md already states this was not run and that the decision is the owner's. It needs a pushed draft pull request, so it cannot be done locally."
---

# Phase 92: Built-Image Recovery Demonstration Verification Report

**Phase Goal:** CI proves, on the real built image, that Triggarr actually recovers from a corrupted state file and that repeated failed upgrades don't pile up backups.
**Verified:** 2026-11-30T23:22:43Z
**Status:** human_needed
**Re-verification:** No (initial verification)
**Head verified:** `accdf887` on branch `phase-92-built-image-recovery-demonstration` (working tree clean before and after)

## Plain-terms result

Everything the phase was meant to build exists, is real, and is connected to the required CI job. Both recovery checks pass on the real built image and both fail when their fix is taken out. I re-ran all three of those runs myself at the current head rather than relying on the recorded ones.

Three things are left for a person, none of them a code defect:

1. The checks have not yet run in GitHub Actions, because the branch is not pushed. The first CI run on the pushed head is the direct proof of "CI proves".
2. The written record of the "fails without the fix" runs is older than the last two changes to the checks. The repeat passed here; whether to add it to the record is the owner's call.
3. Recipe 1's repeat (already flagged in the phase record as the owner's decision).

## Goal Achievement

### Observable Truths (roadmap success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| SC1 | The built-image CI check restarts the container with a non-object state file in place and confirms it comes back healthy. | VERIFIED (CI run not yet observed, see human item 1) | `_step_f_state_recovery` in `tests/harness/image_smoke.py` injects `[]`, `42` and `null` (each on its own volume), restarts, waits for health, logs in, opens the dashboard, checks `state.json` is an object, checks `state.json.corrupt` byte-for-byte by checksum, requires exactly one recovery warning and no crash markers, then restarts once more and requires no new warning. Called from `_run` (line 601). First-hand run on the current built image: all three values recovered, exit 0. |
| SC2 | The built-image CI check simulates repeated failed upgrade attempts and confirms a bounded number of backups remain, with the original still present. | VERIFIED (CI run not yet observed, see human item 1) | `_step_g_failed_upgrade_backups` stages a real schema-v9 database using the image's own migrations plus a leftover `lifetime_stats_v10` table, runs six starts on one volume, and for each requires a non-zero exit, the v10 rollback line naming the table, and exactly one new backup name. Final assertions: original present, set equals original plus the three newest retries, original checksum unchanged and equal to the pre-upgrade database, database unchanged. Called from `_run` (line 603). First-hand run: six attempts each exit 3, four backups remain, exit 0. |
| SC3 | Each recovery demonstration injects a real fault and fails on a build that lacks the corresponding fix. | VERIFIED | Faults are real: actual bytes copied into the volume as `state.json`; a real older-schema database that the product's own migration guard refuses. No test-only switch exists in `triggarr/` (phase commits touch no product file). First-hand repeat at the current head: image without the Phase 87 guard fails `state-recovery-crash` (exit 1); image with pruning disabled fails `upgrade-backup-cap` with six backups found (exit 1). See Probe Execution. |

### Plan must-have truths

| Plan | Truths | Status | Evidence |
|------|--------|--------|----------|
| 92-01 (5) | Inject a file under any plain name; crash-aware health wait; start with no published port; list and hash a volume after its container exited; list-of-strings Docker calls with helpers recorded for teardown | 5/5 VERIFIED | `tests/harness/stack.py`: `seed_volume(dest_name=...)` with `_require_plain_file_name`, `wait_for_health_or_exit` (raises `container-exited` with the exit code), `start_triggarr_unpublished`, `volume_helper_run_args` (entrypoint allowlist, `--network none`, named volume only), `run_volume_helper` (records the container in `finally`), `list_volume_files`, `sha256_volume_file`. All used by steps F and G. |
| 92-02 (7) | Three values, each isolated, healthy plus login plus dashboard; object state and exact set-aside bytes; one warning, no traceback, clean second restart; crash reported at once as `state-recovery-crash`; own named step before log hygiene, failure returns 1; logs captured and cleanup on failure; no pre-fix code in harness, no product change | 7/7 VERIFIED | Code read in full. Amended behavior (WR-02) also present: a failed `docker run` is reported as `state-recovery-start-failed`, not as the recovery defect. Wiring tests are not vacuous: they replace each step with a recorder, run the real `_run`/`main`, and assert order `d < f < g < e` and return value 1 on failure. |
| 92-03 (6) | Genuine v9 database with a real obstacle; six attempts each non-zero, rollback line naming the table, one new backup name; attempt 1 original equals pre-upgrade database; four remain after attempt 6, original and database unchanged; stops at backup assertions; own step, own volume, logs captured, cleanup, failure returns 1 | 6/6 VERIFIED | `tests/harness/fixtures/stage_v9_blocked_db.py` runs inside the image via `python -c` (no host mount). Amended matcher (WR-01) requires the rollback and the table name on the same log line. Comparison is by names before and after each attempt, not by count. |
| 92-04 (7) | Fixed image passes; image without Phase 87 guard fails for the crash defect; image without pruning fails the cap with six where four are expected; record holds revision, patch, image IDs, commands, exit codes, logs; pre-fix images never pushed and removed, no product change; Recipes 6 and 7 in the guide; wording "verified CI wiring and local failure propagation" with no claimed GitHub rejection | 7/7 VERIFIED, with one warning | All record files exist and contain the stated content. Both patches still apply cleanly to the current tree (`git apply --check`). No `triggarr-demo:*` image exists. Warning: the record is for revision `ee37020c` and was not refreshed after WR-01/WR-02 (human item 2). |

**Score:** 28/28 truths verified (3 roadmap criteria plus 25 plan truths)

### Owner decisions (92-CONTEXT.md) honored

| Decision | Honored | Evidence |
|----------|---------|----------|
| D-01 local evidence only, nothing pushed, no broken draft PRs | Yes | Branch unpushed; record states no push; no claim of a GitHub rejection anywhere. |
| D-02 fixed pass, pre-fix fail for the expected defect, reproducibility record | Yes | Record complete for `ee37020c`; repeated here at `accdf887`. |
| D-03 one-time demonstrations, positive checks in every run, no pre-fix code in harness | Yes | No pre-fix code in `tests/harness/`. Repeat rule triggered by WR-01/WR-02: see human item 2. |
| D-04 Recipes in `docs/ci-negative-demonstrations.md` linking to durable logs | Yes | Recipes 6 and 7 present, each linking to 92-DEMONSTRATIONS.md. |
| D-05 inside the existing required `image-smoke` job, no new job, required set unchanged | Yes | `.github/workflows/ci.yml` untouched by this phase; line 278 runs `python -m tests.harness.image_smoke run`; `ci-ready` still needs `image-smoke`. |
| D-06 distinct step names, useful failure logs, non-zero on failure | Yes | "step F" / "step G" log lines; distinct failure reasons; `_run` returns 1 and dumps redacted logs. |
| D-07 own containers and volume per check, logs before cleanup, cleanup on failure | Yes | `try/finally` in both steps; no labelled container or volume left after four runs here. |
| D-08 permanent wiring test plus recorded local failure propagation | Yes | 14 wiring and propagation tests in `tests/test_image_smoke_recovery.py`. |
| D-09 `[]`, `42`, `null`; truncated JSON out of scope | Yes | `_STATE_RECOVERY_CASES`. |
| D-10 all five assertions per value | Yes | See SC1. |
| D-11 genuine older schema, real obstacle, no product switch | Yes | Staging script; no product file changed. |
| D-12 blocker fails after backup, same on all six, source stays at old schema | Yes | Six attempts each exit 3 with a new backup; database checksum unchanged. |
| D-13 six attempts, exactly four backups, original plus three newest | Yes | `_expected_final_backups` uses observed creation order. |
| D-14 non-zero exit, blocker identified by meaning, new backup by name | Yes | Tightened by WR-01. |
| D-15 original checksum after attempts 1 and 6, and equal to the source database | Yes | `upgrade-original-mismatch` / `upgrade-original-changed` / `upgrade-source-changed`. |
| D-16 stops at backup assertions | Yes | One writable helper call, six starts, nothing after. |

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `tests/harness/stack.py` | Docker helpers for the recovery checks | VERIFIED | +182 lines; every helper is called by step F or G. |
| `tests/harness/image_smoke.py` | Steps F and G and their call from `_run` | VERIFIED | 635 lines; steps substantive, wired, exercised against a real image. |
| `tests/harness/fixtures/stage_v9_blocked_db.py` | In-image staging script | VERIFIED | 59 lines; read and passed as text by step G; staging succeeded in three real runs. |
| `tests/test_image_smoke_recovery.py` | Matcher, scripted-step, wiring and propagation tests | VERIFIED | 59 test functions, all pass. |
| `tests/test_ci_harness_stack.py` | Docker-free tests for the new helpers | VERIFIED | Passes. |
| `92-DEMONSTRATIONS.md`, two patch files, six log files | Durable record | VERIFIED (stale relative to WR-01/WR-02) | Contents match the plan's `contains` strings. |
| `docs/ci-negative-demonstrations.md` | Recipes 6 and 7, repeat rule, evidence location | VERIFIED | Lines 360-460, 479-498, 572-581. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `.github/workflows/ci.yml` `image-smoke` job | `tests/harness/image_smoke.py` `main` | `uv run --no-sync python -m tests.harness.image_smoke run --image triggarr:ci-test ...` (line 278) | WIRED | Pinned by `tests/test_github_workflows.py`. |
| `CI ready` | `image-smoke` | `needs:` list and required set (lines 426, 436) | WIRED | Unchanged by this phase; guard tests pass. |
| `_run` | `_step_f_state_recovery` | direct call, line 601 | WIRED | Between step D and step E. |
| `_run` | `_step_g_failed_upgrade_backups` | direct call, line 603 | WIRED | After F, before E. |
| step F | `stack.seed_volume(dest_name="state.json")` | host temp file with the exact bytes | WIRED | |
| step F | `stack.wait_for_health_or_exit` | `container-exited` re-raised as `state-recovery-crash` | WIRED | Observed producing that reason on a real pre-fix image. |
| step G | staging script | file text as the `-c` argument of a helper container | WIRED | |
| step G | `stack.list_volume_files` / `sha256_volume_file` | before/after name sets and checksums | WIRED | |
| Recipes 6 and 7 | `92-DEMONSTRATIONS.md` | relative path in each recipe | WIRED | |

### Data-Flow Trace (Level 4)

Not applicable: no component renders dynamic data. The equivalent question, "do the checks look at real product output", is answered by the probe runs below (real container exit codes, real log lines, real files on the volume).

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Harness, wiring and CI-gate guard tests | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_docs_accuracy.py -q` | 268 passed | PASS |
| Lint on the harness and its tests | `uv run ruff check tests/harness tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py` | All checks passed | PASS |
| Recorded patches still apply to the current tree | `git apply --check` on both patch files | both apply | PASS |
| Local image matches the current product code | checksum list of `/app/triggarr` in the image against the tracked `triggarr/` tree | every Python file identical; only the generated `output.css` differs | PASS |
| Full suite | not re-run here; orchestrator observed `uv run pytest tests/ -x -q`: 4081 passed, 1 skipped at the reviewed head | cited, not first-hand | CITED |

### Probe Execution

Run first-hand during this verification at head `accdf887`, with the unchanged driver command CI uses. The pre-fix images were built in a scratch directory as `FROM` the current image plus one `COPY` of a patched file (the recorded patches applied to copies, never to the repository), and were removed afterwards.

| Probe | Command | Result | Status |
|-------|---------|--------|--------|
| Current built image (control), ID `sha256:1a0b267e...9512` | `uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file <scratch>/fixed.id` | exit 0. Step F: list, number, null recovered. Step G: six attempts each exit 3, one original plus distinct timestamped backups. `SMOKE PASSED` | PASS |
| Without the Phase 87 guard, ID `sha256:d9d8bf2d...6bfa` | same command, pre-fix image | exit 1. Steps A to D passed first. `SMOKE FAILED [state-recovery-crash] value list: container exited after injection with exit code 3; crash markers in log: True`; log shows `AttributeError: 'list' object has no attribute 'get'` | FAILS AS EXPECTED |
| Same image, each value on its own | throwaway script calling `_recover_one_state_value` once per value | list, number and null each `state-recovery-crash`, exit code 3 | FAILS AS EXPECTED |
| With backup pruning disabled, ID `sha256:3229e101...fc1e` | same command, pre-fix image | exit 1. Step F recovered all three values; all six attempts exit 3 with one new backup each; `SMOKE FAILED [upgrade-backup-cap] expected 4 backups, found 6` | FAILS AS EXPECTED |

Cleanup confirmed: no throwaway image, no labelled container or volume left; `git status` clean apart from this report.

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|-------------|-------------|--------|----------|
| SMOKE-01 | 92-01, 92-02 | The built-image check in CI demonstrates recovery after a restart with a non-object state file: the container comes back healthy. | SATISFIED in code and locally; CI run pending | SC1. |
| SMOKE-02 | 92-01, 92-03 | The built-image check in CI demonstrates that repeated failed upgrade attempts leave a bounded number of backups, with the original still present. | SATISFIED in code and locally; CI run pending | SC2. |
| SMOKE-03 | 92-04 | Each recovery demonstration injects a real fault and fails when the corresponding fix is absent. | SATISFIED | SC3. Local evidence is the standard the owner set (D-01); the wording does not require a CI run. |

All three IDs mapped to Phase 92 in REQUIREMENTS.md are claimed by a plan; none is orphaned.

Bookkeeping note for the orchestrator (not edited here): REQUIREMENTS.md currently shows SMOKE-01 checked and "Complete" while SMOKE-02 and SMOKE-03 are unchecked and "Pending". The three should be brought to one consistent state when the phase is closed, and SMOKE-01 and SMOKE-02 are best not called complete before the first CI run on the pushed head.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (none) | - | No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK`, placeholder text, skipped or expected-fail test in any file this phase changed | - | - |
| `tests/harness/image_smoke.py` | 466-467 | Step G registers the container for its own cleanup only after the start returns (Codex F001, low) | Info | Already in the backlog by owner stopping rule. Session teardown still removes labelled containers; no leak seen in four runs. |

No API key, password or other secret appears in the driver's failure messages; Docker output is not echoed, and failure log dumps are redacted.

### Human Verification Required

### 1. First CI run on the pushed head

**Test:** After the phase branch is pushed, open the `image-smoke` job of that CI run and read the `Run shipped-image smoke test` step.
**Expected:** Green job; the log shows the three `step F: value ... recovered` lines, six `step G: attempt N exit 3 new backup ...` lines and `SMOKE PASSED`; run time inside the job's 15-minute limit.
**Why human:** The requirements say what the check "in CI" demonstrates. Wiring is verified and the local runs pass, but no GitHub Actions run of these steps exists yet. Each local run of the whole driver took roughly two minutes, so the time limit is not expected to be a problem, but a CI runner is a different machine.

### 2. Record the repeat of Recipes 6 and 7, or accept the existing record

**Test:** Decide whether to add a dated repeat section to 92-DEMONSTRATIONS.md and the matching logs.
**Expected:** A recorded repeat for the current check code, or an owner note that the existing record stands.
**Why human:** The recorded runs predate review fixes WR-01 and WR-02, which changed both checks. The guide's own rule says to repeat in that case. The repeat was done in this verification and matched the expectations exactly, so nothing is wrong with the checks; the open point is only whether the durable record should show it. The driver output from this verification's runs is available in the session scratch directory if the orchestrator wants to commit it (run the publication gate first, as for any evidence file).

### 3. Recipe 1 repeat (draft pull request)

**Test:** Decide whether to repeat Recipe 1 for this phase's changes to the smoke driver.
**Expected:** Owner go-ahead or an explicit decision not to.
**Why human:** Already flagged in 92-DEMONSTRATIONS.md as the owner's decision; it needs a pushed draft pull request.

### Gaps Summary

No blocking gaps. The phase goal's content is achieved: both recovery checks exist, are substantive, are part of the entry point that the required `image-smoke` job runs, pass on the real built image, and fail when their fix is removed (re-proven at the current head). The status is `human_needed` rather than `passed` because the one thing "CI proves" literally needs, a run in GitHub Actions on the pushed head, cannot happen until the branch is pushed, and because two record-keeping decisions belong to the owner.

---

_Verified: 2026-11-30T23:22:43Z_
_Verifier: Claude (bm-verifier)_
