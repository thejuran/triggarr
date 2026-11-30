---
phase: 91
slug: search-command-delivery-confidence
status: verified
threats_open: 0
asvs_level: 1
created: 2026-11-30
---

# Phase 91 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.
> Register authored at plan time (91-01..07-PLAN.md `<threat_model>`), with dispositions
> updated where the owner's review-round decisions in `91-CONTEXT.md` (D-03 REPLACED, D-18)
> supersede the plans. Verified against commit `c5f8a8c3`.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| state.json on disk -> cycle_view | Persisted cycle record read back from a user-writable file and rendered on the dashboard | Counts and reason strings (untrusted) |
| History filter query string -> SQL | The `outcome` filter value comes from the browser | Filter value (untrusted) |
| module constants -> SQL text | Outcome names interpolated into SQL fragments | Constants only |
| *arr history API -> tracking | Grab events come from the remote app | Grab events (untrusted) |
| search_history row -> tracking | Stored outcome string drives the resolution rule | Outcome string |
| exception object -> log sink and History detail | httpx exceptions can carry the request URL, and in some deployments credentials in the URL | URL, possibly userinfo (sensitive) |
| engine -> scheduler alerting | The grade decides whether the consecutive-failure alert advances | Grade / counters |
| Triggarr -> *arr app (possibly via reverse proxy) | A command POST has side effects; replies and failures are untrusted and ambiguous | Search command, API key header (secret) |
| search_history / state.json -> HTML | Stored strings rendered into pages | Item names, detail, reasons (untrusted) |
| browser query string -> filter chips | `outcome` echoed into chip URLs | Filter value (untrusted) |
| documentation -> user expectations | Overstating delivery guarantees would mislead operators | Docs |

---

## Threat Register

| Threat ID | Category | Component | Disposition | Mitigation | Status |
|-----------|----------|-----------|-------------|------------|--------|
| T-91-01 | Tampering | `cycle_view` reading `unconfirmed` / `unconfirmed_reasons` | mitigate | `as_count` (outcome.py:172-173, :419); isinstance guards per entry and `_truncate` (outcome.py:450-459); tests `test_cycle_view_tampered_unconfirmed_count`, `test_cycle_view_tampered_unconfirmed_reasons`, `test_cycle_view_unconfirmed_reason_truncated` (the planned single test was split into these) | closed |
| T-91-02 | Information disclosure | reason strings stored in the record | mitigate | `record_unconfirmed` (outcome.py:242) has one caller (engine.py:603), which passes `unc.reason`, produced by `_sanitize_exc` (base.py:185, :201) | closed |
| T-91-03 | Denial of service (alert suppression) | unconfirmed cycles and the failure alert | partial mitigation (was accept) | Superseded by D-18: `cycle_alert_verdict` (outcome.py:144, called from scheduler.py:408) advances the counter on confirmed failures, explicit 5xx or confirmed queue config/data failures, even when commands are unconfirmed; all-unconfirmed cycles alone still leave it unchanged (residual accepted, see AR-01) | closed |
| T-91-04 | Tampering (SQL injection) | `get_search_history` outcome filter | mitigate | `?` placeholders only; only the constant `OUTCOME_UNCONFIRMED_EXPIRED` is appended (db.py:1133-1142) | closed |
| T-91-05 | Tampering | `_UNCONFIRMED_OUTCOMES_SQL` interpolation | mitigate | Built from module constants (db.py:830), same construction as `_PENDING_OUTCOMES_SQL` (db.py:838) | closed |
| T-91-06 | Denial of service | unbounded pending unconfirmed rows | mitigate | Cap guard `if outcome in PENDING_OUTCOMES` (db.py:940); test `test_unconfirmed_insert_rejected_when_pending_cap_reached` | closed |
| T-91-07 | Repudiation / Tampering | Sonarr grab ownership for unconfirmed rows | mitigate | Effective-current rewrite to "searched" (tracking.py:846-847); test `test_sonarr_unconfirmed_partial_keeps_grab_ownership` | closed |
| T-91-08 | Tampering (stat inflation) | double credit on re-check | mitigate | `unconfirmed_expired` not in `PENDING_OUTCOMES` (db.py:828), terminal in tracking.py:860-865; test `test_unconfirmed_expired_row_not_reprocessed` | closed |
| T-91-09 | Information disclosure | detail text and log line | accept | Fixed detail string; summary log integers only (engine.py:695-700) — see AR-02 | closed |
| T-91-10 | Information disclosure | per-item/per-cycle warnings, History `detail` | mitigate | Only `unc.reason` logged/stored (engine.py:605-609, :616); no `str(exc)` / `logger.exception`; test `test_unconfirmed_cycle_logs_contain_no_secret_or_url` | closed |
| T-91-11 | Denial of service | cycle aborted by unhandled `CommandDeliveryUnconfirmed` | mitigate | Dedicated `except` ahead of generic (engine.py:602) in shared `_search_and_record` used by Radarr/Sonarr/Lidarr; test `test_run_radarr_cycle_unconfirmed_command_cycle_continues` | closed |
| T-91-12 | Denial of service | unbounded pending rows | mitigate | `PendingCapExceeded` caught and recorded as persistence failure (engine.py:550); test `test_unconfirmed_row_pending_cap_exceeded_counts_persistence_failure` | closed |
| T-91-13 | Repudiation (missed alert) | repeated unconfirmed cycles never escalate | accept | Owner decision D-16 — see AR-03 | closed |
| T-91-14 | Tampering (duplicate side effect) | `ArrClient.post` retry | mitigate | `_NEVER_SENT` allowlist (base.py:61) is the only retrying path; default classification UNCONFIRMED (base.py:78-91); tests `test_classify_command_error_covers_every_httpx_error_class`, `test_post_unknown_classification_is_never_resent` | closed |
| T-91-15 | Tampering (duplicate side effect) | retry after HTTP 500/503 | eliminated (was accept) | D-03 (REPLACED): no 5xx reply is resent; every 5xx recorded unconfirmed | closed |
| T-91-16 | Information disclosure | `CommandDeliveryUnconfirmed`, debug/warning logs | mitigate | `raise ... from None` (base.py:185-186, :201-202); sanitized log text (base.py:191, :207); API key via `SecretStr.get_secret_value()` at client init only; tests `test_post_unconfirmed_exception_has_no_cause_or_context_leak`, `test_post_logs_contain_no_secret_or_url` | closed |
| T-91-17 | Denial of service | retry storms | mitigate | At most two requests, fixed 2s wait, second only after NEVER_SENT; test `test_post_never_makes_a_third_request` | closed |
| T-91-18 | Tampering (XSS) | History tooltip / card reason rows | mitigate | Autoescape on; `title="{{ entry.detail \| e }}"` (history_results.html:145, :161; activity_rail.html:92); no `\| safe` added vs main; test `test_history_unconfirmed_detail_tooltip_is_escaped` | closed |
| T-91-19 | Tampering (XSS) | filter chip URLs | mitigate | `\| urlencode` on every query value (history_results.html:16, 41, 65, 88, 179); new chip value is a template literal (:82) | closed |
| T-91-20 | Information disclosure | tooltips and card wording | accept | Fixed text; the one dynamic tooltip is escaped (T-91-18) — see AR-04 | closed |
| T-91-21 | Information disclosure | logs and History end to end | mitigate | Test `test_no_secret_or_url_in_logs_or_history_end_to_end` (real `SecretStr`, URL-bearing exception) | closed |
| T-91-22 | Tampering (duplicate side effect) | resend regression | mitigate | Tests `test_read_timeout_command_sent_once_and_recorded_unconfirmed`, `test_5xx_command_sent_once_and_recorded_unconfirmed` (all three apps) | closed |
| T-91-23 | Repudiation | documentation overclaiming | mitigate | tests/test_docs_accuracy.py:116 requires "unlikely, not impossible", :121 forbids "exactly once" / "guaranteed delivery" / "never duplicated"; README.md:63 | closed |
| T-91-24 | Tampering (duplicate side effect) | retry after non-gateway 5xx incl. CDN 520-524 | eliminated (was accept) | D-03 (REPLACED): every 5xx sent once and recorded unconfirmed; test `test_5xx_command_sent_once_and_recorded_unconfirmed` | closed |
| T-91-SC | Tampering | package installs | accept | No dependency change (`git diff main...HEAD -- pyproject.toml uv.lock` empty) — see AR-05 | closed |

*Status: open · closed*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-01 | T-91-03 (residual) | A cycle whose commands are all unconfirmed (timeouts, dropped connections, inconclusive tag load) leaves the failure counter unchanged; confirmed failures still advance it (D-18). Documented README.md:62 | Owner (D-00b, D-16, D-18) | 2026-11-30 |
| AR-02 | T-91-09 | Detail is a fixed string; summary log carries integers only | Owner (plan 91-03) | 2026-11-30 |
| AR-03 | T-91-13 | Repeated unconfirmed cycles do not escalate; each cycle logs a warning and the card shows the count; streak warning is a deferred idea | Owner (D-16) | 2026-11-30 |
| AR-04 | T-91-20 | Tooltip and card wording is fixed owner-approved text; reasons are sanitized upstream | Owner (plan 91-06) | 2026-11-30 |
| AR-05 | T-91-SC | No package installed or changed in this phase | Owner (D-00a) | 2026-11-30 |
| AR-06 | known limit (D-00c) | A connection failure is classified "never sent" and resent once; if that classification were wrong the app could run the search twice. Documented as "unlikely, not impossible" (README.md:63) | Owner (D-00c, D-17) | 2026-11-30 |

*Accepted risks do not resurface in future audit runs.*

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-11-30 | 24 | 24 | 0 | bm-security-auditor (sonnet), commit c5f8a8c3; 361 keyword-selected tests passed |

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-11-30
