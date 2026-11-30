---
phase: 91-search-command-delivery-confidence
verified: 2026-11-30T18:40:23Z
status: human_needed
score: 5/5 roadmap success criteria verified (SC3 verified against owner decision D-18, which supersedes its literal wording)
has_blocking_gaps: false
overrides_applied: 0
verified_head: 44b5bc41c2ab02a906ffc4f97ba847f1c5fb0b04
human_verification:
  - test: "Open the dashboard in a browser on the production dark theme with an instance whose last cycle had unconfirmed commands. Read the instance card's cycle line and open its detail expander."
    expected: "The line reads like 'Partial · 3 accepted, 0 failed, 2 unconfirmed · 5m ago' in amber and is legible. The expander says 'Show N detail(s)' (not 'failure reasons') and lists 'Search command to {App} unconfirmed ({reason})'."
    why_human: "The rendered HTML and text were checked; colour, contrast and layout on the dark theme can only be judged by eye."
  - test: "Open History and the dashboard activity rail with at least one watched unconfirmed row and one expired unconfirmed row. Hover each badge. Click the 'Unconfirmed' outcome filter."
    expected: "Both rows show an amber 'unconfirmed' badge that is legible on the dark theme. Hovering the watched row shows 'Triggarr couldn't confirm this search was accepted; still watching for a download.' Hovering the expired row shows '...No download was detected during the watch period. It may or may not have run.' The filter returns both rows and nothing else. The raw text 'unconfirmed_expired' never appears."
    why_human: "Tooltip display on hover and badge appearance are browser behavior; the tests assert the markup only."
---

# Phase 91: Search-Command Delivery Confidence Verification Report

**Phase Goal:** A search command is retried only when it's actually safe, and a command whose outcome is unknown is tracked honestly instead of counted as success or failure.
**Verified:** 2026-11-30T18:40:23Z
**Verified at:** HEAD 44b5bc41 (working tree clean before and after verification)
**Status:** human_needed
**Re-verification:** No (initial verification)

## How this was verified

The SUMMARY files were not used as evidence. Every truth below was checked by reading the code at HEAD and by running it:

- Full test suite, run once: `uv run pytest tests/ -q` gave 3968 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: clean.
- An independent probe written for this verification (not one of the repository's tests): 116 checks, 0 failed. It drives the real `RadarrClient`, `SonarrClient` and `LidarrClient` over a counting mock transport, then runs six real Radarr cycles through the engine and the scheduler's counter logic against a temporary database.
- A mutation check on a scratch copy (the repository was not touched): restoring the old "retry every failed POST once" behavior makes 80 tests fail in `tests/test_clients.py` and `tests/test_delivery_client_path.py`. The regression tests do fail on the unfixed code.
- An independent render of the instance card partial for four cycle shapes.

**Basis for verdicts.** The owner's review-round decisions in `91-CONTEXT.md` (2026-11-30) supersede parts of the plans: D-03 replaced, D-18 revised with its scope/amendment and corrupt-tag-list ruling, D-19, D-20, D-21, D-22. Where they conflict with the plan must-haves (SUPERSEDED notices on plans 91-01, 91-02, 91-04, 91-05, 91-06, 91-07), the code was verified against the decisions, not the superseded plan text. Each such case is marked "decision" in the tables.

## Goal Achievement

### Observable Truths (roadmap success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | A command that may have reached the app is never automatically resent; one that provably never left Triggarr is still retried; read requests keep their retry | VERIFIED | `triggarr/clients/base.py:163-209` (`ArrClient.post`), classification at `:77-91`. Probe: every concrete `httpx.TransportError` subclass outside the never-sent list gives exactly 1 POST and `CommandDeliveryUnconfirmed`, for all three apps. Connect error, connect timeout, pool timeout and unsupported protocol give exactly 2 POSTs. HTTP 500/502/503/504/520/524/599 give 1 POST (decision D-03 replaced: no retry for any 5xx). HTTP 400/401/404/409/429 give 1 POST and a failure. GET after a timeout, a 500 or a 404 is retried once. All three search commands go through `self.post` (`radarr.py:63`, `sonarr.py:174`, `lidarr.py:95`) and there is no other POST path in the clients. |
| 2 | Unknown delivery is recorded as "unconfirmed", distinct from accepted and failed, in the cycle result and in search history | VERIFIED | Cycle result: `CycleTally.unconfirmed` / `record_unconfirmed` / `to_record` in `triggarr/search/outcome.py:232-365`. History: `engine.py:602-621` writes a row with outcome `unconfirmed`. Probe: a timed-out command gives a cycle record of 0 accepted, 0 failed, 1 unconfirmed and one History row with outcome `unconfirmed`. Tracking resolves it to `grabbed` or `unconfirmed_expired`, never `unresolved` (`tracking.py:846-866`). |
| 3 | Unconfirmed commands never grade a cycle Failed; a cycle with any unconfirmed command grades Partial at worst; the consecutive-failure counter follows owner decision D-18 | VERIFIED (against decision D-18) | Grade: `grade_cycle` returns Partial whenever `unconfirmed >= 1` and nothing was accepted (`outcome.py:95-98`); `unconfirmed` is not part of `incomplete`. Counter: `cycle_alert_verdict` (`outcome.py:144-205`), called from `scheduler.py:408`. Probe: two timeout-only cycles leave the counter at 0; a timeout-only cycle after a real failure leaves it at 1 (neither reset nor advance); a 503-only cycle grades Partial and advances the counter with the wording "search endpoint errors ... the searches may or may not have run"; an accepted command resets it. See the note below this table. |
| 4 | The instance card shows how many commands in the last cycle were unconfirmed | VERIFIED (markup); visual check listed for a human | `cycle_grade.html:11` appends the count only when above zero. Independent render: "Partial · 3 accepted, 0 failed, 2 unconfirmed · 5m ago", expander "Show 1 detail" with "Search command to Radarr unconfirmed (request timeout) ×2". A cycle with zero unconfirmed renders exactly as before, and a record stored before this phase renders without the word. Wired through `routes.py:413` (`cycle_view`) and `app_card.html:34,48`. |
| 5 | An unconfirmed item counts as attempted for queue ordering; the documentation states the delivery limits plainly | VERIFIED | Ordering: `prioritize_batch` marks every batched item at dispatch regardless of outcome (`engine.py:302-368`). Probe: with three wanted movies and a batch of one, cycle 1 sent movie 1 (unconfirmed) and cycle 2 sent movie 2, not movie 1 again. Docs: `README.md:61-68`, "Search delivery limits": "unlikely, not impossible", "may or may not have run", not resent, keeps watching. Pinned by `test_readme_states_search_delivery_limits`. |

**Score:** 5/5 truths verified

**Note on truth 3 (needs the owner's attention, not a gap).** The roadmap criterion and DELIV-04 in `REQUIREMENTS.md` both still say unconfirmed commands "never add to the consecutive-failure counter". The owner's later decision D-18 (revised) changed that on purpose: when no command in a cycle was accepted, a cycle whose commands were answered with an HTTP 5xx error does count toward the repeated-error alert, and so does one with a confirmed queue problem (configured tag not found, malformed data). Timeouts and dropped connections alone still never count. The code matches D-18 exactly and the README describes it. The wording of DELIV-04 and success criterion 3 has not been updated to match. This is a product-wording decision for the owner: either reword DELIV-04 / criterion 3 to the D-18 rule, or accept the mismatch as recorded. I did not edit either file.

### Plan must-haves (merged; deduplicated against the roadmap criteria)

| Plan | Must-have | Status | Evidence |
|------|-----------|--------|----------|
| 91-01 | Third tally bucket with its own grouped reasons | VERIFIED | `outcome.py:232-253` |
| 91-01 | Any unconfirmed command means never Failed (all-unconfirmed, with failed, with accepted) | VERIFIED | `outcome.py:95-98`; `test_grade_cycle_all_unconfirmed_is_partial`; probe |
| 91-01 | Zero-unconfirmed cycles grade as before | VERIFIED | Branch order in `grade_cycle`; full suite passes |
| 91-01 | Stored record carries count and reasons; old or tampered records read as zero | VERIFIED | `outcome.py:361-364`, `as_count` at `:368`; render of a pre-phase record shows no "unconfirmed" |
| 91-01 | Card view exposes count and "Search command to {App} unconfirmed ({reason})" rows | VERIFIED | `outcome.py:448-460`; probe output |
| 91-01 | "Unconfirmed cycles never feed the failure alert" | SUPERSEDED by decision D-18 | Verified against D-18 instead (truth 3) |
| 91-02 | Two History outcomes: `unconfirmed`, `unconfirmed_expired` | VERIFIED | `db.py:826-829` |
| 91-02 | Watched row is pending everywhere (tracking selection, never pruned, pending limit) | VERIFIED | `PENDING_OUTCOMES` feeds `_PENDING_SQL` / `_NOT_PENDING_SQL`, used at `db.py:940-953, 1007-1010, 1239, 1644, 1698, 1717` |
| 91-02 | Removed instance closes watched unconfirmed rows as `instance_removed` | SUPERSEDED by decision D-19 | Now closes as `unconfirmed_expired` with the exact detail "Watching stopped because the instance was removed; whether the search ran remains unknown." (`db.py:1600-1612`); pinned by `test_instance_removed_unconfirmed_rows_stay_out_of_stats_and_flag_watch_stopped` |
| 91-02 | Pending limit applies to unconfirmed inserts | VERIFIED | `db.py:940` (`if outcome in PENDING_OUTCOMES`) |
| 91-02 | Grab rate leaves both states out; resolved-to-grabbed counts | VERIFIED | `db.py:1868, 1950`; `test_unconfirmed_rows_left_out_of_grab_rate`; end-to-end grab-rate tests pass |
| 91-02 | Filter `unconfirmed` returns both states only | VERIFIED | `db.py:1138-1139`; probe (4 rows, all unconfirmed) |
| 91-03 | Watched for a download like an accepted search, all three apps | VERIFIED | `tracking.py:846-866`; per-app end-to-end tests pass |
| 91-03 | Download detected resolves to `grabbed` with normal credit | VERIFIED | `test_unconfirmed_row_resolves_to_grabbed_and_counts_in_grab_rate` (3 apps) |
| 91-03 | Sonarr partial handling same as accepted | VERIFIED | `effective_current` rewrite at `tracking.py:847`; `test_sonarr_unconfirmed_partial_keeps_grab_ownership` |
| 91-03 | Expiry with no download gives `unconfirmed_expired`, never `unresolved` | VERIFIED | `tracking.py:860-865` |
| 91-03 | `searched` rows still expire to `unresolved` | VERIFIED | Remap is gated on `watched_unconfirmed` |
| 91-03 | Tracking summary counts and logs `unconfirmed_expired`, tolerant of a missing key | VERIFIED | `scheduler.py:292, 305` use `.get(..., 0)` |
| 91-04 | Unconfirmed is counted separately and saved with full item identity, three apps | VERIFIED | `engine.py:602-621`; six call sites `:1278-1922` |
| 91-04 | An unconfirmed command never aborts the cycle | VERIFIED | Exception handled inside `_search_and_record`; returns False |
| 91-04 | Unsaved History row counts as history-not-saved and the cycle carries on | VERIFIED | `_record_pending_search_row`, `engine.py:509-561` |
| 91-04 | All-unconfirmed cycle "leaves the counter at zero / resets it" | SUPERSEDED by decision D-18 | Now neither increments nor resets on timeouts alone; verified by probe (stays at 1 after a prior failure) |
| 91-04 | Connection status untouched; last successful search moves only on an accepted command | VERIFIED | `engine.py:692-694`; probe: `connected` stays True, stamp unset until an accepted cycle |
| 91-04 | One warning per affected cycle plus one per item; no URL or key in logs or History | VERIFIED | `engine.py:695-701, 604-609`; probe: stored details contain no key or host; `test_no_secret_or_url_in_logs_or_history_end_to_end` |
| 91-04 | Attempted for queue ordering | VERIFIED | Truth 5 |
| 91-05 | May-have-reached errors: sent once, unconfirmed | VERIFIED | Truth 1 |
| 91-05 | Never-sent errors: retried once after 2 seconds | VERIFIED | `base.py:187-195` |
| 91-05 | Safe retry then may-have-reached or 5xx gives unconfirmed; never-sent again or 4xx fails | VERIFIED | `base.py:198-209`; probe (connect error then timeout; then 503; twice) |
| 91-05 | 4xx fails immediately | VERIFIED | Truth 1 |
| 91-05 | "Any other 5xx is retried once" | SUPERSEDED by decision D-03 (replaced) | Every 5xx is sent once and recorded unconfirmed with `http_5xx=True` |
| 91-05 | GET retry unchanged | VERIFIED | `_request_with_retry` at `base.py:122-161` |
| 91-05 | Decision made from the original exception, not sanitized text; typed classification | VERIFIED | `_classify_command_error` uses `isinstance` and status code; `CommandErrorKind` enum (decision D-21); unknown defaults to never resend |
| 91-06 | Card line and expander wording | VERIFIED | Truth 4; mixed failure-plus-unconfirmed card says "Show 2 details" (decision D-21) |
| 91-06 | Amber "unconfirmed" badge for both states, exact tooltips, "Unconfirmed" filter option | VERIFIED (markup) | `history_results.html:83, 106, 153, 160-162, 165`; the amber classes are present in the compiled `output.css`. Removal-closed rows show their stored detail, not the expiry tooltip (decision D-19). |
| 91-06 | Activity rail amber pill for both states | VERIFIED (markup) | `activity_rail.html:89-94` |
| 91-07 | End-to-end through real clients and engine, three apps | VERIFIED | `tests/test_delivery_client_path.py` (the POST path is the real client; only the read-side fetches are mocked) |
| 91-07 | No later resend and no command-status lookup | VERIFIED | `test_no_resend_and_no_command_status_lookup_after_unconfirmed` |
| 91-07 | README statement | VERIFIED | Truth 5 |
| 91-07 | Every fix has a regression test; no runtime dependency added | VERIFIED | Mutation check (80 failures); no change to `pyproject.toml` or `uv.lock` since the merge base |
| Decision D-22 | Accepted rows also start their tracking window at dispatch | VERIFIED | `engine.py:599, 649`; `test_accepted_row_window_starts_at_dispatch_so_grab_before_slow_reply_counts` |
| Decision D-18 corrupt tag list | A received-but-corrupt tag list is a confirmed data failure; an unloadable one is neutral | VERIFIED | `engine.py:931-988`; `test_resolve_tag_scope_malformed_tag_list_is_confirmed_with_distinct_reason` |

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `triggarr/clients/base.py` | Delivery-aware `post`, `CommandDeliveryUnconfirmed`, typed classification | VERIFIED | Substantive and used by all three clients |
| `triggarr/search/outcome.py` | Unconfirmed bucket, grading, alert rule, card view | VERIFIED | Used by engine, scheduler and routes |
| `triggarr/search/engine.py` | Unconfirmed branch, cycle warning | VERIFIED | Six call sites across three cycle functions |
| `triggarr/search/scheduler.py` | Counter driven by `cycle_alert_verdict`; tracking summary | VERIFIED | `:408` |
| `triggarr/db.py` | Outcome constants, shared pending rule, stats exclusion, filter expansion, removal close-out | VERIFIED | |
| `triggarr/tracking.py` | Resolution of watched unconfirmed rows | VERIFIED | |
| `triggarr/state.py` | `LastCycleRecord` keys | VERIFIED | `:63-69` |
| `triggarr/templates/partials/cycle_grade.html` | Card line and expander label | VERIFIED | Rendered independently |
| `triggarr/templates/partials/history_results.html` | Badge, tooltips, filter | VERIFIED (markup) | |
| `triggarr/templates/partials/activity_rail.html` | Amber pill | VERIFIED (markup) | |
| `README.md` | "Search delivery limits" section | VERIFIED | `:61-68` |
| `tests/test_delivery_client_path.py` | End-to-end tests | VERIFIED | Collected and passing |

### Key Link Verification

| From | To | Via | Status |
|------|----|-----|--------|
| `search_movies` / `search_season` / `search_albums` | `ArrClient.post` | `self.post(...)` | WIRED |
| `ArrClient.post` | `_classify_command_error` | called with the original exception on both attempts | WIRED |
| `ArrClient.post` | `CommandDeliveryUnconfirmed` | raised with sanitized reason | WIRED |
| `_search_and_record` | `CycleTally.record_unconfirmed` | `except CommandDeliveryUnconfirmed` placed before the generic handler | WIRED |
| `_search_and_record` | `insert_search_entry` | `outcome=OUTCOME_UNCONFIRMED` through the shared pending-row helper | WIRED |
| `CycleTally.to_record` | `grade_cycle` | required keyword `unconfirmed=self.unconfirmed` | WIRED |
| `_evaluate_cycle_outcome` | `cycle_alert_verdict` | reads the persisted `last_cycle` | WIRED |
| `insert_search_entry` | `PENDING_OUTCOMES` | cap guard | WIRED |
| `get_dashboard_stats` | `UNCONFIRMED_OUTCOMES` | `NOT IN` fragment in both queries | WIRED |
| `cycle_grade.html` | `cycle_view` | `routes.py:413` | WIRED |
| History filter chip | `get_search_history` expansion | `outcome=unconfirmed` | WIRED |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `cycle_grade.html` | `app.last_cycle.unconfirmed` | `state[app][inst]["last_cycle"]` written by `_finalize_cycle` from the live tally | Yes (probe: real cycle gives 1) | FLOWING |
| `history_results.html` | `entry.outcome`, `entry.watch_stopped` | `get_search_history` reading `search_history` rows written by the engine and tracker | Yes | FLOWING |
| `activity_rail.html` | `entry.outcome` | `get_recent_searches` | Yes | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Whole suite | `uv run pytest tests/ -q` (once) | 3968 passed, 1 skipped | PASS |
| Lint | `uv run ruff check triggarr/ tests/` | All checks passed | PASS |
| Delivery rules through real clients, engine and counter | independent probe script | 116 checks, 0 failed | PASS |
| Tests fail on unfixed code | old blind POST retry restored in a scratch copy | 80 failed | PASS |
| Card wording | independent render of `cycle_grade.html` | matches D-09 / D-10 / D-21 | PASS |

### Probe Execution

No `scripts/*/tests/probe-*.sh` probes are declared or implied by this phase. Not applicable.

### Requirements Coverage

All seven IDs are claimed by at least one plan; none is orphaned. `REQUIREMENTS.md` still lists all seven as unchecked / Pending; I did not change it.

| Requirement | Source Plan(s) | Description | Status | Evidence |
|-------------|----------------|-------------|--------|----------|
| DELIV-01 | 91-05, 91-07 | A command that may have reached the app is not sent again automatically | SATISFIED | Truth 1 |
| DELIV-02 | 91-05, 91-07 | A command that never left Triggarr is still retried; reads keep their retry | SATISFIED | Truth 1 |
| DELIV-03 | 91-01, 91-02, 91-03, 91-04, 91-06, 91-07 | Recorded as "unconfirmed" in the cycle result and History | SATISFIED | Truth 2 |
| DELIV-04 | 91-01, 91-04 | Never grades Failed; counter rule | SATISFIED against owner decision D-18; the requirement's wording is out of date | Truth 3 and its note. Owner to decide on rewording. |
| DELIV-05 | 91-01, 91-06 | Card shows the unconfirmed count | SATISFIED (visual check pending) | Truth 4 |
| DELIV-06 | 91-04 | Unconfirmed counts as attempted for queue ordering | SATISFIED | Truth 5 |
| DELIV-07 | 91-07 | Documentation states the delivery limits plainly | SATISFIED | Truth 5 |

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `HACK` or placeholder markers in the files this phase changed. No stubs found. Items below are informational only and do not affect the goal.

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `.planning/REQUIREMENTS.md` / `.planning/ROADMAP.md` | DELIV-04, criterion 3 | Wording predates decision D-18 | Info (owner decision) | The text says "never add to the consecutive-failure counter"; the shipped rule lets 5xx replies and confirmed queue problems count |
| `.planning/ROADMAP.md` | Phase 91, wave 5 line | Says "502/504 become unconfirmed" | Info | Predates D-03 replaced (all 5xx) |
| `triggarr/db.py` | 1203 | `get_trackable_entries` docstring says "outcome 'searched' or 'partial'" | Info | Stale comment; the query uses the shared pending rule and does select unconfirmed rows |
| `triggarr/search/engine.py` | 904-905 | Docstring says "Both reasons" (there are three) | Info | Already recorded as IN-01 in `91-REVIEW-5.md` |
| `triggarr/templates/partials/app_card.html` | 71-72 | Multi-queue malformed-tag badge branch has no test | Info | Already recorded as IN-02 in `91-REVIEW-5.md` |

### Human Verification Required

### 1. Instance card on the dark theme

**Test:** Open the dashboard in a browser with an instance whose last cycle had unconfirmed commands. Read the cycle line and open the detail expander.
**Expected:** "Partial · N accepted, N failed, N unconfirmed · time" in amber, legible; expander labelled "Show N detail(s)" listing "Search command to {App} unconfirmed ({reason})".
**Why human:** The markup and text were verified; colour, contrast and layout need eyes.

### 2. History and activity rail badges, tooltips and filter

**Test:** With one watched and one expired unconfirmed row, view History and the activity rail, hover each badge, and click the "Unconfirmed" filter.
**Expected:** Amber "unconfirmed" badge on both rows; the two tooltips as worded in D-12 and D-13; the filter returns both rows only; "unconfirmed_expired" never appears as text.
**Why human:** Hover tooltips and badge appearance are browser behavior.

### Gaps Summary

No gaps. All five roadmap success criteria and all seven requirements are met in the code at HEAD, confirmed by running the real client, engine, scheduler and database code rather than by reading summaries. Status is `human_needed` only because the amber badges, tooltips and card line have not been looked at in a browser on the production theme.

One item needs an owner decision but does not block the goal: the wording of DELIV-04 and roadmap success criterion 3 no longer matches the alert rule the owner chose in D-18.

---

_Verified: 2026-11-30T18:40:23Z_
_Verifier: Claude (bm-verifier)_
