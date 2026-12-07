---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 05
subsystem: testing
tags: [verdicts, auth, boundary-review, owner-decisions]

requires:
  - phase: 94-01
    provides: real-server evidence
  - phase: 94-02
    provides: path, origin and header evidence
  - phase: 94-03
    provides: cookie, login, Basic and cross-site evidence
  - phase: 94-04
    provides: three-engine browser evidence
provides:
  - "94-VERDICTS.md: 17-row verdict table with fail-before evidence"
  - "94-OWNER-DECISIONS.md: OD-1 to OD-5 as quoted, machine-readable lines"
  - "tests/test_boundary_verdicts.py: 14 consistency tests"
affects: [94-06, 94-07, 94-08, 94-09, 94-10, 94-11, 94-12]

key-files:
  created:
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-OWNER-DECISIONS.md
    - tests/test_boundary_verdicts.py

key-decisions:
  - "Verdicts derived from the strict-xfail markers and the three-engine run, not from the research preview"

requirements-completed: []

duration: ~25min
completed: 2026-12-01
---

# Phase 94 Plan 05: Verdict table and honesty test Summary

**Verdict table for all 17 review items, committed with no change under `triggarr/`: 10 reproduced, 6 ruled out, 1 needs deployment evidence; backed by a 14-test consistency check.**

## Verdicts

| Row | Verdict | Settled by |
|-----|---------|------------|
| R1 no Origin/Referer | ruled out (all three browsers send Origin) | - |
| R1b cross-site, no Origin/Referer | reproduced | 94-08 |
| R2a exempt-path bypass | ruled out | - |
| R2b exempt-prefix over-matching | reproduced | 94-09 |
| R3 sub-path deployment | reproduced | 94-09 (+ COMPAT-03 sub-path) |
| R4a untrusted proxy shared limit | reproduced (by configuration; no failing test, per plan rule) | 94-10, 94-12 |
| R4b trusted proxy and `*` trust | ruled out | - |
| R4c limiter eviction | reproduced (F3: used-up address regains allowance after 4 other real addresses at test size, 10,000 in production; F1/F2 pass, no one-address bypass) | 94-06 |
| R5 cookie flags | ruled out (three engines) | - |
| R6a headers/CSP on normal responses | ruled out (three engines) | - |
| R6b headers on middleware responses | reproduced | 94-10 |
| R6c headers on 500 | reproduced | 94-10 |
| R7 Origin versus Host false 403 | reproduced | 94-08 (+ COMPAT-03 nginx) |
| R8 Basic unthrottled | reproduced | 94-06 |
| R9 non-ASCII username 500 | reproduced | 94-06, 94-07 |
| R10 reset-confirm limiter | ruled out (documented) | - |
| R11 `/login/` absolute Location | needs deployment evidence | COMPAT-03 (nginx with Host rewriting) |

## Verification (observed)

- Fail-before run on `2e70ea542cbd16e93024beab999342fd9f28d419`, boundary files with `--runxfail`: `45 failed, 154 passed`. Same files normally: `154 passed, 45 xfailed`. The 45 failures are exactly the strict-xfail tests.
- `uv run pytest tests/test_boundary_verdicts.py -q`: 14 passed.
- Negative controls (restored, `git diff --stat` empty afterwards): verdict cell `maybe` failed `test_every_verdict_is_an_allowed_value`; a nonexistent evidence test name failed `test_every_row_has_evidence_that_resolves_to_a_real_test`; adding webkit to `ENGINES_WITHOUT_CI_EVIDENCE` while R1 said `ruled out` failed `test_engine_fallback_record_agrees_with_the_table`.
- Full suite `uv run pytest tests/ -x -q`: 4352 passed, 1 skipped, 45 xfailed.
- `uv run ruff check triggarr/ tests/`: all checks passed.
- `git diff 51c951d5 --stat -- triggarr/`: empty.
- Not verified: the `browser-boundary` CI job has not run on GitHub; R1, R5 and R6a rest on the local three-engine run and change together with the engine record if CI cannot run an engine.

## Task Commits

1. Owner decisions and verdict table: `729a5c68`
2. Consistency test: `3c62d6ee`

## Deviations from Plan

None. Note: R4a is `reproduced` by the plan's explicit rule even though its test passes unmarked (the shared limit is the observed behavior); this is stated in the verdict file.

## Escalations for plan 94-11

None. No owner decision outside OD-1 to OD-5 was needed. Two points the owner may want to look at: R4a has no fail-before test by nature, and R2b's real exposure (whether any registered route is reachable via a look-alike path) was not shown, so the triage treats it as potentially exploitable.

## Known Stubs

None.

## Self-Check: PASSED

Files 94-VERDICTS.md, 94-OWNER-DECISIONS.md and tests/test_boundary_verdicts.py exist; commits 729a5c68 and 3c62d6ee exist.
