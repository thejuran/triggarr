# Phase 92: Built-Image Recovery Demonstration - Context

**Gathered:** 2026-11-30
**Status:** Ready for planning

<domain>
## Phase Boundary

CI proves, on the real built image, that Triggarr recovers from a non-object state file (SMOKE-01) and that repeated failed upgrade attempts leave a bounded set of backups with the original intact (SMOKE-02). Each recovery check is shown to fail on a build that lacks the corresponding fix (SMOKE-03). The phase demonstrates the Phase 87 and Phase 88 fixes; it adds no product behavior.

</domain>

<decisions>
## Implementation Decisions

### Proving "fails without the fix" (SMOKE-03)
- **D-01:** Evidence is local only: a throwaway image with the pre-fix code, never pushed. No deliberately broken draft PRs (they would be needed only if proving GitHub's merge gate itself were an explicit requirement, which it is not).
- **D-02:** For each fix (Phase 87 non-object state recovery, Phase 88 bounded backups), keep:
  - fixed image: the recovery check passes;
  - pre-fix image: the same check fails for the expected recovery defect, not a build or setup error;
  - reproducibility: source revisions, the exact revert or patch, image identifiers, commands, exit codes and logs.
- **D-03:** The without-fix demonstrations are one-time and recorded, not part of every CI run. The positive recovery checks run in every CI run. No pre-fix implementation is kept in the permanent test harness. Repeat the demonstration whenever the recovery checks or the relevant CI wiring materially change.
- **D-04:** Evidence lives as new reproducible recipes in `docs/ci-negative-demonstrations.md` (Phase 82 format), each linking to durable logs in this phase folder. Record both the fixed-image pass and the pre-fix-image failure, with expected versus observed failure.

### Where the checks run
- **D-05:** Both recovery checks run inside the existing required `image-smoke` job, as new steps of `tests/harness/image_smoke.py`. No new CI job, no change to the required-job list.
- **D-06:** Each check has a distinct step name and useful failure logs; any failure produces a non-zero job result.
- **D-07:** Each recovery check uses its own fresh containers and clean volume, so it cannot affect the other smoke checks and results do not depend on order. Within a check, the same volume is reused across its restarts or upgrade attempts. Container logs are captured before cleanup, and cleanup runs even when the check fails.
- **D-08:** Wiring proof: a permanent test asserts that the image-smoke entry point runs both recovery checks and that a failure in either produces a non-zero exit, plus a recorded local demonstration of that failure propagation. Combined with the existing guard that `CI ready` requires `image-smoke`, this is described as verified CI wiring and local failure propagation, never as an observed GitHub rejection of a broken PR.

### Non-object state file (SMOKE-01)
- **D-09:** Inject each of `[]`, `42` and `null`, each in its own isolated run. Truncated JSON is out of scope for this check.
- **D-10:** For each injected value, assert all of:
  - the container starts successfully, `/health` is OK and the admin can log in (not merely "the container stays running");
  - the recovered `state.json` parses as a JSON object;
  - the set-aside copy (`state.json.corrupt`, Phase 87 D-08) holds exactly the injected bytes;
  - one recovery warning is in the container log, matched by meaning rather than exact wording, with no recovery-related traceback;
  - a second restart starts cleanly and produces no new corruption-recovery warning.

### Failed upgrade (SMOKE-02)
- **D-11:** Stage the failure with a genuine older-schema database plus a real obstacle the migration cannot pass. The image's own backup and migration path runs. No test-only failure switch in the product.
- **D-12:** The blocker must fail after the backup is created, behave the same way on all six attempts, and leave the source database at the old schema. The researcher/planner chooses the concrete blocker.
- **D-13:** Run six failed attempts on the same volume. After the sixth, exactly four backups remain: the original (canonical `<db>.v{current}-backup`, Phase 88 D-02) plus the three most recent timestamped retry backups.
- **D-14:** Every attempt must show:
  - a non-zero exit;
  - a migration error identifying the chosen blocker (matched by meaning);
  - evidence that a new backup was created, by comparing backup file names before and after the attempt rather than counts (pruning keeps the count steady once the cap is reached).
  On attempt 1, also verify creation of the original backup. An unrelated startup failure must never count as a pass.
- **D-15:** Record the original backup's path and checksum after attempt 1, and verify the same file exists with the same checksum after attempt 6. Also confirm that the original backup matches the pre-upgrade source database, so an unchanged but wrong backup cannot pass.
- **D-16:** The check stops at the backup assertions. It does not remove the blocker and re-run a successful upgrade; that recovery stays in existing tests.

### Claude's Discretion
- The concrete migration blocker and how the older-schema database is produced (D-11, D-12), within the no-product-switch rule.
- Exact step names, helper structure in `tests/harness/`, and the log-meaning matchers.
- How the pre-fix throwaway image is built (for example `FROM` the audited image with the pre-fix module swapped in, following the Phase 82 recipe pattern), as long as D-02's reproducibility record is complete.

</decisions>

<specifics>
## Specific Ideas

- Follow the existing permanent negative in `image_smoke.py` (`_step_d_missing_static_asset`) for shape, but the recovery negatives themselves are one-time recorded demonstrations (D-03), not permanent steps.
- Wording for the wiring evidence: "verified CI wiring and local failure propagation" (D-08).

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements and scope
- `.planning/REQUIREMENTS.md` — SMOKE-01, SMOKE-02, SMOKE-03; CONSIST-03; BKUP-01, BKUP-02
- `.planning/ROADMAP.md` — Phase 92 goal and success criteria

### Behavior under test
- `.planning/phases/87-settings-state-file-safety/87-CONTEXT.md` — D-08/D-09: non-object state reset, single set-aside copy
- `.planning/phases/88-bounded-upgrade-backups-telemetry-regression/88-CONTEXT.md` — D-02..D-09: canonical original plus 3 timestamped retry backups, timestamp ordering, prune logging
- `triggarr/state.py` — `load_state` non-object recovery and set-aside
- `triggarr/db.py` — `init_db`, `run_migrations`, `_prune_timestamped_backups`, pre-upgrade backup naming

### Built-image harness and CI
- `tests/harness/image_smoke.py` — smoke driver run by CI; existing steps A-E and the permanent static-asset negative
- `tests/harness/stack.py`, `tests/harness/checks.py` — container start/stop, logs, health and login checks
- `.github/workflows/ci.yml` — `image-smoke` job and `CI ready` required set (do not change the required set, D-05)
- `tests/test_required_jobs_no_skip.py`, `tests/test_ci_gate.py` — existing guards that `CI ready` requires `image-smoke`
- `docs/ci-negative-demonstrations.md` — evidence kinds, ground rules (D-07, D-10), recipe format for new recipes (D-04)

### Review
- `docs/review-classification-policy.md` — `.github/**` and the required-check guard tests are sensitive; this phase is planned not to touch them

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `stack.start_triggarr`, `stack.exec_in`, `stack.container_logs`, `stack.stop_and_remove`, `stack.wait_for_http_health`, `stack.wait_for_docker_health`: start, inspect and tear down the image under test on a named volume.
- `checks.login`, `checks.check_dashboard`, `checks.check_setup_closed`, `checks.expect_failure`, `checks.SmokeCheckError`: health, login and named-failure plumbing.
- `_dump_logs` / `_step_e_log_hygiene` in `image_smoke.py`: log capture with secrets blanked; extend to the new containers.

### Established Patterns
- One `_step_*` function per check, run from `_run`, with loguru output only (CLAUDE.md).
- Container logs are collected before removal and secret values are scrubbed from failure dumps.
- The image is started through its real ENTRYPOINT with no source mounts.

### Integration Points
- `_run(image, expected_image_id_file)` in `tests/harness/image_smoke.py` is the single entry point CI invokes; new steps hook in there.
- The test that pins the wiring (D-08) can sit with the existing harness/CI structure tests.

</code_context>

<deferred>
## Deferred Ideas

- Draft-PR evidence that GitHub's gate rejects a pre-fix build: not required (D-01); only if proving the merge gate becomes an explicit requirement.
- Truncated-JSON state recovery on the built image (D-09): out of this check's scope.
- Successful re-upgrade after the blocker is removed (D-16): stays in existing tests.

</deferred>

---

*Phase: 92-built-image-recovery-demonstration*
*Context gathered: 2026-11-30*
