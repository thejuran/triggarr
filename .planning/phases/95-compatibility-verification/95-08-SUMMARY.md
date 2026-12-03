---
phase: 95-compatibility-verification
plan: 08
subsystem: planning
tags: [compat, verdicts, owner-decisions]
requires: [95-02, 95-03, 95-04, 95-05, 95-06]
provides:
  - "95-MATRIX-VERDICTS.md: outcome, evidence and class for 10 matrix rows, 4 client checks and M20"
  - "95-OWNER-DECISIONS.md: HOST_REWRITE_DEFAULT and M_ESCALATIONS lines"
requirements-completed: []
completed: 2026-12-02
---

# Phase 95 Plan 08: Matrix verdicts and owner decisions Summary

Every matrix row and client check now has an evidenced outcome; the one reproduced item (M20) is classed a documented setting under D-03, so nothing went to the owner.

## Commits

- c4148a70 `docs(95-08)` record matrix outcomes and pending owner questions
- a following `docs(95-08)` commit records the "no owner decision" result and this SUMMARY

## Result

- Baseline check passed: no file under `triggarr/` changed in this phase. No urgent record exists.
- Three-way agreement (SUMMARYs, markers, table): one reproduced item, M20.
- `HOST_REWRITE_DEFAULT: document-setting`; `M_ESCALATIONS: none`.
- Task 2 (owner checkpoint) was not required: no item is of class `owner`. No pause happened.
- Every `tests/...::test_name` in the verdicts file was checked to exist (script run, no misses).

## Deviations from Plan

**1. [Rule 1 - Plan wording] HOST_REWRITE_DEFAULT value**
- 95-05 recorded `fails-unreachable-form-action`, not `confirmed-403`. The plan's rule is about outcome (default refuses browser sign-in, documented Host line tested working, and `test_nginx_trusted_browser_login_save_logout` passes unmarked), which holds, so `document-setting` was recorded with the real observation stated.
- **Cost if wrong:** one line in the decisions file and the docs wording change.

**2. [Judgement] M20 classed `documented-setting`, not `fix-here` or `owner`**
- Not exploitable; not a sign-in block in a supported setup (every shipped example and the README tell the operator to list the proxy; the trusted rows pass); the default is not unsafe. D-03 therefore applies.
- **Cost if wrong:** if the owner wants a product change anyway (for example a form that does not depend on the detected scheme), M20 becomes a fix item and plan 95-09 must route it.

## Open follow-ups (not done here; this plan changes no code or tests)

1. The three strict expected-failure markers for M20 are still in the tests (`test_nginx_untrusted_browser_login_still_works`, and `test_untrusted_browser_login_still_works` for Traefik and Caddy). They report as skipped, so the `compat-matrix` gate (skipped must be 0) stays red until they are replaced by passing tests that pin the current behavior (as was done for the Host-rewrite default). No later plan currently owns this; plans 95-11 and 95-12 expect markers only for owner-backlogged items.
2. The README says an unlisted proxy loses the Secure flag and shares the limiter, but not that a browser cannot sign in. Plan 95-10 should add that.

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

Both planning files exist and are committed; no file other than this plan's owned paths was staged.
