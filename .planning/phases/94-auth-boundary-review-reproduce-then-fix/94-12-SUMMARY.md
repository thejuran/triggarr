---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 12
subsystem: docs
tags: [documentation, security, reverse-proxy, verdict-table]

requires:
  - phase: 94-11
    provides: D05_ESCALATIONS none (nothing sent to the owner)
provides:
  - README "Proxy in another Docker container" instructions and sub-path prefix note
  - SECURITY.md sign-in limits, username-timing statement, reset-confirm limit, limiter table, cross-site rule and its limitation
  - Final resolutions with fix commit hashes in 94-VERDICTS.md and a tightened consistency test
affects: [phase-94-review, phase-95]

key-files:
  modified:
    - README.md
    - SECURITY.md
    - tests/test_docs_accuracy.py
    - tests/test_boundary_verdicts.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md

key-decisions:
  - "Operator instructions (proxy trust, sub-path) in README; security properties and limits in SECURITY.md; the wildcard warning in both and in Deployment Recommendations"
  - "Every sentence that depends on an outcome (headers on every response, eviction, Basic disconnect) is tied by a test to the final verdict table"

requirements-completed: [BNDRY-04, BNDRY-05, RLIM-03]

duration: ~60min
completed: 2026-12-02
---

# Phase 94 Plan 12: Documentation and verdict resolutions Summary

**Operators can now read how to trust a proxy that runs in another Docker container, what the sign-in limits and the cross-site rule do, and what their stated limits are; every reproduced verdict row ends `fixed` with its commit hash, and a consistency test enforces the wording.**

## Commits

| Commit | Message |
| ------ | ------- |
| d746cd19 | docs(94-12): proxy trust, sign-in limits, cross-site rule and username-timing documentation |
| c2b8ceb1 | docs(94-12): keep the CSRF heading in SECURITY.md |
| cb52b373 | docs(94-12): record boundary review resolutions |

## What was written

- README "Reverse Proxy": new "Proxy in another Docker container" (find the proxy's address with `docker network inspect <network>`, trust that address or, if every container on the network is trusted, the subnet; not the gateway), the consequences of leaving the proxy untrusted (one shared sign-in limit, no HTTPS detection, the `untrusted_proxy_forwarded_headers` warning), the `*` warning with the evade-the-rate-limit consequence, a separate "Proxy on the Docker host" paragraph, and the sub-path note (the proxy forwards with the prefix removed). Compose comments no longer present a gateway as a proxy address. TOML blocks untouched.
- SECURITY.md: "Sign-in limits" (10 failed attempts per 5 minutes per address, login form and Basic counted separately, 401 vs 429 with `Retry-After`, no-credential and cookie or API-key requests not counted, in-flight attempts count, `basic_auth_locked_out`), wrong usernames counted, username timing (D-02, FUT-15, revisit if multi-user support is added), the separate reset-confirm limit (one request per 5 seconds per address), the limiter table (least-loaded eviction; the OD-5 residual and the traffic it takes), and the OD-4 Basic disconnect exception. "Cross-site rule": `Sec-Fetch-Site`, Origin/Referer host and port after normalization, scheme not compared (OD-1) with reason and what stays open, header-less requests as a known limitation and not proof of safety, browsers send the header only over https or on localhost, `X-Forwarded-Host` never trusted. Security headers are described as present on every response including redirects, 401, 403, 429 and the plain 500, because rows R6b and R6c ended `fixed`.
- 94-VERDICTS.md: every `reproduced` row has `fixed (<hash>, plan 94-NN)` (R4a: `fixed (3bcb057b, plan 94-10) and documented (plan 94-12)`; R4c keeps `fixed (mitigated; residual owner-accepted per OD-5) (c0ae769c, plan 94-06)`; R8 keeps its OD-4 clause). No Verdict cell changed. Added "Fixed in this phase (D-05)", "Sent to the owner (D-05)" (none), "Documented only", notes (f) to (i) for the owner, and "State at phase end" naming each not-yet-observed CI or Phase 95 check.

## Verification (observed)

- RED: 12 of the 20 tests in tests/test_docs_accuracy.py failed before any documentation was written (the other 8 were the pre-existing tests plus a vacuous pin).
- Final: `uv run pytest tests/test_boundary_verdicts.py tests/test_docs_accuracy.py -q`: 41 passed.
- Full suite `uv run pytest tests/ -x -q`: 4625 passed, 1 skipped, 43 warnings in 177.25s. `uv run ruff check triggarr/ tests/`: All checks passed!
- `grep -c "| pending |"` on 94-VERDICTS.md: 0. No `xfail` marker remains in tests/test_boundary_*.py or tests/test_basic_rate_limit.py (the only match is a docstring).
- Negative controls (not committed, restored): (1) a strict-xfail marker naming R6c added to tests/test_boundary_basic.py made `test_open_markers_need_an_owner_decision` fail; (2) R6c's resolution temporarily set to `sent to owner: control` made `test_owner_escalation_record_is_closed_and_matches_the_table`, `test_header_claim_is_derived_from_the_outcome` and `test_security_header_claim_follows_the_verdict_table` fail.
- Not run in this plan: the three-engine browser run (no code under `triggarr/` changed; last run in plan 94-10: 21 passed), the `browser-e2e` and `browser-boundary` CI jobs (not yet on GitHub), and any Phase 95 COMPAT check. These are named as not yet observed in the verdict file.

## Deviations from Plan

**1. [Rule 1 - Bug] CSRF heading removed from SECURITY.md**
- **Found during:** Task 2 full-suite run (`tests/test_community_health.py::TestSecurity::test_csrf_documented` failed).
- **Issue:** My rewrite of the Web Security bullet dropped the word "CSRF" that an existing test requires.
- **Fix:** bullet renamed "CSRF protection (cross-site request rule)". Separate commit c2b8ceb1.
- **Cost if wrong:** none; the test and wording are both in place.

**2. [Orchestrator instruction vs plan] STATE.md, ROADMAP.md and REQUIREMENTS.md edited**
- The plan says not to edit them in the tasks; the sequential-execution instructions for this run require updating them by hand after the SUMMARY. Done after the task commits, in the final docs commit.
- **Cost if wrong:** none; the edits are in their own commit.

**3. [Plan wording] The "D05_ESCALATIONS" check and the header test were also pinned in tests/test_docs_accuracy.py**
- The plan placed the outcome-derived header test in the verdict test; it is in both files (the docs test reads the verdict table through `_rows`). Cost if wrong: duplication only.

## Assumption Drift (advisory)

- Found during: Task 2. Planned: `git diff` of 94-VERDICTS.md against plan 94-05's commit would be the only check on Verdict cells. Actual: verified by editing only the Resolution column and the sections below the table; no Verdict cell was touched. Cost if wrong: none.

## Known Stubs

None.

## Threat Flags

None. No code changed; documentation uses placeholders and documentation-only addresses (the existing compose example address is unchanged).

## Self-Check: PASSED

Files exist: README.md, SECURITY.md, tests/test_docs_accuracy.py, tests/test_boundary_verdicts.py, 94-VERDICTS.md. Commits d746cd19, c2b8ceb1 and cb52b373 are on `phase-94-auth-boundary-review`.
