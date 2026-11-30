---
phase: 92-built-image-recovery-demonstration
plan: 04
subsystem: testing
tags: [ci-harness, docker, image-smoke, negative-demonstration, recovery]
requires: ["92-02", "92-03"]
provides:
  - "Recorded local demonstrations that each recovery check fails on an image lacking its fix"
  - "Recipes 6 and 7 in docs/ci-negative-demonstrations.md"
affects: []
tech-stack:
  added: []
  patterns: ["throwaway image = FROM fixed image + one COPY, proven by a checksum diff of /app"]
key-files:
  created:
    - .planning/phases/92-built-image-recovery-demonstration/92-DEMONSTRATIONS.md
    - .planning/phases/92-built-image-recovery-demonstration/prefix-87-state.patch
    - .planning/phases/92-built-image-recovery-demonstration/prefix-88-db.patch
    - .planning/phases/92-built-image-recovery-demonstration/logs/
  modified:
    - docs/ci-negative-demonstrations.md
    - .planning/phases/92-built-image-recovery-demonstration/92-VALIDATION.md
key-decisions:
  - "Evidence is described as verified CI wiring and local failure propagation; no GitHub rejection is claimed (D-08)"
requirements-completed: []
duration: 40min
completed: 2026-11-30
---

# Phase 92 Plan 04: Pre-fix demonstrations Summary

Three local runs of the unchanged image-smoke driver show that each recovery check passes on the real build and fails, for the expected reason, on a build lacking exactly its fix. This is verified CI wiring and local failure propagation; nothing was pushed and no GitHub rejection was observed.

## Results (observed)

| Image | Image ID | Driver exit code | Result |
|-------|----------|------------------|--------|
| fixed (control) | `sha256:b2d7c07519edc33b6e9722683465804dca82529e0f530397d7e1293660171419` | 0 | `SMOKE PASSED` |
| prefix-87 (Phase 87 guard removed from `state.py`) | `sha256:4fe311b307fb4ff92ce5ffa74fb0a24d6147aa1a5ccc17f5296acb5e75b8f26c` | 1 | `SMOKE FAILED [state-recovery-crash]`, `AttributeError`, container exit 3, steps A-D passed first |
| prefix-88 (pruning disabled in `db.py`) | `sha256:3d825667bd2e9be7cf4d2dc00b1138661fb574888ded50047df8e100e0f59338` | 1 | `SMOKE FAILED [upgrade-backup-cap]`, expected 4 found 6, step F and all six attempts passed first |

- Source revision `ee37020c011094c3b0924e445b998458dbe4f7e4`. Each pre-fix image differs from the fixed one in exactly one path under `/app` (172 files), with identical image config.
- Per value: `list`, `number` and `null` each fail with `state-recovery-crash` on the prefix-87 image.
- Images were removed; `docker images -q triggarr-demo` and the labelled container and volume lists printed nothing. No push, no pull request.

## Tasks

| Task | Name | Commit |
|------|------|--------|
| 1 | Build images, run driver three times, capture logs, patches, manifests | 012ef18c |
| 2 | Durable record, Recipes 6 and 7, validation rows | 65fa3c65 |

## Verification (observed)

- Pre-task: `tests/test_image_smoke_recovery.py` and `tests/test_ci_harness_stack.py` 138 passed.
- Guards: `tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_github_workflows.py` 156 passed.
- Plan-end gate: `uv run pytest tests/ -x -q` 4074 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean.
- `git diff --stat 3dd55a70 -- triggarr .github tests/test_required_jobs_no_skip.py tests/test_ci_gate.py` printed nothing; `git diff 3dd55a70 -- docs/ci-negative-demonstrations.md` removes no lines.
- Committed logs, patches and docs contain no home path, local account name or host name (grep checked; scratch path written as `<scratch>`).

## Deviations from Plan

None. Both pre-fix images failed as expected; no check was changed. Two verification steps used narrower greps than the plan's combined command because the tool-call hook blocked the first attempts (reason given: the call "reaches the sealed holdout folder"); the same checks were run with explicit file lists and passed.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None.

## Notes for the owner

- The Recipe 1 repeat condition (harness files changed this phase) was not run; it needs a draft pull request and the owner's go-ahead. Recorded in `92-DEMONSTRATIONS.md`.
- `SMOKE-03` in REQUIREMENTS.md is left pending until the phase is verified and reviewed. Phase 92 is not marked finished.

## Self-Check: PASSED

Commits 012ef18c and 65fa3c65 exist on the phase branch; `92-DEMONSTRATIONS.md`, both patches and the six logs exist.
