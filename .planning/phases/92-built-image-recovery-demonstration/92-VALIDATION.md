---
phase: 92
slug: built-image-recovery-demonstration
status: validated
nyquist_compliant: true
wave_0_complete: true
created: 2026-11-30
audited: 2026-12-01
---

# Phase 92 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest + pytest-asyncio (asyncio_mode=auto) |
| **Config file** | `pyproject.toml` |
| **Quick run command (Wave 1)** | `uv run pytest tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` (`tests/test_image_smoke_recovery.py` does not exist yet) |
| **Quick run command (Wave 2 onward)** | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` |
| **Full suite command** | `uv run pytest tests/ -x -q && uv run ruff check triggarr/ tests/` |
| **Built-image run (Docker)** | `SCRATCH="$(mktemp -d "<session scratchpad>/92-smoke-XXXXXX")" && docker build -t triggarr:local . && docker image inspect triggarr:local --format '{{.Id}}' > "$SCRATCH/id.txt" && uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file "$SCRATCH/id.txt"` |
| **Estimated runtime** | ~30 seconds (unit); ~2-3 minutes (built-image run) |

`<session scratchpad>` is the scratchpad directory the executor's environment states. Local image ID files, throwaway scripts and temporary build contexts go in a unique child of it, never in `/tmp`, `$TMPDIR` or a bare `mktemp -d` directory, and never under a fixed shared name. Recorded commands write that directory as `<scratch>` (the real path contains the local user name).

---

## Sampling Rate

- **RED evidence (after each `test(...)` commit):** Run only the task's targeted selector named in its plan. Failures are expected and recorded per test; a test marked PASS pin (a guard on behavior that already exists) is recorded as passing. A RED run is evidence, never a gate
- **GREEN gate (after each `feat(...)` commit):** Run that task's command from the Per-Task Verification Map and `uv run ruff check tests/`. Every such command names only test files that exist at that wave: Wave 1 uses `tests/test_ci_harness_stack.py` and `tests/test_ci_harness.py`; `tests/test_image_smoke_recovery.py` is created by 92-02-T1 and is used from Wave 2 onward
- **At the end of every plan (one plan per wave):** Run the full suite command; plans 92-02 and 92-03 also run the built-image command once, after their step is wired into the entry point
- **Before `/bm:verify-work`:** Full suite green, one local built-image run green, both pre-fix demonstrations recorded
- **Max feedback latency:** 60 seconds (unit); built-image run is a wave-level sample

---

## Per-Task Verification Map

| Task | Plan | Wave | Req | Decisions | Behavior | Test Type | Automated Command | File Exists | Status |
|------|------|------|-----|-----------|----------|-----------|-------------------|-------------|--------|
| 92-01-T1 | 01 | 1 | SMOKE-01, SMOKE-02 | D-07, D-09 | port-less start, named seeding, volume helper argv | unit (no Docker) | `uv run pytest tests/test_ci_harness_stack.py -x -q` | ✅ (extended) | ✅ green |
| 92-01-T2 | 01 | 1 | SMOKE-01, SMOKE-02 | D-02, D-07, D-14, D-15 | health-or-exit wait, exited-volume list and hash | unit (no Docker) | `uv run pytest tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` | ✅ (extended) | ✅ green |
| 92-02-T1 | 02 | 2 | SMOKE-01 | D-06, D-07, D-09, D-10 | warning and crash matchers; state recovery step on scripted Docker doubles | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | ✅ | ✅ green |
| 92-02-T2 | 02 | 2 | SMOKE-01 | D-05, D-06, D-08 | `_run` calls the state recovery step before log hygiene; failure → exit 1 | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` | ✅ | ✅ green |
| 92-02-T2 | 02 | 2 | SMOKE-01 | D-09, D-10 | real image recovers from `[]`, `42`, `null` | integration (Docker) | built-image run | CI `image-smoke` | ✅ green |
| 92-03-T1 | 03 | 3 | SMOKE-02 | D-11, D-13, D-14 | backup-name matching, expected final set, blocker matcher, staging script | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | ✅ | ✅ green |
| 92-03-T2 | 03 | 3 | SMOKE-02 | D-05, D-06, D-07, D-08, D-12 – D-16 | failed-upgrade step on scripted listings; `_run` calls it; failure in either check → exit 1 | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` | ✅ | ✅ green |
| 92-03-T2 | 03 | 3 | SMOKE-02 | D-11 – D-15 | 6 failed attempts → 4 backups, original checksum unchanged and equal to pre-upgrade source | integration (Docker) | built-image run | CI `image-smoke` | ✅ green |
| 92-04-T1 | 04 | 4 | SMOKE-03 | D-01, D-02, D-08 | fails without Phase 87 fix (all three values); fails without Phase 88 fix; fixed image passes | recorded local demo | Task 1 verify command in 92-04-PLAN.md (checks the captured logs, patches and image cleanup) | ✅ (92-DEMONSTRATIONS.md, logs/) | ✅ green |
| 92-04-T2 | 04 | 4 | SMOKE-03 | D-03, D-04, D-08 | Recipes 6 and 7 and the durable record exist and link up | docs check | Task 2 verify command in 92-04-PLAN.md | ✅ (Recipes 6, 7) | ✅ green |
| Guard (unchanged) | all | all | — | D-05 | `CI ready` requires `image-smoke`; guard files untouched | existing | `uv run pytest tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_github_workflows.py -x -q` and `git diff --stat 3dd55a70 -- .github triggarr tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` (empty) | ✅ | ✅ green |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [x] `tests/test_image_smoke_recovery.py` — wiring, propagation, matcher and helper tests
- [x] `tests/harness/fixtures/` staging script for the v9 + blocker database
- [x] `tests/harness/stack.py` additions — helper-run, health-or-exit wait, volume seed/read helpers

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Pre-fix images fail the recovery checks for the expected defect | SMOKE-03 | One-time recorded demonstration by decision D-03; pre-fix code is never kept in the permanent harness | Follow Recipes 6 and 7; record revisions, patch, image IDs, commands, exit codes, logs in the phase folder |
| `.github/**` and guard tests unchanged | D-05 | Diff inspection | `git diff --stat 3dd55a70 -- .github triggarr tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` is empty (`3dd55a70` is this phase's start commit; the branch also carries the unmerged Phase 91 head, so a comparison against `main` would include Phase 91's changes) |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 60s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** validated 2026-12-01 (`/bm:validate-phase 92`, audit below)

---

## Validation Audit 2026-12-01

Audited after PR #69 merged (`origin/main` `98bed220`; the local branch's `triggarr/`, `tests/` and `.github/` trees are identical to it).

| Metric | Count |
|--------|-------|
| Gaps found | 0 |
| Resolved | 0 |
| Escalated | 0 |

Evidence:
- `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_github_workflows.py -q`: 352 passed.
- Guard: `git diff --stat 3dd55a70 -- .github triggarr tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` is empty.
- Built-image rows: `main` CI run 46552783129 on `98bed220`, `image-smoke` green; log shows `value list/number/null recovered`, six `step G: attempt N exit 3 new backup` lines, `SMOKE PASSED`. Also PR #69 runs 46538894981 (`7126aba1`) and 46549284344 (`7ac9054b`).
- SMOKE-03 rows stay manual-only by decision D-03 (one-time recorded demonstration; pre-fix code is never kept in the harness). Record: `92-DEMONSTRATIONS.md` with `logs/`, Recipes 6 and 7 in `docs/ci-negative-demonstrations.md`. Not re-run in this audit.
- The 92-04 Task 1/2 verify commands were not re-run in this audit; their outputs are present.

