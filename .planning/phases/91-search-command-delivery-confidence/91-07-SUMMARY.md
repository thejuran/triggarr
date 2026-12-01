---
phase: 91-search-command-delivery-confidence
plan: 07
subsystem: delivery-integration
tags: [integration, readme, docs, tdd]
requires: [91-03, 91-04, 91-05, 91-06]
provides:
  - "tests/test_delivery_client_path.py: 32 end-to-end cases from the real client POST through engine, History, tracking, stats and rendered pages"
  - "README '### Search delivery limits' section, pinned by tests/test_docs_accuracy.py"
affects: []
tech-stack:
  added: []
  patterns: ["real client class over httpx.MockTransport with wanted-list fetches mocked; scripted POST replies and a request log"]
key-files:
  created:
    - tests/test_delivery_client_path.py
  modified:
    - README.md
    - tests/test_docs_accuracy.py
key-decisions:
  - "No production code changed; the whole chain already behaved correctly on first run"
requirements-completed: [DELIV-01, DELIV-02, DELIV-03, DELIV-07]  # backfilled 2026-11-30 from the plan's requirements; each SATISFIED in 91-VERIFICATION.md Requirements Coverage
duration: ~25min
completed: 2026-11-29
---

# Phase 91 Plan 07: End-to-end delivery proof and README limits Summary

The full chain (real client POST, engine, History, tracking, stats, rendered card and History) is now tested for Radarr, Sonarr and Lidarr, and the README states plainly that a duplicate search is unlikely, not impossible.

## Commits

- 19cb6c58 test(91-07): end-to-end search delivery tests through the real clients
- 771b87d6 test(91-07): README delivery-limits test
- e9f157f2 docs(91-07): state search delivery limits in the README

## TDD record (observed)

Task 1: all 32 cases are PASS pins; first run 32 passed, none failed (no seam defect, so no `fix(91-07)` commit). Cases: read timeout, server disconnect, 502 (each x3 apps: one POST, "unconfirmed" row, partial grade 0/0/1, last successful search untouched, connected); connect error retried then accepted (x3, two POSTs, "searched"); 400 sent once and "failed" (x3); 500 retried once then "failed" (x3); unconfirmed to grabbed with a 100.0 grab rate and one lifetime credit (x3); unconfirmed to "unconfirmed_expired" outside a 100.0 grab rate (x3); no resend and no `/command` request during tracking (x3); card plus History rendering (Radarr); no secret or URL in logs or rows (x3); History data lists the unconfirmed row.

Revert evidence (D-00a): I temporarily made `ArrClient.post` delegate to `_request_with_retry("POST", ...)`. `-k read_timeout` then failed for all three apps with `assert 2 == 1` (two POSTs). Restored with `git checkout -- triggarr/clients/base.py`; `git status --porcelain triggarr/` was empty. Never committed.

Task 2: both new docs tests were RED before the edit (missing "search delivery limits" phrase), 2 failed; after the README edit `tests/test_docs_accuracy.py` 7 passed. The README had no existing retry sentence to correct. No CHANGELOG edit (CHANGELOG is version-headed and belongs to the release step; tests/test_changelog.py does not require an entry). `git diff 129f8e24 --stat -- pyproject.toml uv.lock` is empty.

Phase gate: `uv run pytest tests/ -x -q` gave 3870 passed, 1 skipped; `uv run ruff check triggarr/ tests/` gave All checks passed.

## Deviations from Plan

None - plan executed as written. The wanted-list and library-count fetches are mocked on the real client instance (as the plan allows); search and POST are real.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Not verified

Selector commands from VALIDATION.md were not run individually; the full suite (which contains them) passed. The visual check of amber badges in a browser remains with /bm:verify-work.

## Self-Check: PASSED

Files and commits 19cb6c58, 771b87d6, e9f157f2 exist.
