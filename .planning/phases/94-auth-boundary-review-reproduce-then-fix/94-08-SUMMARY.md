---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 08
subsystem: auth
tags: [csrf, sec-fetch-site, origin, tdd]

requires:
  - phase: 94-06
    provides: cross_site_warnings throttle
provides:
  - Sec-Fetch-Site cross-site rejection in OriginCheckMiddleware (all auth modes)
  - _same_origin helper comparing normalized host and port (scheme not compared, OD-1)
affects: [94-11, 94-12]

key-files:
  modified:
    - triggarr/web/middleware.py
    - tests/test_boundary_sec_fetch.py
    - tests/test_boundary_origin.py
    - tests/test_boundary_realserver.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md

key-decisions:
  - "Scheme is not compared (OD-1); it only selects the default port"
  - "Block warning carries only the rule token and peer address, throttled per address"

requirements-completed: []
completed: 2026-12-01
---

# Phase 94 Plan 08: Sec-Fetch-Site rejection and normalized Origin comparison Summary

**A state-changing request with `Sec-Fetch-Site: cross-site` is now a 403 in Forms, Basic, External and Disabled modes even with no Origin or Referer, and the Origin/Referer check compares lower-cased host and effective port, so default ports and mixed-case hosts no longer cause a false 403.**

## Commits

| Commit | Message |
| ------ | ------- |
| fe4af286 | test(94-08): Sec-Fetch-Site matrix and normalized Origin comparison (RED) |
| 5f517580 | feat(94-08): reject cross-site state changes by Sec-Fetch-Site and normalize the Origin comparison |

## RED then GREEN (observed)

RED (`pytest tests/test_boundary_sec_fetch.py tests/test_boundary_origin.py`): 54 failed, 79 passed, no collection error. With the real-server file, 58 failed in total (4 more: trusted-proxy cross-site, and the `Host: example.com:443` case, h11 and httptools). Representative messages:
- `test_post_fetch_site_matrix[cross-site-None-403-Forms]`: `AssertionError: assert 200 == 403`
- `test_origin_matrix_mutating_post[origin-https://example.com-example.com:443-200]`: `assert 403 == 200`
- `test_blocked_foreign_origin_logs_rule_origin`: `assert [] == ['cross_site_request_blocked rule=origin client_ip=203.0.113.6']`

GREEN: the two files plus tests/test_middleware.py 150 passed; `test_boundary_realserver.py -k "sec_fetch or forwarded_host or trusted"` 26 passed; task-end gate (auth_middleware, auth_integration, boundary_basic, basic_rate_limit, boundary_verdicts) 112 passed.

Plan-end: `uv run pytest tests/ -x -q` 4511 passed, 1 skipped, 26 xfailed (154 s); `uv run ruff check triggarr/ tests/` all checks passed.

The existing browser end-to-end suite and the three-engine run were not run locally: the browser end-to-end suite needs the image and runs in CI at the phase PR (pending CI check, not passed). The three-engine command was not run here.

## Verdict rows changed

- R1b: Resolution `pending` -> `fixed (plan 94-08)` (Verdict stays `reproduced`).
- R7: Resolution `pending` -> `fixed (plan 94-08)` (Verdict stays `reproduced`).

## Deviations from Plan

None - plan executed as written. One small hardening: the effective port uses `is None` rather than `or`, so an explicit port `0` is not treated as the default.

## Notes

- tests/test_middleware.py is untouched (OD-1 scheme-agnostic test stays). The OD-1 deviation text already exists in 94-VERDICTS.md; plan 94-12 documents it in SECURITY.md.
- BNDRY-02 and BNDRY-03 not marked complete: BNDRY-02's acceptance includes the browser end-to-end tests (pending CI) and the documentation owned by 94-12.
- Escalations for 94-11: none.

## Known Stubs

None.

## Threat Flags

None. The new warning is fixed text with a rule token and the peer address only.

## Self-Check: PASSED

Commits fe4af286 and 5f517580 exist; test(94-08) precedes feat(94-08); modified files present; full suite and lint green as above.
