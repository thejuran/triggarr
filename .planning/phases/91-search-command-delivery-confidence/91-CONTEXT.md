# Phase 91: Search-Command Delivery Confidence - Context

**Gathered:** 2026-11-29
**Status:** Ready for planning

<domain>
## Phase Boundary

A Radarr, Sonarr or Lidarr search command (the POST to `/command`) is retried only when it is actually safe, and a command whose delivery is unknown is recorded as "unconfirmed" — distinct from accepted and failed — in the cycle result, on the instance card and in search history. Read (GET) requests keep their existing retry. Delivers DELIV-01..07. Asking the app afterwards whether the command landed (FUT-14) and resending unconfirmed commands later are out of scope.

</domain>

<decisions>
## Implementation Decisions

### Carried forward (requirements and milestone rules, not re-asked)
- **D-00a:** No new runtime dependency. Each fix lands with a regression test that fails on the unfixed code.
- **D-00b:** (DELIV-04, owner 2026-11-15) Unconfirmed commands never grade a cycle Failed and never add to the consecutive-failure counter (`search_failures`, read via `_evaluate_cycle_outcome` in `search/scheduler.py`). A cycle containing any unconfirmed command grades Partial at worst — including a cycle where every dispatched command was unconfirmed (zero accepted, zero failed). Note research FEATURES.md: under today's `grade_cycle` formula an all-unconfirmed cycle would fall into the Failed branch if fed through `incomplete`; the grading must be built so it cannot.
- **D-00c:** Transport retry rule (DELIV-01/02): a search command whose request provably never left Triggarr (connection could not be established, e.g. `ConnectError`/`ConnectTimeout`, and pool-acquire timeouts if the planner confirms they are pre-send) keeps its retry. A command that may have reached the app (read/write timeout, connection dropped after sending, protocol error mid-exchange) is never resent and is recorded unconfirmed. If the safe retry itself then hits a may-have-reached-the-app error, that is unconfirmed too. GET requests keep their existing retry unchanged.
- **D-00d:** The retry/unconfirmed decision is made from the original exception object, never from the sanitized `_sanitize_exc` string (research PITFALLS Pitfall 3). The sanitized string stays the only thing logged or stored.
- **D-00e:** (DELIV-06) Queue ordering already counts an unconfirmed item as attempted: `prioritize_batch` marks every batched item in the searched-log at dispatch time, regardless of outcome. No behavior change; the phase adds a test pinning that an unconfirmed item is not re-searched ahead of never-tried items.
- **D-00f:** Out of scope: FUT-14 (confirm via `GET /command/{id}`), and any automatic resend of an unconfirmed command on a later cycle (REQUIREMENTS.md Out of Scope).

### Error replies (app or proxy answered with an HTTP error)
- **D-01:** Rejected (HTTP 4xx): the search command fails immediately with no retry. (Today every error is retried once.)
- **D-02:** Gateway errors (HTTP 502 and 504): no retry; recorded as unconfirmed, because a proxy may already have forwarded the command.
- **D-03:** Other server errors (HTTP 500, 503 and any other 5xx not in D-02): keep the single retry; if the retry also errors, the command fails. If the retry instead hits a may-have-reached-the-app transport error or a 502/504, it is unconfirmed (D-00c/D-02).
- **D-04:** D-01..D-03 apply to search-command POSTs only. GET retry behavior is unchanged.

### Grab tracking of unconfirmed searches
- **D-05:** An unconfirmed search gets a History row that is watched for a download during the normal tracking window, exactly like an accepted search (same item matching, same window, all three apps).
- **D-06:** If a download is detected in the window, the row resolves to the normal `grabbed` outcome (green badge) — which also shows the command did run. Partial-episode handling for Sonarr follows the same rules as an accepted search.
- **D-07:** If the window expires with no download, the row resolves to a final `unconfirmed` state — never `unresolved` — so it doesn't read as a confirmed search that found nothing.
- **D-08:** Stats: an unconfirmed search that resolves to grabbed counts in grab-rate and effectiveness figures in both numerator and denominator, like any successful search. An unconfirmed search that never resolves to a grab (still watching, or expired unconfirmed) is excluded from both, the same way Legacy and "Instance removed" rows are excluded today.

### Card wording
- **D-09:** The card's cycle line appends the unconfirmed count only when it is above zero: `Partial · 3 accepted, 0 failed, 2 unconfirmed · 5m ago`. With zero unconfirmed the line is exactly as today.
- **D-10:** The card's detail expander lists unconfirmed commands as a reason line in the existing style: `Search command to {App} unconfirmed ({sanitized reason})` with the usual `×N` grouping. The expander's summary label must not call these "failure reasons" when the only reasons are unconfirmed ones (e.g. "Show 1 detail", matching the existing unevaluated-only wording logic in `cycle_grade.html`).

### History wording
- **D-11:** Badge text `unconfirmed`, amber (the Partial color, `bg-amber-500/20 text-amber-400`), shown both while the row is being watched and after the window expires without a grab.
- **D-12:** Tooltip while watching (exact text): "Triggarr couldn't confirm this search was accepted; still watching for a download."
- **D-13:** Tooltip after expiry (exact text): "Triggarr couldn't confirm this search was accepted. No download was detected during the watch period. It may or may not have run."
- **D-14:** The History outcome filter gets an "Unconfirmed" option alongside the existing outcomes. Unconfirmed must never be shown as Legacy, "Instance removed", failed, searched or unresolved.

### Side effects
- **D-15:** `last_successful_search` moves only when at least one command in the cycle is confirmed accepted. An all-unconfirmed cycle still updates `last_run` ("last checked") and grades Partial.
- **D-16:** No escalation for repeated unconfirmed cycles: no connection-status change (`connected`/`unreachable_since` untouched by unconfirmed commands), no unhealthy flag, no new counter. Each affected cycle logs one warning with its unconfirmed count (secrets redacted by the existing sink). Existing "couldn't reach" handling for real connection failures is unchanged.

### Documentation
- **D-17:** (DELIV-07) The README states plainly: a duplicate search is made unlikely, not impossible; an unconfirmed command may or may not have run; Triggarr does not resend it and keeps watching for a download.

### Review-round decisions (owner, 2026-11-30, after the phase-end BM + Codex + vibe-check reviews of fd17ac82)
- **D-03 (REPLACED):** No retry for any 5xx reply to a search command. Every HTTP 5xx (500, 502, 503, 504, 520-524 and all others) is sent once, never resent, and recorded unconfirmed and watched for a download. Supersedes the 2026-11-15 D-03 single retry for 500/503 and subsumes D-02. Rationale: for a command that starts a search, an uncertain outcome is recorded unconfirmed rather than risking a duplicate by resending. 4xx (D-01) and transport rules (D-00c) are unchanged.
- **D-18 (alert counter, refines D-00b/D-16):** The cycle grade and the consecutive-failure counter are tracked separately. (a) All commands unconfirmed (none accepted, no confirmed failures): grade Partial; the failure counter neither increments nor resets. (b) Confirmed failures plus unconfirmed, none accepted: grade Partial; the existing failure counter advances, counting only failures that already qualify for the existing alert. (c) At least one confirmed accepted: the existing recovery/reset policy applies. No new unconfirmed-streak alert ("unconfirmed shouldn't escalate" never means "unconfirmed erases real failures").
- **D-19 (instance removal, keeps D-14):** When an instance is removed, its still-watched unconfirmed rows close as `unconfirmed_expired` (never "Instance removed"), keep the `unconfirmed` badge and stay excluded from statistics. Their detail reads exactly: "Watching stopped because the instance was removed; whether the search ran remains unknown." The normal expiry tooltip (D-13) is not used for them, because it implies the full watch period elapsed.
- **D-20 (downgrade):** Accepted: after a rollback to a pre-Phase-91 build, unconfirmed rows stop being watched and show a default badge; no crash or corruption. No extra documentation.
- **D-18 (REVISED, owner 2026-11-30, after the second review round):** With zero accepted commands in a cycle, the consecutive-failure counter advances only when the cycle has at least one confirmed failure OR at least one explicit HTTP 5xx reply to a search command (the app answered with a server error). Timeouts, dropped connections, malformed records and unevaluated queues alone leave the counter unchanged (neither increment nor reset), and are logged separately. 5xx replies stay `unconfirmed` in History and are never resent automatically. When the alert fires because of 5xx replies it describes repeated endpoint errors and does not claim the searches definitely failed. At least one confirmed accepted command keeps the existing recovery/reset policy. The rule for which signals count toward the alert lives in one place next to `grade_cycle` (outcome.py), whose documented contract is updated to match.
- **D-18 scope and amendment (owner 2026-11-30, third review round; refines D-18 REVISED):** The rule applies only to cycles that contain unconfirmed commands; cycles without unconfirmed commands keep their pre-Phase-91 behavior (e.g. a malformed-only or unevaluated-only cycle still grades Failed and advances the counter). In a cycle with unconfirmed commands and nothing accepted, the counter advances when there is at least one qualifying signal: a confirmed command failure, an explicit HTTP 5xx reply, or a confirmed queue configuration or data failure — a queue skipped because its configured tag was not found, a queue skipped because the *arr returned malformed data, or malformed records skipped. Mere uncertainty stays neutral: unconfirmed timeouts/dropped connections, and a queue skipped only because tags couldn't be loaded (tag fetch failed). Tests: missing tag + timeouts (advances), malformed data + timeouts (advances), timeouts alone (unchanged), couldn't-load-tags + timeouts (unchanged), and both scope paths (with and without unconfirmed commands). Removal-history retention (D-19) stays as decided.
- **D-18 corrupt tag list (owner 2026-11-30, fourth review round):** A tag-list response that was received but is corrupt (the app answered with malformed tag data) is a confirmed data failure, not uncertainty: in a cycle with unconfirmed commands and nothing accepted it advances the failure counter, with a distinct reason such as "App returned malformed tag data". Inconclusive tag-loading failures (no usable reply: transport error, timeout, HTTP error status) stay neutral. Tests cover the distinction.
- **Review stopping rule (owner 2026-11-30):** After the fourth fix round, one final BM + Codex + vibe-check round runs. In it, only substantiated runtime-behavior Warning/Critical findings reopen fixes (each verified with targeted tests, no unrestricted new loop); smaller items are recorded as accepted or backlogged. Missing verification of a material runtime risk still blocks completion.
- **D-22 (accepted-search timing, owner 2026-11-30):** Accepted searches also start their tracking window at command dispatch time, not when the History row is saved, so a grab that lands before a slow reply is credited. Regression test: grab after dispatch but before the slow reply is saved; the accepted search resolves correctly.
- **D-19 retention (owner 2026-11-30):** Removal-closed unconfirmed rows follow normal History retention (no separate allowance); their closure reason stays visible while the row remains.
- **D-21 (cleanups):** Fix in this phase: the "not delivered" log wording for an answered 5xx; the stringly-typed retry classification (use a typed value so a typo cannot fall through to a resend); the card expander calling unconfirmed rows "failure reasons" when failures and unconfirmed are mixed; the `# noqa: E501` long line in `clients/base.py` (wrap it).

### Claude's Discretion
- Mechanism for the unconfirmed state: e.g. a distinct pending outcome value while watching plus a distinct terminal value on expiry, or one value plus the existing resolution fields. Whatever is chosen must go through the shared pending-outcome predicate consolidated in Phase 90, so unconfirmed-while-watching counts as pending everywhere (tracking selection, pending-row cap, never-pruned) and expired-unconfirmed counts as finished and prunable everywhere.
- Whether watched unconfirmed rows count toward the per-instance pending-row cap (`PendingCapExceeded`); expected yes since they are pending, planner confirms. Persistence-failure handling for an unconfirmed row's history insert mirrors the accepted path.
- How the POST retry split is implemented (e.g. a separate command-send path in `clients/base.py`, or httpx's built-in connect-only transport retry per research STACK.md), and how `PoolTimeout` is classified, with evidence.
- Where the unconfirmed count lives in `CycleTally` / `LastCycleRecord` / `cycle_view` (new additive field following the `unevaluated`/`malformed` precedent), including backward-compatible reading of older stored `last_cycle` records that lack it.
- Exact log wording for D-16 and per-command log lines; exact README section placement.
- Test structure (patterns in `tests/test_clients*.py`, `tests/test_engine*.py`, `tests/test_outcome*.py`, `tests/test_tracking.py`, existing History/card template tests).

</decisions>

<specifics>
## Specific Ideas

- Owner's framing for the grab-tracking choice: "preserves useful results without treating an uncertain command as a confirmed search that found nothing."
- Owner's framing for last-successful-search: preserve "the distinction between an attempted search and confirmed success."
- Tooltip wording must not imply the command never reached the app — the owner tightened it to "couldn't confirm this search was accepted" (D-12/D-13).

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements and scope
- `.planning/REQUIREMENTS.md` — DELIV-01..07, FUT-14 (deferred confirm step), Out of Scope row on resending unconfirmed commands
- `.planning/ROADMAP.md` §"Phase 91: Search-Command Delivery Confidence" — goal and success criteria

### Research (v2.14)
- `.planning/research/SUMMARY.md` — Phase 5 (delivery) rationale, open questions 1-2 (now resolved by DELIV-04 and FUT-14)
- `.planning/research/PITFALLS.md` — Pitfalls 1-3: lost reply vs never sent, unknown inflating success/failure counters, deciding from the sanitized string
- `.planning/research/FEATURES.md` §"What comparable tools do for an ambiguous/unconfirmed outcome" — additive-tally precedent and the all-unconfirmed grading edge case
- `.planning/research/STACK.md` — httpx exception hierarchy and built-in connect-only transport retry

### Prior phase decisions that constrain this one
- `.planning/phases/90-removed-instance-pending-search-lifecycle/90-CONTEXT.md` — shared pending-outcome predicate, stats exclusion pattern for unknown-outcome rows, History badge/filter plumbing
- `.planning/backlog/MAINTENANCE.md` — "Shared pending-outcome rule" item

### Project rules
- `CLAUDE.md` — SecretStr discipline, loguru redacting sink, httpx.HTTPError + pydantic.ValidationError catch pattern
- `docs/PLANNING-FORMAT.md` — planning file format for STATE/ROADMAP updates

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `triggarr/clients/base.py` `_request_with_retry` (lines ~64-99): shared by GET and POST today; retries every `HTTPStatusError`/`TransportError` once after 2s. This is the bug site. `post()` (line ~105) is used by all three search commands: `radarr.py search_movies`, `sonarr.py search_season`, `lidarr.py search_albums`.
- `triggarr/clients/base.py` `_sanitize_exc`: collapses all timeout subtypes to "request timeout" — logging only (D-00d).
- `triggarr/search/engine.py` `_search_and_record` (~510-599): the single accepted/failed split for all three apps; where the unconfirmed branch goes. Already guarantees the command is invoked at most once at this layer.
- `triggarr/search/outcome.py` `CycleTally`, `grade_cycle`, `cycle_view`: additive buckets `unevaluated` / `malformed` are the precedent for a new `unconfirmed` count.
- `triggarr/templates/partials/cycle_grade.html`: card cycle line and detail expander (summary-label logic by reason kind).
- `triggarr/templates/partials/history_results.html` (~lines 148-160): badge color/tooltip/text per outcome; outcome filter options.

### Established Patterns
- `prioritize_batch` marks items on attempt (D-00e).
- `_finalize_cycle` stamps `last_successful_search` only when `tally.accepted >= 1` (D-15 already holds if unconfirmed is not counted as accepted).
- `_evaluate_cycle_outcome` increments the failure counter only on `GRADE_FAILED` (D-00b).
- Phase 90's shared pending-outcome predicate and its stats exclusion for `instance_removed` / Legacy rows (D-08).

### Integration Points
- Tracking (`triggarr/tracking.py`): pending-row selection and expiry resolution must route watched unconfirmed rows to `grabbed` or terminal `unconfirmed` (not `unresolved`), for Radarr/Lidarr and Sonarr paths.
- Stats queries in `triggarr/db.py` (grab rate / effectiveness) need the D-08 exclusion.
- Dashboard view model feeding `cycle_grade.html`; History route's outcome filter parsing.
- README delivery-limits note (D-17).

</code_context>

<deferred>
## Deferred Ideas

- Streak warning for repeated unconfirmed cycles (e.g. "Search commands have gone unconfirmed for 3 cycles") — owner: add later if repeated uncertainty proves too easy to miss. Backlog candidate.
- FUT-14: confirm an unconfirmed command via the app's command-status endpoint — already deferred in REQUIREMENTS.md.

</deferred>

---

*Phase: 91-search-command-delivery-confidence*
*Context gathered: 2026-11-29*
