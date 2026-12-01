---
status: complete
phase: 91-search-command-delivery-confidence
source: [91-VERIFICATION.md, 91-HUMAN-UAT.md, 91-01..07-SUMMARY.md]
started: 2026-11-30T18:52:31Z
updated: 2026-11-30T19:00:00Z
---

## Current Test

[testing complete]

## How this was tested

Phase 91 is not deployed (production runs `:main`), so by owner choice the walkthrough ran the phase branch
locally at HEAD 53dc2be0 against a fake Radarr that hangs on search commands for two of five movies
(request timeout 2 s, tracking window 1 min). The unconfirmed data was produced by the real client, engine,
tracking and database code, not inserted by hand. Driven in Playwright; journal and screenshots in
/tmp/walkthrough/20261130-135300-phase-91-human-uat/ (temporary, not committed).

## Tests

### 1. Instance card on the dark theme
expected: Cycle line "Partial · 3 accepted, 0 failed, 2 unconfirmed · <time>" in amber and legible; expander "Show N detail(s)" lists "Search command to Radarr unconfirmed (request timeout)".
result: pass
observed: "Partial · 3 accepted, 0 failed, 2 unconfirmed · 34s ago" in amber, legible; expander "Show 1 detail" lists "Search command to Radarr unconfirmed (request timeout) ×2". No console errors. The fake Radarr received exactly one POST per timed-out command (no resend).

### 2. History page and activity rail
expected: Watched and expired unconfirmed rows both show an amber "unconfirmed" badge; tooltips match D-12 (watching) and D-13 (expired); the "Unconfirmed" filter returns exactly those rows; the raw expired-state name never appears.
result: pass
observed: History shows amber "unconfirmed" badges on 2 watched and 4 expired rows, with the exact D-12 and D-13 tooltip text. The "Unconfirmed" filter shows "1-6 of 6", only those rows. The raw state name never appears on History or in the rail.
limitations: Native hover tooltips can't be captured in Playwright screenshots, so the text was checked through the accessibility tree. The activity rail is hidden below 1280 px and the walkthrough may not resize the browser, so the rail was checked by its markup (same amber badge classes and tooltip text as History), not by eye.

## Summary

total: 2
passed: 2
issues: 0
pending: 0
skipped: 0
blocked: 0

## Gaps

[none]

## Observations (not defects)

- The dashboard log panel shows the raw tracking-summary log line (its expired-unconfirmed count uses the internal state name), in the same style as the existing partial_expired count. This is log text, not a badge or label.
