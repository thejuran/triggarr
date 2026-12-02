---
status: partial
phase: 94-auth-boundary-review-reproduce-then-fix
source: [94-VERIFICATION.md]
started: 2026-12-02T04:41:18Z
updated: 2026-12-02T04:41:18Z
---

## Current Test

[awaiting the phase PR's CI runs]

## Tests

### 1. First `browser-boundary` CI run on the phase PR
expected: The job passes with Chromium, Firefox and WebKit all contributing evidence. If an engine cannot run in CI, it is recorded in `ENGINES_WITHOUT_CI_EVIDENCE` and verdict rows R1, R5 and R6a change to `needs deployment evidence` naming the Phase 95 check (D-06, OD-3).
result: [pending]

### 2. `browser-e2e` CI run on the phase PR
expected: The existing browser end-to-end tests pass unchanged against the built image (BNDRY-02).
result: [pending]

### 3. Non-ASCII `X-Api-Key` header returns 500 (found during verification)
expected: Owner decision recorded.
result: decided 2026-12-01 — backlog (owner); recorded in .planning/backlog/MAINTENANCE.md.

### 4. Optional: re-run fail-before evidence on the unfixed tree (`2e70ea54`)
expected: The nine boundary test files with `--runxfail` give `45 failed, 154 passed`, as recorded in 94-VERDICTS.md.
result: [pending — optional]

## Summary

total: 4
passed: 0
issues: 0
pending: 3
skipped: 0
blocked: 0
decided: 1

## Gaps
