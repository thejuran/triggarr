---
phase: 92
slug: built-image-recovery-demonstration
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-11-30
---

# Phase 92 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest + pytest-asyncio (asyncio_mode=auto) |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` |
| **Full suite command** | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |
| **Built-image run (Docker)** | `docker build -t triggarr:local . && docker image inspect triggarr:local --format '{{.Id}}' > "$TMPDIR/id.txt" && uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file "$TMPDIR/id.txt"` |
| **Estimated runtime** | ~30 seconds (unit); ~2-3 minutes (built-image run) |

---

## Sampling Rate

- **After every task commit:** Run the quick run command and `uv run ruff check tests/`
- **After every plan wave:** Run the full suite command; run the built-image command once whenever step bodies change
- **Before `/bm:verify-work`:** Full suite green, one local built-image run green, both pre-fix demonstrations recorded
- **Max feedback latency:** 60 seconds (unit); built-image run is a wave-level sample

---

## Per-Task Verification Map

Filled in by the planner/executor; requirement-level map:

| Req | Behavior | Test Type | Automated Command | File Exists | Status |
|-----|----------|-----------|-------------------|-------------|--------|
| SMOKE-01 | `_run` calls the state-recovery step; failure → exit 1 | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | ❌ W0 | ⬜ pending |
| SMOKE-01 | warning/crash matchers, health-or-exit wait, seeding helpers | unit | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py -x -q` | ❌ W0 | ⬜ pending |
| SMOKE-01 | real image recovers from `[]`, `42`, `null` | integration (Docker) | built-image run | CI `image-smoke` | ⬜ pending |
| SMOKE-02 | `_run` calls the backup step; failure → exit 1 | unit | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | ❌ W0 | ⬜ pending |
| SMOKE-02 | expected-final-set computation, backup name matching | unit | same file | ❌ W0 | ⬜ pending |
| SMOKE-02 | 6 failed attempts → 4 backups, original checksum unchanged and equal to pre-upgrade source | integration (Docker) | built-image run | CI `image-smoke` | ⬜ pending |
| SMOKE-03 | fails without Phase 87 fix | recorded local demo | Recipe 6 in `docs/ci-negative-demonstrations.md` | ❌ | ⬜ pending |
| SMOKE-03 | fails without Phase 88 fix | recorded local demo | Recipe 7 in `docs/ci-negative-demonstrations.md` | ❌ | ⬜ pending |
| D-08 | failure propagates to non-zero exit | unit + recorded local run | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | ❌ W0 | ⬜ pending |
| Guard (unchanged) | `CI ready` requires `image-smoke` | existing | `uv run pytest tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_github_workflows.py -x -q` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_image_smoke_recovery.py` — wiring, propagation, matcher and helper tests
- [ ] `tests/harness/fixtures/` staging script for the v9 + blocker database
- [ ] `tests/harness/stack.py` additions — helper-run, health-or-exit wait, volume seed/read helpers

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Pre-fix images fail the recovery checks for the expected defect | SMOKE-03 | One-time recorded demonstration by decision D-03; pre-fix code is never kept in the permanent harness | Follow Recipes 6 and 7; record revisions, patch, image IDs, commands, exit codes, logs in the phase folder |
| `.github/**` and guard tests unchanged | D-05 | Diff inspection | `git diff --stat main...HEAD -- .github tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` is empty |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
