M20 fixed in plans 95-15 to 95-18 (fix commit b8319293a1981f5395c2947465f8b5937e4c67af, plan 95-18); no id was sent to the backlog by the owner.

FIX_GATE: passed (1 fixed)

---
phase: 95-compatibility-verification
plan: 09
subsystem: testing
tags: [compat, fix-routing, gate]
requires: [95-08, 95-15, 95-16, 95-17, 95-18]
provides:
  - "tests/harness/fix_routing.py: the routing-record check (check_routing, routed_ids, pending_reclassifications, main)"
  - "95-FIX-ROUTING.md: FIX_GATE: passed (1 fixed)"
  - "95-MATRIX-VERDICTS.md: Fixed in this phase (D-02) completed for M20"
requirements-completed: [COMPAT-01, COMPAT-02, COMPAT-03]
completed: 2026-12-06
---

# Phase 95 Plan 09: Fix-routing gate Summary

The gate passes: the one routed item, M20 (browser sign-in behind an HTTPS proxy not listed in TRUSTED_PROXY_IPS), is fixed with regression tests that failed first, and a new record checker holds the end-state rule.

## Path taken

- Task 0: no reclassification pending, so no pause and no owner question.
- Task 1: no open item (M20's Resolution already read `fixed (b8319293..., plan 95-18)`), so nothing new was routed.
- Task 2: wrote the checker test-first, then ran the gate checks below.

## Commits

- 3b389ca0 `test(95-09)` a routed item ends fixed or sent to the backlog by the owner (27 cases, failing: the module did not exist)
- a1d82898 `test(95-09)` routing-record check (27 passed)
- 4316e2ea `docs(95-09)` record the fix gate result (FIX_GATE line, "Fixed in this phase (D-02)", product files changed since the baseline)

## Observed results

- `uv run python tests/harness/fix_routing.py --phase-dir .planning/phases/95-compatibility-verification`: `fix routing: 1 routed item(s), every one has an accepted end state`, exit 0.
- Per-id checks for M20: the fix commit exists on this branch; `test_m20_*` regression tests exist in tests/test_compat_regressions.py with no expected-failure marker and each `test(95-NN)` commit precedes its `feat(95-NN)` commit; no `REPRODUCED M20` marker and no `xfail(` remain under tests/compat, the two e2e modules or tests/test_compat_regressions.py; `git grep -n -i x-forwarded-host -- triggarr/` prints nothing (exit 1). The item is size `large`, so the 3-file limit does not apply.
- Image rebuilt (`docker build -t triggarr:local .`, id sha256:4764e48bcbcc...).
- `uv run pytest tests/ -x -q -p no:cacheprovider`: 5008 passed, 1 skipped.
- `tests/compat` (whole package, rebuilt image, chromium): 81 passed, 0 failed, 0 errors.
- `tests/e2e -m credential_pages`: 11 passed, 1 deselected.
- `uv run python -m tests.browser_boundary.run_engines` (three-engine boundary suite): exit 0; chromium, firefox and webkit each 7 passed; 21 passed overall.
- `uv run ruff check triggarr/ tests/`: all checks passed.
- `HOST_REWRITE_DEFAULT` is `document-setting`; no `pending-fix` line exists.
- Product files changed since the baseline: 19 files under `triggarr/` (listed in 95-MATRIX-VERDICTS.md), all by plans 95-15 to 95-18.

## Deviations from Plan

None in substance. One small addition: `check_routing` also examines an id that has `RECLASSIFY:` lines but no `FIX_PLAN_NEEDED:` entry, so a backlog end state with its routing history removed is reported as a problem (a behavior case the plan lists). Cost if wrong: a stricter check than the plan's wording, which only shows up on a malformed record.

## Docs to update

Collected from the SUMMARYs of plans 95-15 to 95-18 (repeated from 95-18); plan 95-10 makes the edits.

- From 95-15: none. From 95-17: none.
- From 95-16 (R11): README.md, SECURITY.md and docs/reverse-proxy have no sentence about where `/login/` leads; the header of `docs/reverse-proxy/nginx-host-rewrite.conf` was already updated. Plan 95-10: R11's facts changed (`R11_HOST_REWRITE: correct` since plan 95-16). Plan 95-12: row R11 in 94-VERDICTS.md still has old finding text that says the Location is absolute from Host.
- README.md, section "Proxy in another Docker container", paragraph beginning "If the proxy is not trusted": it lists only the degraded behaviours, so a reader can conclude an unlisted proxy breaks sign-in. Proposed addition after the first sentence: "Browser sign-in, saving settings and signing out still work in that setup, because every address Triggarr writes into a page or a redirect is a path on the page's own origin. What stays degraded:" followed by the existing two consequences (one shared sign-in limit; HTTPS not detected, so the session cookie is not marked Secure).
- README.md, row `ROOT_PATH` of the environment variable table: optionally add "Links, forms and redirects are paths under this prefix." (no change required).
- SECURITY.md, "Session cookies" bullet: accurate as written; optionally add "An unlisted proxy still gets a working sign-in, but its cookie is not marked Secure."
- No other sentence in README.md, SECURITY.md, docs or CHANGELOG.md mentions the unlisted-proxy sign-in failure.

## Known Stubs

None.

## Threat Flags

None. This plan changed no product code; the checker is standard library only (T-95-73: backlog end state needs the whole-line owner decision, kept history and a STOPPED summary, each covered by a named test).

## Self-Check: PASSED

Files found: tests/harness/fix_routing.py, tests/test_fix_routing.py, 95-FIX-ROUTING.md, 95-MATRIX-VERDICTS.md. Commits found: 3b389ca0, a1d82898, 4316e2ea.
