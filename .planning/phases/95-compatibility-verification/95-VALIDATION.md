---
phase: 95
slug: compatibility-verification
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-02
---

# Phase 95 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `95-RESEARCH.md` → "Validation Architecture". The planner fills the per-task map.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (asyncio_mode=auto), pytest-playwright 0.10.0, httpx 0.28.1 |
| **Config file** | `pyproject.toml` (pytest section); `tests/e2e`, `tests/browser_boundary` and new `tests/compat` use their own conftests and are excluded from the default run by `collect_ignore` |
| **Quick run command** | `uv run pytest tests/test_ci_harness_stack.py tests/test_github_workflows.py tests/test_boundary_verdicts.py -x -q && uv run ruff check triggarr/ tests/` |
| **Full suite command** | `uv run pytest tests/ -x -q` plus the Docker-backed suites (`tests/e2e`, `tests/compat`) against `triggarr:local` with `TRIGGARR_E2E_IMAGE` and `EXPECTED_IMAGE_ID` set |
| **Estimated runtime** | quick ~30 s; full unit ~120 s; Docker-backed suites several minutes |

---

## Sampling Rate

- **After every task commit:** Run the quick run command
- **After every plan wave:** Run `uv run pytest tests/ -x -q` plus a local Docker run of the compat/e2e suites against `triggarr:local`
- **Before `/bm:verify-work`:** Full suite green and all required CI jobs green on the PR head (compat-matrix, browser-e2e, browser-boundary, image-smoke)
- **Max feedback latency:** 60 seconds (quick command)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| (filled by planner from PLAN.md tasks) | | | COMPAT-01..04 | | | | | | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_ci_harness_stack.py` — test-first extension for `extra_env` and `network_alias` in `triggarr_run_args`
- [ ] `tests/compat/` package — `conftest.py`, `proxies.py`, throwaway cert fixture, proxy runner fixtures; `arr_stub.py` request-timestamp extension
- [ ] Legacy (pre-v2.15) settings fixture generated from the v2.14.0 image, committed, gitleaks handling
- [ ] `tests/e2e/test_password_change_reset.py`, `tests/e2e/test_legacy_hash.py` — COMPAT-01 gaps
- [ ] `tests/conftest.py` `collect_ignore` covers `tests/compat`
- [ ] Workflow wiring + guard-test updates (`ci.yml`, `test_ci_gate.py`, `test_required_jobs_no_skip.py`, `test_github_workflows.py`, `release-policy.cjs`, `ci-job-consistency.cjs` + test)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live walkthrough of owner's production deployment (login/logout, cookie flags over plain HTTP on LAN, browser state-changing request, continuing scheduled cycles), after re-confirming how production is reached (D-04) | COMPAT-04 | Needs production, the owner's password and browser; runs only after the phase PR merges | Follow the repo live-check rules (allowlist-only reads, owner runs sudo gates, no secret/env/cookie values recorded); record evidence in the phase directory |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
