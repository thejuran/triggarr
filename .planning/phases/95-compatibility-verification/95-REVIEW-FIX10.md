---
phase: 95-compatibility-verification
reviewed: 2026-12-10T04:17:13Z
depth: standard
files_reviewed: 1
files_reviewed_list:
  - Dockerfile
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 95: Code Review Report (FIX10, merge of main / PR #79)

**Reviewed:** 2026-12-10T04:17:13Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (Info only)
**Scope:** `git diff e66dc645 1c638183 -- . ':(exclude).planning'` (merge `4d066e45` of main `4c9f5b9b`, PR #79 glibc upgrade)

## Summary

The merge brought in exactly the PR #79 change, and the conflict resolution did no damage. No code defect was found. The one Info item is an evidence gap: Phase 95's new compat-matrix job has not yet run against the upgraded image.

- **Merge integrity: confirmed.** `4d066e45` has parents `0a3ea14c` (Phase 95) and `4c9f5b9b` (main). Outside `.planning/`, the only difference between `e66dc645`/`0a3ea14c` and HEAD is `Dockerfile`, with 5 lines added and 2 removed. That matches commit `3194f92f` (PR #79) exactly. `git diff 4c9f5b9b HEAD -- Dockerfile` is empty, so HEAD's Dockerfile is byte-identical to main's. `git diff 4c9f5b9b 4d066e45 -- Dockerfile entrypoint.sh .dockerignore` is empty. No conflict markers appear in any file changed in the range. `origin/main` is an ancestor of HEAD.
- **The Dockerfile change is correct.** `libc6` and `libc-bin` are added to the existing `--only-upgrade` list in the production stage. Two `dpkg --compare-versions ... ge "2.41-12+deb13u6"` lines are appended to the same `&&` chain, after `rm -rf /var/lib/apt/lists/*`, the same pattern used for zlib1g, libzstd1 and OpenSSL. Because the chain uses `&&`, a mirror that lacks the fixed version fails the build. The builder and deps stages are not touched. They do not ship, and the venv is installed in the production stage after the upgrade, so wheels run against the upgraded libc. `.github/os-scan-exceptions.json` is empty, so no stale glibc exception needs to be retired.
- **Interaction with the Phase 95 harness: none found.**
  - **`.github/workflows/ci.yml`:** the `image-smoke`, `browser-e2e`, `compat-matrix` and `os-scan` jobs all consume the `audited-image` artifact the `docker` job builds. They check its sha256 and image ID, not any Dockerfile content or package versions, so a rebuilt image with a new ID passes through unchanged. The `docker` job's `cache-from/to: type=gha` is invalidated at the changed `RUN` layer, which is the expected behaviour.
  - **`tests/harness/`:** `stack.py` (lines 292, 334, 380) runs `net_client.py`, `arr_stub.py` and the volume helper with `--entrypoint python` (or a given entrypoint) in the shipped image. They use only the stdlib, and a Debian point release of glibc keeps the ABI.
  - **`entrypoint.sh`:** it uses `getent` (from libc-bin), `groupadd`, `useradd` and `setpriv`. `--only-upgrade` replaces libc-bin in place and does not remove `getent`. PR #79's `image-smoke` job ran this entrypoint on the glibc image and passed.
  - **`tests/`:** no test reads the root `Dockerfile` or pins a libc version. Every `Dockerfile` reference in `tests/` is to `docker/codex-review/Dockerfile`, which did not change.
- **Phase 95 code is unchanged in the range.** `git diff e66dc645 HEAD -- tests .github` is empty, so the FIX9 conclusions on `tests/e2e/conftest.py` and `tests/test_e2e_secret_hygiene.py` still hold.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The compat-matrix suite has not yet run against the glibc-upgraded image

**File:** `Dockerfile:59-67` and `.github/workflows/ci.yml:416-469` (the `compat-matrix` job)
**Issue:** PR #79 was tested with main's workflow. That workflow has `image-smoke`, `browser-e2e`, `browser-boundary` and `os-scan` jobs, but no `compat-matrix` job, because Phase 95 adds that job and it is not on main yet. As a result, no CI run has yet tested the upgraded image behind the pinned nginx, Traefik and Caddy proxies, on sub-paths, or in the direct and API-key environments. HEAD `1c638183` has not been pushed (`origin/phase-95-compatibility-verification` is still `e66dc645`), so PR #78 has no CI result for the combined tree either. No defect is expected. A glibc point release keeps the ABI, and the shipped image's Python runs only stdlib code in these environments. But until that CI run passes, "compat matrix green" applies to the old libc, not to the image that will ship.
**Fix:** Get the required evidence from the next push of PR #78. Before acceptance, confirm that `compat-matrix` (84 or more tests, 0 skipped), `image-smoke`, `browser-e2e` and `os-scan` all pass on the exact new head. Do not carry forward the `e66dc645` results.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-10T04:17:13Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-10)

- **IN-01 (the upgraded image has not yet run through compat-matrix):** to be answered by CI on the pushed PR #78 head (compat-matrix at least 84 passed, plus image-smoke, browser-e2e and os-scan). This is recorded in that head's checkpoint record. Acceptance waits for it.
