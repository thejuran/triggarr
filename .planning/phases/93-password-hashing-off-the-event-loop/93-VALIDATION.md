---
phase: 93
slug: password-hashing-off-the-event-loop
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-11-30
---

# Phase 93 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9 + pytest-asyncio (`asyncio_mode = "auto"`); httpx `ASGITransport` for single-loop concurrency tests |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_helpers.py tests/test_auth_routes.py -x -q` |
| **Full suite command** | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |
| **Estimated runtime** | ~90 seconds (full suite) |

---

## Sampling Rate

- **While iterating on a task (feedback):** Run that task's `<automated>` command. Every task's feedback command is focused and targets under 30 seconds.
- **After every task commit:** Run the quick run command
- **After every plan wave (gate):** Run the full suite command (about 90 seconds). Plans label this "Plan-end gate" or "Phase gate"; it is run once per plan, not per edit.
- **Red-evidence gate (plan 93-03):** the complete red run of `TestRequestPathOffload` takes about 50 seconds (sixteen tests, each failing by its 3-second gate timeout). It is run once before the test commit and once for the evidence file; iteration uses one representative RED test plus the pins.
- **Before `/bm:verify-work`:** Full suite must be green; red-run evidence of the new tests recorded (D-07)
- **Max feedback latency:** 30 seconds for task feedback; 90 seconds for gates

---

## Per-Task Verification Map

Filled in from the PLAN.md task IDs once plans exist. Requirement → test mapping (from 93-RESEARCH.md § Validation Architecture):

| Requirement | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|-------------|-----------------|-----------|-------------------|-------------|--------|
| HASH-01 | `/health` and scheduled-search heartbeat keep progressing while a password is checked/hashed on login, setup, change, reset, Basic auth | async integration | `uv run pytest tests/test_auth_hashing_async.py -k responsiveness -x` | ❌ W0 | ⬜ pending |
| HASH-02 | Pre-change `$2b$12$` hashes verify; new hashes same prefix/cost; >72-byte behavior unchanged on every path; wrong passwords rejected; change/reset lock protection kept; existing suite unmodified | unit + existing | `uv run pytest tests/test_auth_helpers.py tests/test_auth_routes.py tests/test_auth_middleware.py tests/test_auth_integration.py tests/test_reset.py -x -q` | ✅ existing + ❌ W0 | ⬜ pending |
| HASH-03 | At most 2 concurrent checks (1 on single-core); extras queue, not rejected; cancelled request keeps slot until its hash finishes, then releases; capacity restored after burst with disconnects | async unit | `uv run pytest tests/test_auth_hashing_async.py -k "cap or cancel" -x` | ❌ W0 | ⬜ pending |
| RLIM-01 | 25–30 concurrent wrong passwords from one address → ≤10 checks, rest get the existing 429; a cancelled request counts as failure; a client that disconnects during a correct-password check while the request keeps running also counts as failure and gets no session (tested with a raw ASGI `http.disconnect`, no task cancellation); 9F→S→F not refused; existing rate-limit unit tests pass | async integration + unit | `uv run pytest tests/test_auth_hashing_async.py tests/test_auth_routes.py -k "rate or reserv or burst or disconnect" -x` | ❌ W0 + ✅ existing | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_auth_hashing_async.py` — new tests for HASH-01, HASH-03, RLIM-01 (committed alone first; failing run recorded as red evidence)
- [ ] `_reset_rate_limiter` clears any new limiter/reservation state (conftest already calls it)
- [ ] `anyio` declared as a direct dependency in `pyproject.toml` (lock already pins 4.15.1)

---

## Manual-Only Verifications

All phase behaviors have automated verification.

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 90s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
