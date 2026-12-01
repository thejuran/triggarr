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
| **Three-engine browser command** | `TRIGGARR_BROWSER_BOUNDARY=1 uv run pytest tests/browser_boundary -q -p no:cacheprovider --browser chromium --browser firefox --browser webkit` (names per plan) |
| **Estimated runtime** | ~40 s quick, full suite per CI |

---

## Sampling Rate

- **After every task commit:** Run the quick run command (or the new test file for that task)
- **After every plan wave:** Run the full suite command
- **Before `/bm:verify-work`:** Full suite must be green
- **Max feedback latency:** ~60 seconds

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
| RLIM-02 | Basic 10/5min limit, 429 + Retry-After, 401 + WWW-Authenticate kept, separate counter, unlock after window | async unit | `uv run pytest tests/test_basic_rate_limit.py -q` | ❌ W0 | ⬜ pending |
| RLIM-03 | Wrong username counted on both paths; non-ASCII username no 500; timing documented | unit | `uv run pytest tests/test_basic_rate_limit.py tests/test_auth_routes.py -q` | partial | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/realserver.py` — thread-hosted uvicorn helper with raw-socket requests
- [ ] New boundary test files (names per plan) for paths, origin, Sec-Fetch-Site, headers, proxy, Basic limit, verdicts
- [ ] `tests/browser_boundary/` Playwright module + conftest and CI job wiring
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
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
