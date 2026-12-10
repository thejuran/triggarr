PRE-MERGE BOUNDARY REACHED: plans 95-01 to 95-12 and fix plans 95-15, 95-16, 95-17, 95-18 complete; plans 95-13 and 95-14 wait for the owner's merge

---
phase: 95-compatibility-verification
plan: 12
subsystem: testing
tags: [compat, verdicts, consistency-test, pre-merge-boundary]
requires: [95-10, 95-11, 95-16, 95-18]
provides:
  - "tests/test_boundary_verdicts.py::_settlement_problem (resolution-aware settlement of reproduced rows)"
  - "tests/test_compat_verdicts.py (matrix record, decisions, fix routing, markers and CI gates agree)"
  - "95-MATRIX-VERDICTS.md: State at phase end, Pre-merge boundary"
key-files:
  created: [tests/test_compat_verdicts.py]
  modified: [tests/test_boundary_verdicts.py, .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md, .planning/phases/95-compatibility-verification/95-MATRIX-VERDICTS.md]
requirements-completed: []
completed: 2026-12-06
---

# Phase 95 Plan 12: Settle the Phase 94 rows, lock the records, mark the boundary

Phase 94 rows R3, R7 and R11 are settled with real-proxy evidence, a consistency test keeps the matrix record, owner decisions, fix routing, markers and CI gates in agreement, and the pre-merge boundary is marked. COMPAT-04 and the phase stay open.

## Commits

- `396e699c` test(95-12): Phase 94 rows must carry Phase 95 evidence (RED: 4 failing tests; the settlement helper tests passed because the helper was written with them)
- `31a8f912` docs(95-12): settle R3, R7 and R11 with Phase 95 evidence
- `a4357c4b` test(95-12): the matrix record, decisions, markers and CI gates must agree (RED: 3 failing)
- `97a4bc0c` docs(95-12): final matrix record and the pre-merge boundary (boundary commit)

## What changed in the 94 records

94-VERDICTS.md (only rows R3, R7, R11, notes (d) and (e), and the last two "State at phase end" bullets):
- R3: Evidence gains the three sub-path matrix tests; Settled by now ends `confirmed behind real prefix-stripping proxies in Phase 95 (COMPAT-03, plan 95-06)`.
- R7: Evidence gains the nginx trusted browser flow and the forged-forwarded-host test; Settled by ends `confirmed behind real nginx with and without Host rewriting in Phase 95 (COMPAT-03, plan 95-05)`.
- R11: verdict `reproduced` (was `needs deployment evidence`); Settled by `95-16; COMPAT-03 (nginx with Host rewriting), observed in plan 95-05`; Resolution `fixed (d37bae43, plan 95-16)` (the `feat(95-16)` commit); Evidence adds `test_m20_slash_redirect_stays_on_the_page_origin`, three real-proxy slash-redirect tests and the sub-path one; Item sentence rewritten to the before/after facts.
- Note (d) states R11's outcome; note (e) states what the sub-path matrix saw for an unstripped prefix (401).
- State bullets: COMPAT-03 observed; browser-engine fallback (D-06) recorded as not needed (`ENGINES_WITHOUT_CI_EVIDENCE` empty, all three engines ran in CI).
94-OWNER-DECISIONS.md: unchanged, because R11 was fixed and not sent to the backlog (`D05_ESCALATIONS: none` stays).

## Tests added

- `_settlement_problem` in tests/test_boundary_verdicts.py: `FIX_PLAN_RE` now also accepts 95-15 and up; fixed and owner-backlog branches; 20 tests with `settlement` in the name, all passing. Plus R3/R7/R11 evidence rules, the R11 and 95-16 agreement rule, no `not yet observed`, and escalation-none vs decision-line exclusivity.
- tests/test_compat_verdicts.py: 22 tests (matrix rows, allowed values, evidence resolution, baseline, reproduced end states, owner decisions, `check_routing` on the real records with 5 routing negative controls, marker and CI agreement through the syntax tree, boundary line scope with negative controls, record does not claim completion, standing review kept).

## Observed results (2026-12-06)

- Fresh `docker build -t triggarr:local .` (id sha256:2bbd19b7...): `tests/compat` 81 passed; `tests/e2e -m credential_pages` 11 passed, 1 deselected; three-engine boundary suite exit 0 (chromium 7, firefox 7, webkit 7).
- Final default suite on the boundary commit `97a4bc0c`: 5063 passed, 1 skipped. `uv run ruff check triggarr/ tests/`: all checks passed.
- Plan `<automated>` pieces run: 231 passed (boundary and compat verdict tests, workflow guards, required-jobs test); boundary-line grep passed; own-commit check passed (no STATE, ROADMAP, REQUIREMENTS, `triggarr/`, `docs/` or `.github/` change in this plan's commits).
- Not run: CI itself (first `compat-matrix` run is on the phase PR).

## Deviations from Plan

**1. [Rule 3 - Blocking] First compat and e2e runs errored for missing env**
- **Found during:** final local runs
- **Issue:** the suites need `TRIGGARR_E2E_IMAGE` and `EXPECTED_IMAGE_ID`; the first attempt had none (81 and 10 errors, nothing run).
- **Fix:** reran with `TRIGGARR_E2E_IMAGE=triggarr:local` and the image id; the passing numbers above come from that rerun.
- **Cost if wrong:** none; results are from the rerun.

**2. State-at-phase-end default-suite figure.** The record shows the 5060 passed, 3 failed figure from the run taken before the sections existed (the three failures were the record tests this commit satisfies); the final 5063 passed, 1 skipped run is recorded here, not in the record, to avoid a commit chasing its own number. **Cost if wrong:** a stale count in a record; the SUMMARY has the final one.

**3. Test count.** The plan asked for at least 13 settlement tests and 4 routing tests; 20 and 5 exist.

## Assumption Drift (advisory)

None material.

## Known Stubs

None.

## PRE-MERGE BOUNDARY

PRE_MERGE_BOUNDARY: plans 95-01 to 95-12 and fix plans 95-15, 95-16, 95-17, 95-18

- Execution stops here. Plans 95-13 and 95-14 are post-merge plans and were not started; no `95-13-SUMMARY.md` or `95-LIVE-WALKTHROUGH.md` exists. Nothing was pushed.
- Next is the orchestrator's and owner's pre-merge checkpoint review of everything changed before this boundary (plans 95-01 to 95-12 and fix plans 95-15 to 95-18) on one exact commit: BM code review, the paired read-only Codex pass on that commit, the vibe-check if risk is assessed high (this phase changes CI gating and sign-in boundary tests), PR classification, checkpoint record, `/deep-review` offer, one push and one ready-for-review PR, required checks including the first `compat-matrix` run, and the owner's acceptance of that exact head.
- `PHASE_EXECUTION_REVIEW: after plan 95-14`: the standing phase-execution review is still due once, after plans 95-13 and 95-14, with its Codex pass then.
- Merging is the owner's instruction, in the order PR #72, PR #75, the Phase 95 PR. Plans 95-13 and 95-14 start only after all three are merged. Phase 95 and COMPAT-04 stay open (`COMPAT-04: open`) until the walkthrough is recorded.

## Tracking files

No bm-sdk STATE or ROADMAP writers were run. STATE.md, ROADMAP.md and REQUIREMENTS.md were not edited; the orchestrator updates tracking.

## Self-Check: PASSED

Files exist (tests/test_compat_verdicts.py, this SUMMARY, the three records); commits 396e699c, 31a8f912, a4357c4b, 97a4bc0c exist on the branch.
