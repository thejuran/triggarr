---
status: partial
phase: 92-built-image-recovery-demonstration
source: [92-VERIFICATION.md]
started: 2026-11-30T23:30:00Z
updated: 2026-11-30T23:30:00Z
---

## Current Test

[waiting for the phase branch to be pushed]

## Tests

### 1. First CI run of steps F and G on the pushed head
expected: The `image-smoke` job is green; its `Run shipped-image smoke test` step log shows `[smoke] step F: value list recovered`, `value number recovered`, `value null recovered`, six `[smoke] step G: attempt N exit 3 new backup ...` lines, then `SMOKE PASSED`, inside the 15-minute limit. Needed for SMOKE-01 and SMOKE-02, which are worded as what the check in CI demonstrates.
result: [pending]

### 2. Durable record of the post-fix repeat of Recipes 6 and 7
expected: 92-DEMONSTRATIONS.md gains a dated repeat section for the current check code, with logs, or the owner accepts the existing record.
result: pass — the repeat run during verification at `accdf887` (control passed; Phase 87 pre-fix failed `state-recovery-crash`; Phase 88 pre-fix failed `upgrade-backup-cap`) is recorded in 92-DEMONSTRATIONS.md "Repeat after review fix round 1" with `logs/postfix-*.log`, after the publication gate.

### 3. Recipe 1 repeat (broken entrypoint, draft pull request)
expected: Owner go-ahead to run it on a pushed draft PR, or an explicit owner decision not to repeat it for this phase.
result: [pending]

## Summary

total: 3
passed: 1
issues: 0
pending: 2
skipped: 0
blocked: 0

## Gaps
