---
phase: 92-built-image-recovery-demonstration
review_kind: review after fixes (round 3) of a non-phase change (v2.14.0 release PR, not yet pushed)
reviewed: 2026-12-01T02:11:20Z
reviewed_head: 9a633087863243eb857c7d54d24e3785014102fc
reviewed_base: 98bed220fb3867f3848846a4c0bbbdcdd6592033
previous_head: 7b5b315567a85d8176777c448cd9ce4b6c0a4665
previous_review: .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-7b5b315567a8.md
branch: release-v2.14.0
depth: standard
depth_requested: standard
depth_actual: standard
files_reviewed: 6
files_reviewed_list:
  - CHANGELOG.md
  - pyproject.toml
  - triggarr/__init__.py
  - uv.lock
  - triggarr/state.py
  - tests/test_state.py
findings:
  critical: 0
  warning: 0
  info: 4
  total: 4
status: issues_found
---

# Phase 92 (release v2.14.0): Code Review Report, review after fixes (round 3)

**Reviewed:** 2026-12-01T02:11:20Z
**Head:** `9a633087863243eb857c7d54d24e3785014102fc` (branch `release-v2.14.0`, not pushed)
**Base:** `98bed220fb3867f3848846a4c0bbbdcdd6592033` (unchanged)
**Previous head reviewed:** `7b5b315567a85d8176777c448cd9ce4b6c0a4665`
**Depth:** standard (requested standard, actual standard)
**Files Reviewed:** 6
**Status:** issues_found (info only; no critical, no warning)

## Summary

The previous warning is fixed. `load_state` now sends every value-level parse failure,
plus `RecursionError`, to the bad-content recovery path. The new 5000-digit test fails
without the fix and passes with it.

Broadening the catch to `ValueError` does not swallow anything that should propagate.
The `try` holds only `open(..., encoding="utf-8")` and `json.load(f)`. The path-level
`ValueError`s that `open()` can raise (embedded NUL, unencodable characters) can't
reach it, because `Path.exists()` returns False for such paths first, and `load_state`
then returns defaults before the `try`. The only exception type that is both an
access error and a `ValueError` is `io.UnsupportedOperation`. A plain read-mode
`open` followed by `read()` on a path that passed `exists()` does not raise it. See
IN-01 for the clause ordering that would make this airtight.

The changed changelog claims match the code. Three items stay open by owner decision
and are carried forward as info. Nothing new was found.

Branch check: `HEAD` = `9a633087863243eb857c7d54d24e3785014102fc`. The reflog shows
`9a633087 commit: fix(state): an overlong number ...` directly on top of `7b5b3155`.
The diff from `7b5b3155` is exactly `CHANGELOG.md`, `tests/test_state.py` and
`triggarr/state.py` (+32/-8). The working tree was clean before and after. The only
file written in the repository is this report. The fix-undone run used an extracted
copy in the session scratchpad.

| Check | Result |
| --- | --- |
| `git rev-parse HEAD` | `9a633087863243eb857c7d54d24e3785014102fc` |
| `tests/test_state.py` on an extracted copy of this head with `triggarr/state.py` replaced by the `7b5b3155` version (`triggarr` confirmed imported from the copy) | `test_state_overlong_integer_recovers_and_sets_aside` FAILED; 56 others passed |
| Same suite on this head | passes (57 tests in `tests/test_state.py`) |
| `load_state` + `save_state` probes: 5000-digit integer, UTF-8 BOM, UTF-16, NUL-filled, 200k-deep inside an object, 3000-deep inside `search_log`, `NaN` | all load or recover and then save; every bad-content case leaves a `.corrupt` copy; the 5000-digit case now recovers (it raised on `7b5b3155`) |
| `Path('/tmp/a\x00b/state.json').exists()`, `Path('/tmp/\udcff/state.json').exists()`, `load_state` on the NUL path | False, False, default state (never reaches `open`) |
| `io.UnsupportedOperation.__mro__` | `UnsupportedOperation, OSError, ValueError, ...` (the only overlap of the two caught families) |
| `uv run pytest -p no:cacheprovider tests/test_state.py tests/test_image_smoke_recovery.py tests/test_changelog.py tests/test_docs_accuracy.py tests/test_version.py` | 167 passed |
| `uv run ruff check --no-cache triggarr/ tests/` | All checks passed |
| `git diff 07ee0219 HEAD -- uv.lock` (PR #61 head) | only the triggarr `version` line |
| `parse_changelog(..., latest_only=True)` | `ul` 5/5, `li` 14/14, `h4` 5/5, `h3` 1/1, `div` 1/1; no non-ASCII |
| Version identity | `2.14.0` in `pyproject.toml:7`, `triggarr/__init__.py:1` and the lock (unchanged since the previous round) |

Convention rule packs: the only Python source change is in an existing `except` chain
and follows its pattern. Nothing was emitted.

## Original vs. refreshed findings

| Prior ID | Prior finding (head `7b5b3155`) | Status on `9a633087` | Evidence |
| --- | --- | --- | --- |
| WR-01 | A number with more than 4300 digits crashes startup (`ValueError`) | **Fixed** | `state.py:345-353` catches `(ValueError, RecursionError)` after `JSONDecodeError` and logs only the type name. The int-limit message names digit counts, not digits, and `UnicodeDecodeError` can quote bytes, so type-only is right. The test checks that no run of the file's digits appears in the log. |
| IN-01 | `search_log` with non-object entries still stops startup (pre-existing) | **Not changed** (owner: backlog) | Carried forward as current IN-02 |
| IN-02 | Alert caveat read as "any server error counts" | **Fixed** | `CHANGELOG.md:11`: "in a cycle where no command was accepted, server errors from the app still count toward the repeated-error alert". Matches `outcome.py:183-191`: a cycle with 5xx replies is unconfirmed, so it grades Partial, and it advances only when `accepted == 0`. |
| IN-03 | "There is no v2.13.0" not shown in-app | **Not changed** (owner: GitHub-only, like the intro line) | Carried forward as current IN-03 |
| IN-04 | Tag on the `main` commit that push CI ran on | **Still applies** (release mechanics) | Carried forward as current IN-04 |
| IN-05 | Docstring said "both broken-file cases" | **Fixed** | `state.py:245-248` now lists the non-object root and the parser rejections (syntax, non-UTF-8, overlong number, too-deep nesting) |

## Changed changelog claims

- **`CHANGELOG.md:21`.** It now lists "an impossibly long number". That means an integer
  literal over Python's 4300-digit conversion limit. Long floats parse without error,
  so only integers can trigger this, and those are now handled. All listed causes
  reset to defaults with one warning and a best-effort `state.json.corrupt` copy.
  Probed above. IN-02's hand-edit case is the one remaining exception to the opening
  sentence. The owner has backlogged it.
- **`CHANGELOG.md:11`.** Accurate, see the table above.
- **Unchanged claims** were verified in the two earlier rounds, and the code behind them
  did not change in this round.

## Narrative Findings (AI reviewer)

## Info

### IN-01: Put the `OSError` clause before the broadened `ValueError` clause

**File:** `triggarr/state.py:345-355`

**Issue:** `io.UnsupportedOperation` is a subclass of both `OSError` and `ValueError`.
With `(ValueError, RecursionError)` listed before `OSError`, such an error would take
the bad-content path: it would try a `.corrupt` copy and log "could not be read as
JSON", when it should take the access path ("could not be opened or read", no copy).
Read-mode `open` plus `read()` on a path that already passed `exists()` does not raise
it, so this is ordering hygiene, not a reachable bug. No other `OSError` and
`ValueError` overlap exists among the exceptions these two calls can raise.

**Fix (optional):** Move `except OSError` above `except (ValueError, RecursionError)`.
Nothing in the content family is an `OSError`, so no other behavior changes.

### IN-02: A `state.json` object whose `search_log` holds non-object entries still stops startup (carried forward; owner: backlog)

**File:** `triggarr/db.py:1768-1775` (via `triggarr/search/scheduler.py:824-825`)

**Issue:** Unchanged from the previous round. It can only arise from a hand-edited file
and is not caused by this release.

**Fix:** As recorded previously: keep only dict entries in `_merge_defaults`
(`state.py:218`). Owner has chosen to backlog it.

### IN-03: "There is no v2.13.0" is GitHub-only (carried forward; owner: accepted)

**File:** `CHANGELOG.md:7`

**Issue:** `parse_changelog` drops paragraph lines, as it already does for the intro
line. The owner accepted GitHub-only visibility.

**Fix:** None required.

### IN-04: The `v2.14.0` tag must go on the `main` commit that push CI ran on (carried forward)

**File:** `.github/scripts/release-policy.cjs:67-83`, `.github/workflows/release.yml`

**Issue:** Release mechanics. Version identity passes for `refs/tags/v2.14.0`. The
preflight requires a successful push CI run on `main` at the tagged SHA, which will be
the merge commit.

**Fix:** After merging, wait for push CI on `main` to succeed and tag that head.

## Set aside (needs ruling)

None.

## Not verified

- **Full suite and Docker build on this head.** Taken from the request (4089 passed, 1
  skipped; ruff clean). Here: targeted suites (167 passed), ruff, the fix-undone run
  and edge probes.
- **Image-smoke run against an image built from this head.** Not executed. The smoke
  cases (`[]`, `42`, `null`) use the unchanged non-object path, and the warning text
  they match is unchanged.
- **Open Dependabot alerts / PRs on GitHub.** Not queried.

---

_Reviewed: 2026-12-01T02:11:20Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
