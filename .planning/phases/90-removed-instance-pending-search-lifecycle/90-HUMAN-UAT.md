---
status: complete
phase: 90-removed-instance-pending-search-lifecycle
source: [90-VERIFICATION.md]
started: 2026-11-19T19:00:00Z
updated: 2026-11-30T02:55:00Z
---

## Current Test

Walkthrough run 20261119-190915-phase-90-human-uat (2026-11-19) ran locally from the PR #65 code against a read-only copy of production. The remaining parts ran on production on 2026-11-29 (main b23a2b3e) in the owner's Chrome. One open finding, F2 (see Gaps).

## Tests

### 1. "Instance removed" badge, tooltip and filter in a real browser
expected: History and the dashboard activity rail show a gray "Instance removed" badge/pill that reads as distinct from "Legacy — tracking discontinued"; hovering shows "This instance was removed before the search finished; it will not be checked again."; the History outcome filter narrows to those rows.
result: pass. History passed (2026-11-19, production copy):
- the gray "Instance removed" badge shows the expected hover text;
- Legacy rows show "Legacy — tracking discontinued" with their own hover text;
- the "Instance removed" outcome filter narrowed the list to exactly those rows (2 of 2).
Activity rail passed on production, 2026-11-29: v2.12.1 at main b23a2b3e, in the owner's Chrome at 1470 px wide.
- The Spare search showed a gray dot and a gray "INSTANCE REMOVED" pill, styled differently from the colored outcomes (FAILED red, SEARCHED amber).
- The pill's hover text (title) is "This instance was removed before the search finished; it will not be checked again."
- The rail had no Legacy entry to compare against, because it shows recent rows only. The comparison with Legacy passed in History on 2026-11-19.

### 2. Removal and same-name reuse against a live Radarr, Sonarr or Lidarr
expected: removing an instance with pending searches (Remove action, and separately a Save Settings submission that leaves it out) turns its pending searches into "Instance removed" under the original name; a new instance added under the same name shows none of the old totals and is never credited after a cycle runs.
result: pass (Remove action passed with issue F1, fixed; Save Settings step re-tested after the F2 fix, 2026-11-30):
- The removal of Radarr "Default" against the live Radarr closed its 310 pending searches; the log said "Closed out 310 pending search(es) of removed Radarr/Default".
- A new "Default" got a new stable ID. Its stats showed Movies 0 and a 0% grab rate (the old instance had 161). After the tracking delay only its own search was pending, and the old rows were unchanged.
- Issue F1: the History row limit (`max_history_rows`, 1000; production was already full) pruned 308 of the 310 closed rows at the next insert, so they did not stay visible. Owner ruling 2026-11-19: fix before merge (see Gaps).
Save Settings omission FAILED on production, 2026-11-29 (finding F2). Two tries:
- Spare (enabled, 1 pending search): tab 1's form was loaded before Spare existed; Spare was added and saved in tab 2; then tab 1 was saved.
- Spare2 (disabled, no key): the same sequence, with request capture.
In both, tab 1's submitted fields did not include the instance (checked just before saving), the POST to /settings went through, and triggarr.toml was rewritten (16:19:27 and 16:25:03), yet the instance stayed configured. Nothing was logged: no removal, no close-out, no warning.
Root cause (found 2026-11-29): building the new settings re-read triggarr.toml and merged the omitted instance back in. Fixed on branch `fix-stale-settings-form-omission`. Owner decision 2026-11-29 changed what this step expects: a Save Settings form loaded before the instance list changed is refused whole.
Re-test PASSED on production, 2026-11-30 (main `80665224`, PR #67, in the owner's Chrome):
- tab 1 loaded Settings with Radarr Default and Sonarr Default; tab 2 added Radarr "Spare";
- tab 1's Save Settings showed "Settings not saved" (an instance was added or removed since that page was loaded); triggarr.toml was not rewritten (mtime unchanged), `[radarr.Spare]` stayed, nothing was closed out, and the log said "Settings save refused: the instance list changed since the settings page was loaded";
- Save Settings again from the refreshed page succeeded with no notice; the file was rewritten keeping Default, Spare, Sonarr Default and `[auth]`;
- Spare was then removed with the Remove action ("Closed out 0 pending search(es) of removed Radarr/Spare").
Remove action re-checked live on production: removing Spare logged "Closed out 1 pending search(es) of removed Radarr/Spare", and removing Spare2 closed out 0.
Production upgrade confirmed: the first start of the new build logged "Startup: closing 5 pending search(es) of Lidarr as Instance removed", matching the 2026-11-19 run on the production copy.

### 3. First start on a copy of the production database
expected: the startup log shows one INFO line per app with how many searches are being closed as "Instance removed", then a normal startup; a second start closes nothing.
result: pass.
- The first start logged "Startup: closing 5 pending search(es) of Lidarr as Instance removed (no configured instance owns them)" before the write, then "closed 5", then a normal startup.
- Radarr (309 pending) and Sonarr (196 pending) were left alone. They printed no line because nothing was closed.
- The second start closed nothing and logged no errors.

## Summary

total: 3
passed: 3 (test 1 in full, test 2 after the F1 and F2 fixes, test 3)
issues: 2 (F1 fixed in PR #65; F2 fixed in PR #67)
pending: 0
skipped: 0
blocked: 0

## Gaps

- F1: fixed in PR #65 (d4719c63): "Instance removed" rows have their own `max_history_rows` budget. Verified on production 2026-11-29.
- F2: fixed in PR #67 (merged `80665224`, deployed 2026-11-30). A stale Save Settings form re-merged the config file and kept the instance it left out; by owner decision a stale form is now refused. Verified on production 2026-11-30 (see test 2).
