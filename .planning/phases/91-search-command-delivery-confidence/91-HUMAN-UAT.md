---
status: complete
phase: 91-search-command-delivery-confidence
source: [91-VERIFICATION.md]
started: 2026-11-30T18:42:14Z
updated: 2026-11-30T18:42:14Z
---

## Current Test

[testing complete, see 91-UAT.md]

## Tests

### 1. Instance card on the dark theme
expected: With a cycle that had unconfirmed commands, the card shows a legible amber "Partial · N accepted, N failed, N unconfirmed · time" line, and the expander reads "Show N detail(s)" and lists "Search command to {App} unconfirmed ({reason})".
result: pass

### 2. History page and activity rail
expected: With one watched and one expired unconfirmed row, both show an amber "unconfirmed" badge with the D-12 (watching) and D-13 (expired) tooltips; the "Unconfirmed" History filter returns exactly those rows; no raw "unconfirmed_expired" text appears.
result: pass

## Summary

total: 2
passed: 2
issues: 0
pending: 0
skipped: 0
blocked: 0

## Gaps
