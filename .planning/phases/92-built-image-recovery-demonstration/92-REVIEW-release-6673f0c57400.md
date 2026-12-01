---
phase: 92-built-image-recovery-demonstration
review_kind: review of the PR head (round 4) of a non-phase change (v2.14.0 release PR #70); code carried over from round 3 plus a planning-consistency pass
reviewed: 2026-12-01T02:19:44Z
reviewed_head: 6673f0c574000b0ff6201d099d41f6406a12cf77
reviewed_base: 98bed220fb3867f3848846a4c0bbbdcdd6592033
previous_head: 9a633087863243eb857c7d54d24e3785014102fc
previous_review: .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-9a6330878632.md
pr: https://github.com/thejuran/triggarr/pull/70
branch: release-v2.14.0
depth: standard
depth_requested: standard
depth_actual: standard
files_reviewed: 22
files_reviewed_list:
  - CHANGELOG.md
  - pyproject.toml
  - triggarr/__init__.py
  - uv.lock
  - triggarr/state.py
  - tests/test_state.py
  - .planning/STATE.md
  - .planning/backlog/MAINTENANCE.md
  - .planning/phases/92-built-image-recovery-demonstration/92-RELEASE-v2.14.0-REVIEW-EVIDENCE.md
  - .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-c6841aad8956.md
  - .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-7b5b315567a8.md
  - .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-9a6330878632.md
  - .planning/phases/92-built-image-recovery-demonstration/codex/7b5b315567a8-release-v2-14-0-a1.last.json
  - .planning/phases/92-built-image-recovery-demonstration/codex/7b5b315567a8-release-v2-14-0-a1.meta.json
  - .planning/phases/92-built-image-recovery-demonstration/codex/7b5b315567a8-release-v2-14-0-a1.prompt.txt
  - .planning/phases/92-built-image-recovery-demonstration/codex/7b5b315567a8-release-v2-14-0-a1.pytest.txt
  - .planning/phases/92-built-image-recovery-demonstration/codex/7b5b315567a8-release-v2-14-0-a1.status.json
  - .planning/phases/92-built-image-recovery-demonstration/codex/9a6330878632-release-v2-14-0-a1.last.json
  - .planning/phases/92-built-image-recovery-demonstration/codex/9a6330878632-release-v2-14-0-a1.meta.json
  - .planning/phases/92-built-image-recovery-demonstration/codex/9a6330878632-release-v2-14-0-a1.prompt.txt
  - .planning/phases/92-built-image-recovery-demonstration/codex/9a6330878632-release-v2-14-0-a1.pytest.txt
  - .planning/phases/92-built-image-recovery-demonstration/codex/9a6330878632-release-v2-14-0-a1.status.json
findings:
  critical: 0
  warning: 0
  info: 7
  total: 7
status: issues_found
---

# Phase 92 (release v2.14.0): Code Review Report, PR head (round 4)

**Reviewed:** 2026-12-01T02:19:44Z
**Head:** `6673f0c574000b0ff6201d099d41f6406a12cf77` (branch `release-v2.14.0`; PR #70, open, not draft, `headRefOid` equals this SHA)
**Base:** `98bed220fb3867f3848846a4c0bbbdcdd6592033` (unchanged)
**Previous head reviewed:** `9a633087863243eb857c7d54d24e3785014102fc`
**Depth:** standard (requested standard, actual standard)
**Files Reviewed:** 22 (6 code-class, 16 planning)
**Status:** issues_found (info only; no critical, no warning)

## Summary

1. **The code carries over unchanged.** `git diff 9a633087 HEAD -- . ':(exclude).planning'`
   is empty (0 bytes). The only commit since `9a633087` is `6673f0c5 docs(release): ...`,
   and it touches only `.planning/` (16 files). The round-3 code review applies to this
   head word for word.
2. **The final standard pass over the whole PR's code-class diff found nothing new.**
   The diff `98bed220..6673f0c5` outside `.planning/` covers `CHANGELOG.md`,
   `pyproject.toml`, `triggarr/__init__.py`, `uv.lock`, `triggarr/state.py` and
   `tests/test_state.py` (+161/-43). These are the same files and content reviewed
   across rounds 1-3. Version identity, lock, tests and lint were re-run at this head.
   The three code info items still open are carried forward (IN-01 to IN-03).
3. **The planning files are consistent with what happened, with four small accuracy
   gaps.** All of them are info, below.
   - The evidence record's numbers match the reports and the Codex status files.
   - The release-commit row in the evidence record says the release files were
     "re-applied unchanged", but the rebuilt release commit already contains the
     round-1 fixes.
   - `STATE.md` calls the BM review "clean" although it ended with info items.
   - `STATE.md` says "not yet pushed", although this exact head is PR #70's head.
   - The classification and risk record name `9a633087` rather than the PR head.

   No private details were found in the committed planning files: no local account or
   host identifiers, no absolute local paths, no email addresses, no IP addresses, and
   no secrets.

The working tree was clean before and after, and HEAD was unchanged. The only file
written in the repository is this report.

| Check | Result |
| --- | --- |
| `git rev-parse HEAD` | `6673f0c574000b0ff6201d099d41f6406a12cf77` |
| `gh pr view 70` | open, not draft, base `main`, `headRefOid` `6673f0c574000b0ff6201d099d41f6406a12cf77` |
| `git diff 9a633087 HEAD -- . ':(exclude).planning'` | empty |
| `git diff --stat 9a633087 HEAD` | 16 files, all under `.planning/` |
| `git diff 07ee0219 HEAD -- uv.lock` (PR #61 head) | only the triggarr `version` line (2 changed lines) |
| Release identity: `parseProjectVersion(pyproject.toml)` + `validateReleaseIdentity(refs/tags/v2.14.0, 2.14.0, 2.14.0)` | `2.14.0`; `triggarr/__init__.py:1` `__version__ = "2.14.0"` |
| `uv run pytest -p no:cacheprovider tests/test_state.py tests/test_image_smoke_recovery.py tests/test_changelog.py tests/test_docs_accuracy.py tests/test_version.py tests/test_logging.py` | 178 passed |
| `uv run ruff check --no-cache triggarr/ tests/` | All checks passed |
| Merge rebuild: `git diff 4cd977ee e47cfd80` (old plain merge vs rebuilt `commit (merge)`) | identical trees; `e47cfd80` parents `01c69703`, `98bed220` |
| `git merge-base --is-ancestor c6841aad HEAD` | false (the round-1 head is no longer on the branch, as the evidence record says) |
| Codex status files | `7b5b3155...`: `complete`, `finding_count` 0, `review_mode` trusted, head/base match; `9a633087...`: same. `last.json` verdict `no-findings`, 0 findings, on both. Harness pytest: 4088 passed, 1 skipped (7b5b3155); 4089 passed, 1 skipped (9a633087). Meta `harness_head` equals `head`, `allow_stale_head` false. |
| Privacy scan of the 16 changed planning files (extracted copy, case-insensitive patterns for local home paths, account and machine names, temp and scratch paths, private-network host names, email addresses, IPv4 addresses, remote-shell commands) | no hits in content added by this commit. Pytest transcripts show the harness checkout as a `<worktree>` placeholder. The only other hits are pre-existing `STATE.md` / `MAINTENANCE.md` lines that name the project's own public repository or a generic deployment target, plus a synthetic `/tmp/...` test path inside the round-3 report. None identifies a local account or host. |
| Hex tokens of 32 or more characters in the 16 files that are not commit objects | 4 `sha256` file digests in the Codex `meta.json` files and 1 pre-existing third-party pin in `MAINTENANCE.md`. Not secrets. |
| `gitleaks dir` on the extracted 16 files | no leaks found |

Convention rule packs: no change to source code since round 3, so nothing was emitted.

## Planning consistency: claims checked

| File / claim | Verdict | Evidence |
| --- | --- | --- |
| Evidence: base is `git merge-base origin/main HEAD` after the PR #68/#69 merges | Holds | `98bed220` |
| Evidence row 1: BM result "2 warnings ..., 5 info, 2 ruling items" | Holds | round-1 report frontmatter and body |
| Evidence row 1: Codex not run because the main merge was a plain `git merge`; no attempt consumed | Consistent | old reflog `4cd977ee merge origin/main: Merge made by the 'ort' strategy`; no Codex files for `c6841aad` committed |
| Evidence row 1: "Branch rebuilt (merge as `commit (merge)`, release files re-applied unchanged ...)" | **Partly inaccurate** (IN-04) | The merge rebuild holds (identical tree, `commit (merge)` reflog). But `git diff c6841aad 16bf0049` shows the rebuilt release commit differs in `CHANGELOG.md` and `uv.lock`, because the round-1 fixes were folded into it. The row's next sentence lists those fixes, so nothing is hidden. Only the word "unchanged" is wrong. |
| Evidence row 2: "1 warning (WR-01: a number over 4300 digits ...), 5 info"; Codex complete, 0 findings, 4088/1 | Holds | round-2 report; Codex status and pytest files |
| Evidence row 3: "0 critical, 0 warning, 4 info"; Codex complete, 0 findings, 4089/1; info to backlog | Holds | round-3 report; Codex files; `MAINTENANCE.md` new section lists round 3 IN-01, IN-02 and IN-03. IN-04 (tagging) is tracked as a `STATE.md` next step instead. |
| Evidence: one Codex run launched with a hand-typed wrong SHA, refused before doing anything | Consistent | the wrong full SHA was not a Git object in this repository when checked during round 2 |
| Evidence: raw output kept, `.jsonl` withheld; gitleaks and 32-hex scan clean | Holds | no `.jsonl` committed; gitleaks clean here; the only long hex tokens are commit SHAs and file digests |
| Evidence: owner approvals quoted ("yes to 1 and 2", "Fix it in v2.14.0") | Not verifiable here | consistent with the coordinator's round-2 message ("owner chose to fix in this release") |
| Evidence RISK-01: loguru sinks exercised; `ValueError` broadening traced; identity checked | Holds | rounds 1 and 3 |
| Evidence classification and risk scope: head `9a633087` | Gap (IN-07) | PR head is `6673f0c5` |
| `STATE.md:5` "BM + Codex clean at 9a633087" | Slightly overstated (IN-05) | BM round 3 was `issues_found` with 4 info, 0 warning |
| `STATE.md:5-6` "not yet pushed"; "Next: owner OK to push and open the release PR" | Stale on this head (IN-06) | PR #70 is open with this exact head |
| `STATE.md:7` `last_updated` refreshed | Holds | `2026-12-01T02:14:58Z` |
| `STATE.md:189` next steps: tag on the main merge commit after main CI | Holds | matches IN-03 |
| `STATE.md` status keyword | Fine | starts with "Awaiting next milestone" (the between-milestones form); no "complete/done" for in-review work |
| `MAINTENANCE.md` new section | Holds | IDs, files and line hints match rounds 2-3 (`db.py` ~1768, `state.py` ~337-353) |

## Narrative Findings (AI reviewer)

## Info

### IN-01: Put the `OSError` clause before the `(ValueError, RecursionError)` clause in `load_state` (carried forward; backlogged)

**File:** `triggarr/state.py:345-355`

**Issue:** As in round 3: `io.UnsupportedOperation` is both an `OSError` and a
`ValueError`, so with the current order it would take the bad-content path. It can't
happen for an existing file opened for reading.

**Fix (optional):** Swap the two clauses. It is recorded in `MAINTENANCE.md`.

### IN-02: A `search_log` holding non-object entries still stops startup (carried forward; backlogged)

**File:** `triggarr/db.py:1768-1775`

**Issue:** Pre-existing. Needs a hand edit to trigger.

**Fix:** Skip non-dict entries on import. It is recorded in `MAINTENANCE.md`.

### IN-03: The `v2.14.0` tag must go on the `main` merge commit after push CI on `main` succeeds (carried forward)

**File:** `.github/scripts/release-policy.cjs:67-83`, `.github/workflows/release.yml`

**Issue:** Release mechanics. Identity passes for `refs/tags/v2.14.0`.

**Fix:** After merging #70, wait for push CI on `main` to succeed and tag that SHA.
Already in `STATE.md` next steps.

### IN-04: Evidence record says the release files were "re-applied unchanged" after the rebuild

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-RELEASE-v2.14.0-REVIEW-EVIDENCE.md:9` (row for `c6841aad`, last column)

**Issue:** The rebuilt merge `e47cfd80` has the same tree as the old plain merge, so that
part holds. But the rebuilt release commit `16bf0049` is not `c6841aad` re-applied
unchanged. It already carries the round-1 `CHANGELOG.md` rewording and the PR #61
lockfile (`git diff c6841aad 16bf0049`: `CHANGELOG.md` +7/-5, `uv.lock` `revision`).
The same cell then lists those fixes, so a reader can reconstruct what happened. Only
"unchanged" is wrong.

**Fix:** "Branch rebuilt (merge as `commit (merge)` with the same tree; the release
commit re-made with the round-1 fixes below folded in; this head is no longer on the
branch)."

### IN-05: `STATE.md` calls the BM result "clean"

**File:** `.planning/STATE.md:5` (and "last clean" at `:6`)

**Issue:** BM round 3 ended `issues_found` with 4 info and 0 critical/warning. The
evidence record states this exactly. "Clean" is only accurate for Codex.

**Fix:** "BM 0 critical / 0 warning (4 info) and Codex 0 findings at 9a633087".

### IN-06: `STATE.md` says "not yet pushed" on the head that is PR #70

**File:** `.planning/STATE.md:5-6`, `.planning/STATE.md:189`

**Issue:** This commit is the PR head, so the authoritative status it carries ("not yet
pushed"; "Next: owner OK to push and open the release PR") was out of date as soon as
the PR was opened. The Roadmaps page will show it until the next `STATE.md` edit.

**Fix:** Correct it in the next substantive commit on this branch (for example a
fix-round commit), or in the post-merge closeout ("release PR #70 open/merged; next:
tag after main CI"). Do not make a docs-only push just for this.

### IN-07: Classification and RISK-01 are recorded for `9a633087`, not the PR head

**File:** `.planning/phases/92-built-image-recovery-demonstration/92-RELEASE-v2.14.0-REVIEW-EVIDENCE.md:17-28`

**Issue:** The review workflow asks for the classification to be recorded against the
exact head. The PR head `6673f0c5` adds only `.planning/` files, so the content
classification (`code`, with `ordinary-docs`) and the risk assessment carry over
unchanged. They still need recording for `6673f0c5`.

**Fix:** In the PR #70 checkpoint comment for `6673f0c5`, restate the classification
JSON with `"head":"6673f0c574000b0ff6201d099d41f6406a12cf77"` and
`"supersedes_head":"9a633087863243eb857c7d54d24e3785014102fc"`, and note that RISK-01
is unchanged (planning-only delta).

## Set aside (needs ruling)

None.

## Not verified

- **Full suite and Docker build at this head.** The code tree is identical to `9a633087`,
  where the Codex harness recorded 4089 passed, 1 skipped. Here: targeted suites
  (178 passed) and ruff.
- **CI on PR #70.** Not checked here; the container, browser and image-smoke jobs run
  on GitHub.
- **Owner approval quotes in the evidence record.** Not independently verifiable from the
  repository.
- **Codex on this head.** Running in parallel; not part of this report.

---

_Reviewed: 2026-12-01T02:19:44Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
