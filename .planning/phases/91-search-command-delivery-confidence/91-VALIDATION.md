---
phase: 91
slug: search-command-delivery-confidence
status: validated
nyquist_compliant: true
wave_0_complete: true
created: 2026-11-29
audited: 2026-11-30
---

# Phase 91 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `91-RESEARCH.md` § Validation Architecture.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9 + pytest-asyncio (`asyncio_mode = "auto"`) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `uv run pytest tests/test_clients.py tests/test_outcome.py tests/test_tracking.py -x -q` |
| **Full suite command** | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |
| **Task-level runtime** | Under 30 seconds per task `<automated>` command. Measured 2026-11-29 on the pre-phase tree, running each command's files whole: slowest about 13 seconds (`tests/test_web.py tests/test_activity_rail.py`; `tests/test_search.py tests/test_scheduler.py`) |
| **Full suite runtime** | ~90 seconds; wave gate only, never part of a task-level verify |

---

## Sampling Rate

- **After every task commit:** Run that task's focused `<automated>` command (the touched layer's test files only; under 30 seconds)
- **After every plan wave:** Run the full suite command (each plan's `<verification>` plan-end gate; plans run one per wave, so plan end is wave end)
- **Before `/bm:verify-work`:** Full suite must be green
- **Max task-level feedback latency:** 30 seconds
- **Wave gate latency:** ~90 seconds (full suite plus ruff), once per wave

---

## Per-Task Verification Map

Requirement-to-test mapping below is the contract. Task IDs (plan-task) that deliver each row:

| Requirement | Tasks |
|-------------|-------|
| DELIV-01 | 91-05-T1, 91-05-T2, 91-07-T1 |
| DELIV-02 | 91-05-T1, 91-05-T2, 91-07-T1 |
| DELIV-03 | 91-01-T1, 91-02-T1, 91-02-T2, 91-03-T1, 91-03-T2, 91-04-T1, 91-06-T2, 91-07-T1 |
| DELIV-04 | 91-01-T1, 91-04-T2 |
| DELIV-05 | 91-01-T2, 91-06-T1 |
| DELIV-06 | 91-04-T3 |
| DELIV-07 | 91-07-T2 |
| D-16 | 91-04-T2, 91-05-T2 (log hygiene), 91-07-T1 (end to end) |

Every task has a focused automated verify command (no task-level command runs the full suite); the one manual check (visual legibility) is carried as a human-check on 91-06-T2. Additional end-to-end file not in the original map: `tests/test_delivery_client_path.py` (91-07-T1).

| Requirement | Behavior | Test Type | Automated Command | File Exists | Status |
|-------------|----------|-----------|-------------------|-------------|--------|
| DELIV-01 | POST with ReadTimeout/WriteTimeout/ReadError/WriteError/RemoteProtocolError/502/504 sent exactly once, raises `CommandDeliveryUnconfirmed`; 4xx no retry; every other 5xx (incl. 500/503, 520-524) also sent once and unconfirmed per D-03 (REPLACED) | unit | `uv run pytest tests/test_clients.py -k "post" -x` | ✅ | ✅ green |
| DELIV-02 | ConnectError/ConnectTimeout/PoolTimeout POST retried once; GET retry unchanged; classification exhaustive | unit | `uv run pytest tests/test_clients.py -k "retry or classif" -x` | ✅ | ✅ green |
| DELIV-03 | Engine records unconfirmed (tally + History row) for Radarr/Sonarr/Lidarr; tracking → grabbed/partial or `unconfirmed_expired`, never `unresolved`; DB pending predicate, cap, prune, stats, filter; History badge/tooltips/filter/rail | unit/integration/web | `uv run pytest tests/test_search.py tests/test_tracking.py tests/test_db.py tests/test_web.py tests/test_activity_rail.py -k unconfirmed -x` | ✅ | ✅ green |
| DELIV-04 | All-unconfirmed and mixed cycles grade Partial, never Failed; failure counter per D-18 (all-unconfirmed: unchanged; confirmed failures/explicit 5xx/confirmed queue problems: advances; `outcome.cycle_alert_verdict`); `last_successful_search` only on ≥1 accepted; `connected` untouched | unit/integration | `uv run pytest tests/test_outcome.py tests/test_scheduler.py tests/test_search.py -k unconfirmed -x` | ✅ | ✅ green |
| DELIV-05 | Card line appends `, N unconfirmed` only when > 0; reason rows; summary label not "failure"; legacy records render unchanged | unit/web | `uv run pytest tests/test_outcome.py tests/test_app_cards.py -k unconfirmed -x` | ✅ | ✅ green |
| DELIV-06 | Unconfirmed item not re-searched ahead of never-tried items | integration | `uv run pytest tests/test_search.py -k unconfirmed_attempted -x` | ✅ | ✅ green |
| DELIV-07 | README states duplicate unlikely-not-impossible, may-or-may-not-have-run, no resend + keeps watching | docs | `uv run pytest tests/test_docs_accuracy.py -k delivery -x` | ✅ | ✅ green |
| D-16 | One WARNING per affected cycle with count; no URL/API key in sink output | integration | `uv run pytest tests/test_search.py tests/test_logging.py -k unconfirmed -x` | ✅ | ✅ green |
| D-18 | Alert counter: timeouts-only cycles leave it unchanged; missing tag/tag-fetch failure combined with timeouts handled per rule | unit/integration | `uv run pytest tests/test_outcome.py tests/test_scheduler.py -k "cycle_alert_verdict or timeouts" -x` | ✅ | ✅ green |
| D-19 | Instance removal closes watched unconfirmed rows as `unconfirmed_expired` with the fixed detail text | unit | `uv run pytest tests/test_db.py -k "removed and unconfirmed" -x` | ✅ | ✅ green |
| E2E | Real Radarr/Sonarr/Lidarr client path: read timeout and 5xx sent once and recorded unconfirmed; no secret/URL in logs or History | integration | `uv run pytest tests/test_delivery_client_path.py -x` | ✅ | ✅ green |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing infrastructure covers all phase requirements (pytest, `httpx.MockTransport`, AsyncMock client patterns, `_last_cycle_record` helper). Per D-00a and `tdd_mode`, each regression test for behavior a task changes is written first and confirmed failing on the unfixed code. Tests that pin behavior a task leaves unchanged are tagged PASS pin in the plans (including individual parametrized cases); they are expected to pass before and after the change.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Amber `unconfirmed` badge and card line render legibly in the dark UI | DELIV-03, DELIV-05 | Visual check | Seed a cycle record and History rows with `unconfirmed`/`unconfirmed_expired`, load Dashboard and History |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Task-level feedback latency < 30s; full suite runs as the wave gate only (measured 134s on 2026-11-30, above the ~90s estimate)
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** validated 2026-11-30

---

## Validation Audit 2026-11-30

Audited at commit `ba27003c` (code unchanged since `c5f8a8c3`). Every requirement command above was run and passed; rows for DELIV-01 and DELIV-04 were reworded to the owner's review-round decisions (D-03 REPLACED, D-18) that supersede the plans, and D-18, D-19 and end-to-end rows were added. The visual legibility check stays manual-only (passed in 91-UAT.md). Full suite: 3968 passed, 1 skipped; `ruff check` clean.

| Metric | Count |
|--------|-------|
| Gaps found | 0 |
| Resolved | 0 |
| Escalated | 0 |
