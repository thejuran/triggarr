# Phase 92: Built-Image Recovery Demonstration - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in 92-CONTEXT.md.

**Date:** 2026-11-30
**Phase:** 92-built-image-recovery-demonstration
**Areas discussed:** Proving "fails without fix", Where the checks run, How hard to test, Faking a failed upgrade

## Proving "fails without fix"

| Question | Options presented | Owner's answer |
|---|---|---|
| Evidence kind | Local + draft PR (recommended); local throwaway image only; draft PR only | Local throwaway image only. SMOKE-03 requires proof the check detects the missing fix, not broken PRs. Keep per fix: fixed image passes; pre-fix image fails for the expected defect, not a build/setup error; revisions, exact revert/patch, image IDs, commands, logs. Separately verify CI runs the same checks and propagates failures to CI ready. |
| Permanent or one-time | One-time recorded (recommended); permanent in every CI run | One-time, recorded, with reproducible commands, exact revisions/patches, expected vs observed failures; repeat when checks or CI wiring materially change. Positive checks run every CI run. |
| Evidence location | docs/ci-negative-demonstrations.md (recommended); phase folder only | ci-negative-demonstrations, linking durable logs in the Phase 92 folder (Phase 82 format); record fixed-image pass and pre-fix failure with revisions, commands, exit codes. |

## Where the checks run

| Question | Options presented | Owner's answer |
|---|---|---|
| CI home | Inside image-smoke (recommended); new separate required job | Inside image-smoke; distinct step names, useful failure logs, non-zero job result, isolated state. |
| Isolation | Own fresh containers (recommended); reuse smoke volume | Own fresh containers and clean volume per check; reuse that volume within the check; capture logs before cleanup; clean up on failure. |
| Wiring proof | Automated + one-time (recommended); one-time record only | Automated + one-time: permanent test that the entry point runs both checks and either failure gives a non-zero exit, plus a recorded local demonstration; describe as verified CI wiring and local failure propagation, not an observed GitHub rejection. |

## How hard to test

| Question | Options presented | Owner's answer |
|---|---|---|
| Bad state values | All three [], 42, null (recommended); one representative; three + truncated JSON | All three, each in an isolated run; assert recovery to valid object state and successful startup; truncated JSON out of scope. |
| State proof (multi-select) | Health + login; set-aside copy; warning in log; recovers on next restart | All four for each input; also recovered state.json parses as an object; set-aside copy has the exact injected bytes; second restart has no new recovery warning; match warning by meaning; reject recovery-related tracebacks. |
| Attempts | 6 (recommended); 5; 10 | Six; exactly four backups remain (original byte-intact plus three most recent); verify each attempt reached the intended upgrade failure. |
| Original intact | Same bytes (recommended); file exists | Same bytes: record path and checksum after attempt 1, verify after attempt 6; also confirm the first backup matches the pre-upgrade source. |

## Faking a failed upgrade

| Question | Options presented | Owner's answer |
|---|---|---|
| Fault | Real old DB + real blocker (recommended); test-only failure switch | Real old DB + real blocker; no product switch; blocker fails after backup creation, deterministic across six attempts, leaves the source at the old schema; verify the expected migration error each time. |
| Right failure | Exit + log meaning (recommended); exit code only | Exit + log meaning: non-zero exit, migration error identifying the blocker, evidence of a new backup by comparing file names before/after (not counts); on attempt 1 verify the original backup is created. |
| After the loop | Stop at backups (recommended); finish the upgrade | Stop at backups; successful re-upgrade stays in existing tests. |

## Claude's Discretion

- Concrete migration blocker and how the older-schema database is produced.
- Step names, helper structure, log-meaning matchers.
- How the pre-fix throwaway image is built, within the reproducibility record.

## Deferred Ideas

- Draft-PR gate evidence (only if gate proof becomes a requirement).
- Truncated-JSON state recovery on the built image.
- Successful re-upgrade after removing the blocker.
