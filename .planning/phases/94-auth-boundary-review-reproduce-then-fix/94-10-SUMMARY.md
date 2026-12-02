---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 10
subsystem: auth
tags: [security-headers, middleware, error-handling, proxy, tdd]

requires:
  - phase: 94-09
    provides: exact exempt-path matching and sub-path redirects (kept intact)
provides:
  - install_security_middleware(app): single definition of the middleware order
  - apply_security_headers() and a 500 handler with the headers and a generic body
  - Detection-only untrusted-proxy warning (OD-2)
affects: [94-11, 94-12]

key-files:
  modified:
    - triggarr/web/middleware.py
    - triggarr/__main__.py
    - tests/realserver.py
    - tests/test_auth_hashing_async.py
    - tests/test_boundary_headers.py
    - .planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md
  created:
    - tests/test_boundary_proxy.py

key-decisions:
  - "Headers layer added last (outermost) so sign-in redirects, 401, 403, Basic challenge and 429 carry the headers"
  - "500 handled by one registered Exception handler; no change to error logging, so R6c did not need escalation"
  - "Warning gate open (R4a reproduced): one X-Forwarded-For membership comparison, detection only (OD-2)"

requirements-completed: []
completed: 2026-12-02
---

# Phase 94 Plan 10: Security headers on every response; untrusted-proxy warning Summary

**Every response, including sign-in redirects, 401, 403, the Basic challenge, Basic 429 and 500, now carries the four security headers through one shared middleware installer, and a peer that sends forwarded headers without being trusted triggers one throttled warning (detection only).** No escalations for 94-11.

## Scope decided from the gates

- R6b `reproduced`: fixed. R6c `reproduced`: fixed with only the handler and its registration, so the escalation rule did not trigger.
- R4a `reproduced`: warning built (OD-2, detection only).

## Commits

| Commit | Message |
| ------ | ------- |
| be066eda | test(94-10): security headers on generated and error responses; untrusted-proxy warning (RED) |
| 5e8a4e22 | feat(94-10): security headers on every response through a single middleware installer |
| 3bcb057b | feat(94-10): warn once when forwarded headers arrive from an untrusted peer |

## RED then GREEN (observed)

RED: `pytest tests/test_boundary_headers.py tests/test_boundary_proxy.py` gave 13 failed, 22 passed, no collection error. Representative failures: the five R6b/R6c header tests (headers missing on 302/401/403/Basic 401/500), `test_headers_on_basic_429`, `ImportError` for `install_security_middleware`, and the warning tests (no warning logged; `_warn_untrusted_forwarder` missing).
GREEN after Task 2: header, middleware and startup tests 65 passed; task-end gate (sec_fetch, paths, realserver, basic_rate_limit, root_path, auth_hashing_async, verdicts) 391 passed. GREEN after Task 3: realserver + headers 101 passed. Plan-end: `uv run pytest tests/ -x -q` 4605 passed, 1 skipped; `uv run ruff check triggarr/ tests/` all checks passed.

Three-engine suite (`uv run python -m tests.browser_boundary.run_engines --junitxml <scratch>/engines.xml`, 21 passed): chromium 7 passed, firefox 7 passed, webkit 7 passed. The CSP text is unchanged: the six policy lines and the comment were moved verbatim into `apply_security_headers` (the diff shows each removed and re-added with identical text).

## Verdict rows changed

- R6b: Resolution `pending` -> `fixed (plan 94-10)`.
- R6c: Resolution `pending` -> `fixed (plan 94-10)`.
- R4a: stays `pending` (plan 94-12 writes its remedy: documentation).

## Deviations from Plan

**1. [Rule 1 - Test bug] The nonce-regression test used `/login`, which renders no script nonce.** Found before the RED commit, so no RED test was edited afterwards; the test uses `/settings` with the API key instead.
- **Cost if wrong:** none for the product; the test would otherwise have failed for a reason unrelated to the fix.

**2. [Rule 3] The warning function's docstring first named the other two forwarded headers, tripping the source pin.** Docstring reworded to "No other forwarded header is read." (in the GREEN commit; the test was not edited).
- **Cost if wrong:** none.

## Notes

- The warning function swallows any unexpected exception (debug log only) so detection can never affect a request.
- One run of `test_hostile_header_does_not_change_response[h11]` failed once while the working tree was being edited and passed on six reruns and in the full suite; not reproduced, treat as a transient.
- BNDRY-01 and BNDRY-05 are not marked complete: their acceptance includes documentation owned by 94-12.

## Known Stubs

None.

## Threat Flags

None. The `X-Forwarded-For` read is the owner-approved one (OD-2); its value is never logged, stored or used for any decision.

## Self-Check: PASSED

Commits be066eda, 5e8a4e22 and 3bcb057b exist; `test(94-10)` precedes both `feat(94-10)` commits; full suite, lint and three-engine suite green as above.
