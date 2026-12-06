skipped by the verdict gate: no owner-backlog item; required jobs keep requiring zero skipped tests

# Phase 95 Plan 11: Owner-backlog expected-failure gate Summary

This plan is conditional on the owner sending a reproduced item to the backlog. None was sent, so it changed no CI file and no test.

## Verdict gate evidence (observed 2026-12-06)

- `95-FIX-ROUTING.md` contains `FIX_GATE: passed (1 fixed)`, so the precondition holds.
- `95-OWNER-DECISIONS.md` has `M_ESCALATIONS: none` and no `M_DECISION: <id> backlog` line (count of `^M_DECISION:` lines: 0). The backlog list is empty.
- `grep -rn "pytest.mark.xfail(" tests/compat tests/e2e/test_legacy_hash.py tests/e2e/test_password_change_reset.py tests/test_compat_regressions.py` printed nothing (exit 1).
- None of `tests/harness/junit_gate.py`, `tests/test_junit_gate.py` or `tests/expected-failures.json` exists, and `.github/workflows/ci.yml` has 0 references to `junit_gate.py`.

## Tasks

- Task 1 (exact expected-failure gate): not run, skipped branch.
- Task 2 (use the gate in affected jobs): not run, skipped branch.

## Deviations from Plan

None. The plan was executed as written, on its no-backlog branch.

## Verification

No test suite was run, because nothing changed. The skipped-branch `<automated>` check was run as separate greps and file checks (above). Its final own-commit check is satisfied because this plan's only commit contains this SUMMARY.

## Tracking files

No bm-sdk STATE or ROADMAP writers were run. STATE.md, ROADMAP.md and REQUIREMENTS.md were not edited.
