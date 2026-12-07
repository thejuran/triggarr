---
phase: 94
slug: auth-boundary-review-reproduce-then-fix
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-01
---

# Phase 94 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.2.0, pytest-asyncio 1.5.0 (`asyncio_mode = "auto"`), pytest-playwright 0.10.0 |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `uv run pytest tests/test_auth_middleware.py tests/test_middleware.py tests/test_auth_hashing_async.py tests/test_auth_routes.py tests/test_auth_integration.py tests/test_root_path.py tests/test_docs_accuracy.py -q -x` |
| **Full suite command** | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |
| **Three-engine browser command** (the D-06 evidence gate) | `uv run python -m tests.browser_boundary.run_engines --junitxml browser-boundary.xml` (plan 94-04; CI adds `--install-with-deps`) |
| **Browser smoke command** (iteration only, not evidence) | `uv run python -m tests.browser_boundary.run_engines --smoke` (Chromium only, under a minute) |
| **Estimated runtime** | quick checks under 60 s each; whole real-server file up to ~90 s; three-engine evidence run several minutes; full suite per CI |

---

## Sampling Rate

Three tiers. Only the first is bound by the 60-second budget; the other two are gates that run once.

| Tier | When | What runs | Budget |
|------|------|-----------|--------|
| Quick check | While working on a task and after every task commit | The task's `<automated>` command: the task's own test files, and for `tests/test_boundary_realserver.py` only the group the task touches, selected with `-k` (`subpath`, `client_addr`, `secure_flag`, `path_probe`, `slash_redirect`, `evict`; naming contract in plan 94-01). Browser work uses the Chromium-only smoke command | **60 seconds** |
| Task-end gate | Once, when a task's quick check is green and before its commit | The wider "must stay green" list named in that task's acceptance criteria (neighbouring test files, the whole real-server file where the task changes shared request handling) | not bound by the 60 s budget; typically 1 to 3 minutes |
| Plan-end gate | Once, after a plan's last task (plans 94-01 to 94-03 share a working tree and run only their own files; the full suite first runs in plan 94-05) | The full suite command; for plan 94-04 also the three-engine browser command | not bound by the 60 s budget; several minutes |

- **Before `/bm:verify-work`:** Full suite must be green
- **Max feedback latency (quick checks only):** 60 seconds. A whole-file real-server run (~90 s), the full suite and the three-engine browser run are gates, not feedback loops, and are deliberately outside this budget. Nothing is dropped to meet it: every test a task used to run in its `<automated>` command still runs before that task's commit, as its task-end gate, or at the plan-end gate.

---

## Per-Task Verification Map

Filled in from the plans' task IDs during execution. Requirement-level map (from 94-RESEARCH.md, Validation Architecture):

| Requirement | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|-------------|-----------------|-----------|-------------------|-------------|--------|
| BNDRY-01 | Verdict table complete; every "needs deployment evidence" row names a Phase 95 check | doc-consistency | `uv run pytest tests/test_boundary_verdicts.py -q` | ❌ W0 | ⬜ pending |
| BNDRY-01 | Real uvicorn server probes (h11 + httptools) | integration | `uv run pytest tests/test_boundary_realserver.py -q` | ❌ W0 | ⬜ pending |
| BNDRY-02 | `Sec-Fetch-Site: cross-site` state change → 403 in all four modes; header-less, same-origin, same-site pass | unit/integration | `uv run pytest tests/test_boundary_sec_fetch.py -q` | ❌ W0 | ⬜ pending |
| BNDRY-02 | Real engines send expected headers on cross-site form POST | browser (3 engines) | three-engine command | ❌ W0 | ⬜ pending |
| BNDRY-03 | Origin normalization: default port, case, trusted proxy accepted; look-alikes rejected | unit | `uv run pytest tests/test_middleware.py tests/test_boundary_origin.py -q` | partial | ⬜ pending |
| BNDRY-04 | Exact exempt matching, probe matrix, pinned public routes, sub-path reachability, `next` containment | unit + real server | `uv run pytest tests/test_boundary_paths.py tests/test_root_path.py -q` | partial | ⬜ pending |
| BNDRY-05 | Proxy docs; untrusted-peer warning once, rate-limited, secret-free | doc + real server | `uv run pytest tests/test_docs_accuracy.py tests/test_boundary_proxy.py -q` | partial | ⬜ pending |
| RLIM-02 | Basic 10/5min limit, 429 + Retry-After, 401 + WWW-Authenticate kept, separate counter, unlock after window; disconnect before the result keeps the unit for bodies up to 64 KiB that are not chunked, larger or chunked bodies are the owner-accepted exception (OD-4), pinned; limiter table under capacity pressure (OD-5) | async unit | `uv run pytest tests/test_basic_rate_limit.py -q` | ❌ W0 | ⬜ pending |
| RLIM-03 | Wrong username counted on both paths; non-ASCII username no 500; timing documented | unit | `uv run pytest tests/test_basic_rate_limit.py tests/test_auth_routes.py -q` | partial | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/realserver.py` — thread-hosted uvicorn helper with raw-socket requests
- [ ] New boundary test files (names per plan) for paths, origin, Sec-Fetch-Site, headers, proxy, Basic limit, verdicts
- [ ] `tests/browser_boundary/` Playwright module + conftest, the evidence runner with the D-06 fallback record, and CI job wiring
- [ ] `tests/conftest.py` autouse reset extended to the Basic limiter and warning throttles
- [ ] `playwright install firefox webkit` for local three-engine runs

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Behavior behind the real production reverse proxy | BNDRY-01, BNDRY-05 | Needs the deployed environment | Settled by the Phase 95 check named in each "needs deployment evidence" verdict row |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Quick-check latency < 60s for every task's `<automated>` command (task-end and plan-end gates are outside this budget by design)
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
