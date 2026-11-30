---
phase: 91
slug: search-command-delivery-confidence
status: draft
nyquist_compliant: false
wave_0_complete: true
created: 2026-11-29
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
| **Estimated runtime** | ~90 seconds (full suite) |

---

## Sampling Rate

- **After every task commit:** Run the quick run command for the touched layer
- **After every plan wave:** Run the full suite command
- **Before `/bm:verify-work`:** Full suite must be green
- **Max feedback latency:** 90 seconds

---

## Per-Task Verification Map

Task IDs are filled in by the planner; requirement-to-test mapping below is the contract.

| Requirement | Behavior | Test Type | Automated Command | File Exists | Status |
|-------------|----------|-----------|-------------------|-------------|--------|
| DELIV-01 | POST with ReadTimeout/WriteTimeout/ReadError/WriteError/RemoteProtocolError/502/504 sent exactly once, raises `CommandDeliveryUnconfirmed`; 4xx no retry; other 5xx retry once | unit | `uv run pytest tests/test_clients.py -k "post" -x` | extend | ⬜ pending |
| DELIV-02 | ConnectError/ConnectTimeout/PoolTimeout POST retried once; GET retry unchanged; classification exhaustive | unit | `uv run pytest tests/test_clients.py -k "retry or classif" -x` | extend | ⬜ pending |
| DELIV-03 | Engine records unconfirmed (tally + History row) for Radarr/Sonarr/Lidarr; tracking → grabbed/partial or `unconfirmed_expired`, never `unresolved`; DB pending predicate, cap, prune, stats, filter; History badge/tooltips/filter/rail | unit/integration/web | `uv run pytest tests/test_search.py tests/test_tracking.py tests/test_db.py tests/test_web.py tests/test_activity_rail.py -k unconfirmed -x` | extend | ⬜ pending |
| DELIV-04 | All-unconfirmed and mixed cycles grade Partial, never Failed; failure counter unchanged; `last_successful_search` only on ≥1 accepted; `connected` untouched | unit/integration | `uv run pytest tests/test_outcome.py tests/test_scheduler.py tests/test_search.py -k unconfirmed -x` | extend | ⬜ pending |
| DELIV-05 | Card line appends `, N unconfirmed` only when > 0; reason rows; summary label not "failure"; legacy records render unchanged | unit/web | `uv run pytest tests/test_outcome.py tests/test_app_cards.py -k unconfirmed -x` | extend | ⬜ pending |
| DELIV-06 | Unconfirmed item not re-searched ahead of never-tried items | integration | `uv run pytest tests/test_search.py -k unconfirmed_attempted -x` | extend | ⬜ pending |
| DELIV-07 | README states duplicate unlikely-not-impossible, may-or-may-not-have-run, no resend + keeps watching | docs | `uv run pytest tests/test_docs_accuracy.py -k delivery -x` | extend | ⬜ pending |
| D-16 | One WARNING per affected cycle with count; no URL/API key in sink output | integration | `uv run pytest tests/test_search.py tests/test_logging.py -k unconfirmed -x` | extend | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing infrastructure covers all phase requirements (pytest, `httpx.MockTransport`, AsyncMock client patterns, `_last_cycle_record` helper). Per D-00a and `tdd_mode`, each regression test is written first and confirmed failing on the unfixed code.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Amber `unconfirmed` badge and card line render legibly in the dark UI | DELIV-03, DELIV-05 | Visual check | Seed a cycle record and History rows with `unconfirmed`/`unconfirmed_expired`, load Dashboard and History |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 90s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
