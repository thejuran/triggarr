---
status: partial
phase: 90-removed-instance-pending-search-lifecycle
source: [90-VERIFICATION.md]
started: 2026-11-19T19:00:00Z
updated: 2026-11-20T00:00:00Z
---

## Current Test

Walkthrough run 20261119-190915-phase-90-human-uat (2026-11-19). It ran locally from the PR #65 code (db2f6b08) against a read-only copy of the production config and database; production was not touched. Two parts are left for the owner on production after merge (see Gaps).

## Tests

### 1. "Instance removed" badge, tooltip and filter in a real browser
expected: History and the dashboard activity rail show a gray "Instance removed" badge/pill that reads as distinct from "Legacy — tracking discontinued"; hovering shows "This instance was removed before the search finished; it will not be checked again."; the History outcome filter narrows to those rows.
result: partial. History passed:
- the gray "Instance removed" badge shows the expected hover text;
- Legacy rows show "Legacy — tracking discontinued" with their own hover text;
- the "Instance removed" outcome filter narrowed the list to exactly those rows (2 of 2).
Activity rail not checked: it renders only at widths of 1280 px and up, the walkthrough browser was 1200 px, and resizing is not an allowed walkthrough action. Owner check after merge.

### 2. Removal and same-name reuse against a live Radarr, Sonarr or Lidarr
expected: removing an instance with pending searches (Remove action, and separately a Save Settings submission that leaves it out) turns its pending searches into "Instance removed" under the original name; a new instance added under the same name shows none of the old totals and is never credited after a cycle runs.
result: Remove action passed, with an issue:
- The removal of Radarr "Default" against the live Radarr closed its 310 pending searches; the log said "Closed out 310 pending search(es) of removed Radarr/Default".
- A new "Default" got a new stable ID. Its stats showed Movies 0 and a 0% grab rate (the old instance had 161). After the tracking delay only its own search was pending, and the old rows were unchanged.
- Issue F1: the History row limit (`max_history_rows`, 1000; production was already full) pruned 308 of the 310 closed rows at the next insert, so they did not stay visible. Owner ruling 2026-11-19: fix before merge (see Gaps).
Save Settings omission not checked: a single tab cannot produce it (Back re-fetches Settings), and a second tab is not an allowed walkthrough action. Owner check after merge: open Settings in two tabs, add an instance in the second, then Save Settings in the first.

### 3. First start on a copy of the production database
expected: the startup log shows one INFO line per app with how many searches are being closed as "Instance removed", then a normal startup; a second start closes nothing.
result: pass.
- The first start logged "Startup: closing 5 pending search(es) of Lidarr as Instance removed (no configured instance owns them)" before the write, then "closed 5", then a normal startup.
- Radarr (309 pending) and Sonarr (196 pending) were left alone. They printed no line because nothing was closed.
- The second start closed nothing and logged no errors.

## Summary

total: 3
passed: 1
issues: 1
pending: 0
skipped: 0
blocked: 2 (parts of tests 1 and 2, owner checks after merge)

## Gaps

- F1, fix before merge (owner 2026-11-19): "Instance removed" rows now have their own row budget of `max_history_rows`, so finished searches no longer prune them, and they stay bounded. The fix needs fresh review on the new PR head.
- Owner checks on production after merge: the activity-rail pill and hover text, at a window width of 1280 px or more; removal by a Save Settings submission that leaves an instance out (two tabs).
