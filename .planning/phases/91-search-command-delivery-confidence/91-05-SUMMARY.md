---
phase: 91-search-command-delivery-confidence
plan: 05
subsystem: arr-clients
tags: [httpx, retry, delivery, tdd]
requires: [91-04]
provides:
  - "_NEVER_SENT, _UNCONFIRMED_STATUSES and _classify_command_error in triggarr/clients/base.py"
  - "ArrClient.post(): delivery-aware search-command path (two explicit attempts, raises CommandDeliveryUnconfirmed)"
affects: [91-06, 91-07]
tech-stack:
  added: []
  patterns: ["classify from the original exception object, never from sanitized text", "raise ... from None to drop the httpx cause chain"]
key-files:
  created: []
  modified:
    - triggarr/clients/base.py
    - tests/test_clients.py
key-decisions:
  - "Never-sent allowlist is the fixed four-member rule from 91-RESEARCH.md Open Question 2 (RESOLVED), unchanged: ConnectError, ConnectTimeout, PoolTimeout, UnsupportedProtocol; everything else is treated as may-have-reached"
  - "GET path (_request_with_retry, get) left byte-for-byte unchanged"
requirements-completed: [DELIV-01, DELIV-02]  # backfilled 2026-11-30 from the plan's requirements; each SATISFIED in 91-VERIFICATION.md Requirements Coverage
duration: ~30min
completed: 2026-11-29
---

# Phase 91 Plan 05: Delivery-aware search-command POST Summary

A search command is now sent exactly once unless the request provably never left Triggarr; a timed-out or gateway-failed command raises `CommandDeliveryUnconfirmed` instead of being resent, closing the double-search bug for Radarr, Sonarr and Lidarr (all use `ArrClient.post`).

## Commits

- d5a513ea feat(91-05): classify search-command errors from the original exception (RED test commit precedes it; see `git log`)
- aa2fc407 test(91-05): delivery-aware post tests and GET pins
- 759587fa feat(91-05): search commands are never blindly resent

## Shipped rule

`_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)` (single line, with a `noqa: E501`; the fixed four-member rule from Open Question 2, unchanged). `_UNCONFIRMED_STATUSES = {502, 504}`. The classifier uses only `isinstance` and the integer status code.

`post()`: attempt 1; "rejected" (other 4xx, 3xx) re-raises at once; "unconfirmed" raises `CommandDeliveryUnconfirmed(_sanitize_exc(exc)) from None`; "never_sent" and "retryable_5xx" wait 2 s and make exactly one more request, where "unconfirmed" again raises `CommandDeliveryUnconfirmed` and anything else logs a sanitized warning and re-raises. Written as two explicit attempts, no loop.

## TDD record (observed)

Task 1
- RED: `-k classif` gave 29 failed (ImportError on `_classify_command_error`, the intended failure). GREEN: 29 passed.

Task 2 (selector `-k "post or search_commands or test_get_"`)
- Pre-fix: 25 failed, 33 passed.
- RED (failed pre-fix, as planned): `test_post_unconfirmed_transport_error_sent_once` x6, `test_post_unconfirmed_gateway_status_sent_once` x2, `test_post_rejected_4xx_fails_without_retry` x7, `test_post_retry_never_sent_then_may_have_reached_is_unconfirmed`, `test_post_retry_never_sent_then_gateway_is_unconfirmed`, `test_post_retry_5xx_then_may_have_reached_is_unconfirmed` x2, `test_post_unconfirmed_exception_has_no_cause_or_context_leak`, `test_post_logs_contain_no_secret_or_url` ("unconfirmed" and "retry-unconfirmed" cases), `test_search_commands_use_delivery_aware_post` x3 (radarr, sonarr, lidarr).
- PASS pins (passed pre-fix, as planned): the never-left retries, never-sent-twice, never-sent-then-error-reply, 5xx-then-success, 5xx-twice, 5xx-then-never-sent, no-third-request, first-attempt success, all GET pins, and the "retried" and "retry-failed" log cases.
- Post-fix: `tests/test_clients.py` 146 passed.

No existing test asserted the old POST double-send behavior, so none was re-expressed.

Plan-end gate: `uv run pytest tests/ -x -q` gave 3814 passed, 1 skipped; `uv run ruff check triggarr/ tests/` gave All checks passed.

Acceptance greps: `raise CommandDeliveryUnconfirmed(_sanitize_exc(exc)) from None` count 2; `post()` body does not reference `_request_with_retry` and has one `asyncio.sleep(2)`; `git diff 129f8e24 --stat` for radarr.py, sonarr.py and lidarr.py is empty.

## Deviations from Plan

**1. [Rule 1 - Lint] SIM117 nested-with in the new tests**
- **Found during:** Task 2 (ruff after the test commit; the test commit had already landed)
- **Issue:** 15 SIM117 findings in the tests committed in aa2fc407.
- **Fix:** ruff autofix plus two manual merges; folded into the feat commit 759587fa rather than a separate style commit.
- **Cost if wrong:** none; test formatting only.
- **Commit:** 759587fa

**2. Process note:** one Bash heredoc append was blocked by the holdout-guard PreToolUse hook (not bypassed); the tests were added with the Edit tool instead. A small Python rewrite for the two `with` merges was permitted.

## Known Stubs

None.

## Threat Flags

None. T-91-14 (allowlist plus exhaustiveness test), T-91-16 (sanitized reason, `from None`, log tests) and T-91-17 (two explicit attempts, no-third-request test) are mitigated. T-91-15 (500/503 single retry) is the accepted owner decision D-03.

## Self-Check: PASSED

triggarr/clients/base.py and tests/test_clients.py exist; commits d5a513ea, aa2fc407, 759587fa exist on `phase-91-search-command-delivery-confidence`.
