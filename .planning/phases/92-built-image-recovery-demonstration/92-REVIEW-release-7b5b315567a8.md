---
phase: 92-built-image-recovery-demonstration
review_kind: review after fixes of a non-phase change (v2.14.0 release PR, not yet pushed)
reviewed: 2026-12-01T02:05:56Z
reviewed_head: 7b5b315567a85d8176777c448cd9ce4b6c0a4665
reviewed_base: 98bed220fb3867f3848846a4c0bbbdcdd6592033
previous_head: c6841aad8956f189aa7cf07ea3403e06e3e136fc
previous_review: .planning/phases/92-built-image-recovery-demonstration/92-REVIEW-release-c6841aad8956.md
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
  warning: 1
  info: 5
  total: 6
status: issues_found
---

# Phase 92 (release v2.14.0): Code Review Report, review after fixes

**Reviewed:** 2026-12-01T02:05:56Z
**Head:** `7b5b315567a85d8176777c448cd9ce4b6c0a4665` (branch `release-v2.14.0`, not pushed)
**Base:** `98bed220fb3867f3848846a4c0bbbdcdd6592033` (merge-base with `origin/main`, unchanged)
**Previous head reviewed:** `c6841aad8956f189aa7cf07ea3403e06e3e136fc`
**Depth:** standard (requested standard, actual standard)
**Files Reviewed:** 6 (the four release files, plus `triggarr/state.py` and `tests/test_state.py`, which the WR-02 fix touched)
**Status:** issues_found (no critical; 1 warning; 5 info)

## Summary

All seven findings from the previous round were addressed. Six are fixed as described.
WR-02's fix is correct and tested, but it is one exception type short. A `state.json`
holding a run of more than 4300 digits still crashes startup with a plain `ValueError`
(new WR-01). The changelog's unqualified "A damaged `state.json` no longer stops
Triggarr from starting" is therefore still not quite true.

The rest is sound. The lock is now PR #61's lockfile plus only the triggarr version.
Both new tests fail when the fix is undone. The image-smoke recovery checks are
unaffected. `RecursionError` cannot surface after a successful parse in the state
load/save path.

Branch check: `HEAD` = `7b5b315567a85d8176777c448cd9ce4b6c0a4665`. The reflog shows
`e47cfd80 commit (merge): Merge main into release-v2.14.0` with parents `01c69703` and
`98bed220`, then `16bf0049 release: v2.14.0`, then `7b5b3155 fix(state): ...`. Against
`c6841aad`, the whole-tree diff is exactly `CHANGELOG.md`, `tests/test_state.py`,
`triggarr/state.py` and `uv.lock` (4 files, +58/-6). The working tree was clean before
and after. The only file written in the repository is this report. The fix-undone run
used an extracted copy in the session scratchpad.

| Check | Result |
| --- | --- |
| `git rev-parse HEAD` | `7b5b315567a85d8176777c448cd9ce4b6c0a4665` |
| `git diff 07ee0219 7b5b3155 -- uv.lock` (PR #61 head vs this head) | only `version = "2.12.1"` to `"2.14.0"` in the triggarr entry; `revision = 5` |
| Lock parse, base vs head and `origin/main` vs head | header identical; changed: fastapi, loguru, playwright, pytest-asyncio, ruff (all forwards, all hashed), triggarr version only |
| `uv lock --check` (uv 0.12.17) on an extracted copy | resolved 55 packages, exit 0 |
| New tests with the `state.py` hunk reverted (extracted copy, `triggarr` confirmed imported from the copy) | `test_state_non_utf8_bytes_recover_and_set_aside` FAILED, `test_state_deeply_nested_json_recovers_and_sets_aside` FAILED |
| Same copy with the hunk re-applied, `tests/test_state.py` | 56 passed |
| `json.loads('['*200000 + ']'*200000)` on CPython 3.11, 3.12, 3.13 | `RecursionError` on all three (so the test is not version-dependent; the image runs 3.13) |
| `uv run pytest -p no:cacheprovider tests/test_state.py tests/test_image_smoke_recovery.py tests/test_changelog.py tests/test_docs_accuracy.py tests/test_version.py` | 166 passed |
| `uv run ruff check --no-cache triggarr/ tests/` | All checks passed |
| `parse_changelog(..., latest_only=True)` | `ul` 5/5, `li` 14/14, `h4` 5/5; no non-ASCII |
| Edge probes of `load_state` + `save_state` (see WR-01) | BOM, UTF-16, NUL-filled, 200k-deep inside an object, 3000-deep inside `search_log`: all recover (or load) and save; `NaN` loads; 5000-digit integer: **raises `ValueError`** |

Convention rule packs: the only changed Python source is a 7-line `except` clause that
follows the existing pattern in the same function. Nothing was emitted.

## Original vs. refreshed findings

| Prior ID | Prior finding (head `c6841aad`) | Status on `7b5b3155` | Evidence |
| --- | --- | --- | --- |
| WR-01 | State bullet wrong for the "can't be read" case; unparseable case omitted | **Fixed** | `CHANGELOG.md:21` no longer mentions unreadable files. It lists non-object JSON, invalid text bytes and extreme nesting, says malformed JSON already reset, and says the file is kept as `state.json.corrupt`. All four paths now go through `_recover_from_bad_state_file` (`state.py:337-350,354`), which copies first (best effort, logged on failure). The opening sentence is still slightly too broad; see current WR-01. |
| WR-02 | Non-UTF-8 bytes (and deep nesting) crash startup | **Fixed for both named causes** | `state.py:344-350` catches `UnicodeDecodeError` and `RecursionError` and logs only the type name, so file bytes are never quoted (the new test's sentinel check confirms this). Placed after `JSONDecodeError` and before `OSError`; neither overlaps (`UnicodeDecodeError` is not a `JSONDecodeError`, and neither is an `OSError`). Tests fail without the fix. A sibling `ValueError` remains: current WR-01. |
| IN-01 | "Instance removed" omitted still-watched unconfirmed searches | **Fixed** | `CHANGELOG.md:13` now ends "A search that was still unconfirmed when its instance was removed keeps showing "unconfirmed"". Matches `db.py:1600-1607` and `README.md:67`. |
| IN-02 | `uv.lock` `revision` 5 to 3 | **Fixed** | `revision = 5`; byte-identical to PR #61 apart from the triggarr version |
| IN-03 | "Never Failed" could be read as "never alerts" | **Fixed**, with a small wording gap (current IN-02) | `CHANGELOG.md:11` |
| IN-04 | Tag on the `main` commit that push CI ran on | **Still applies** (release mechanics) | Carried forward as current IN-04 |
| IN-05 | CI bullet overstated where sensitivity was shown | **Fixed** | `CHANGELOG.md:43`: "checks ... a state file that isn't a JSON object" (matches `_STATE_RECOVERY_CASES` list/number/null) and "was shown to fail when its fix is removed" (local Recipes 6/7) |
| SA-01 | Sweep closes stable-ID-less rows of still-configured instances | **Resolved by disclosure** | `CHANGELOG.md:33`: "can no longer be matched to a configured instance ... a few very old searches that predate instance IDs, even if their instance still exists". Accurate for `db.py:1660-1700`. |
| SA-02 | No v2.13.0 entry | **Resolved in the file**; not visible in the app (current IN-03) | `CHANGELOG.md:7` |

## What was checked for regressions from the fix

- **Other readers of `state.json`.** `load_state` is the only reader (`scheduler.py:786`,
  main thread, inside the lifespan). `__main__.py:54` only computes the path.
  `routes.py:302` and `outcome.py:160,383` read the in-memory dict that `load_state`
  returned. Nothing else parses the file.
- **RecursionError after a successful parse.** If `json.load` returns, the nesting fit in
  the parser's recursion budget. `_merge_defaults` (`state.py:185-221`) does not recurse
  into values; it copies known keys and keeps `search_log` as-is. `save_state`'s
  `json.dump` uses the C encoder, whose budget mirrors the decoder's. Probed: a
  3000-deep list inside `search_log` loads and saves. A 200k-deep value inside an
  object is caught at parse and recovered. On the recovery path itself, the copy uses
  `shutil.copy2` and `os.replace` and does no parsing.
- **Image-smoke recovery checks.** The warning text still has the shape `State file
  {path} held {found} where a JSON object was expected`, so `_RECOVERY_WARNING`
  (`tests/harness/image_smoke.py:67`) and the per-case warning count are unchanged.
  The smoke cases (`[]`, `42`, `null`) take the unchanged non-object path.
  `tests/test_image_smoke_recovery.py` passes.
- **Log hygiene.** The new branch logs `(UnicodeDecodeError)` / `(RecursionError)` only.
  The existing `JSONDecodeError` branch's `str(exc)` gives the parser reason and
  position, not `exc.doc`. Unchanged and still safe.
- **Changed changelog claims.** Each was re-checked against code: line 11 against
  `outcome.py:144-200`, line 13 against `db.py:1600-1607`, line 21 against
  `state.py:317-360`, line 33 against `db.py:1660-1700`, line 43 against
  `image_smoke.py:59` and the negative-demonstrations doc. Unchanged lines were
  verified last round and their code is unchanged.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A state file with a run of more than 4300 digits still crashes startup

**File:** `triggarr/state.py:337-350` (headline claim `CHANGELOG.md:21`)

**Issue:** Since Python 3.11, `json.load` raises a plain `ValueError` ("Exceeds the limit
(4300 digits) for integer string conversion") when it meets an integer literal longer
than 4300 digits. That `ValueError` is neither a `JSONDecodeError` nor a
`UnicodeDecodeError`, so it escapes `load_state`. It escapes from `scheduler.py:786`,
outside the startup `try`, so startup fails on every attempt. Reproduced on this head
with `{"radarr": 999...9}` (5000 digits): `load_state` raises `ValueError` and makes no
`.corrupt` copy. This is the last gap of the same kind WR-02 closed. Damage that
produces such a run is unlikely from disk faults, but it is easy to produce with a bad
hand edit or a bad restore. `CHANGELOG.md:21` opens with the unqualified "A damaged
`state.json` no longer stops Triggarr from starting."

**Effect:** Restart loop until the user deletes `state.json`, which the release says no
longer happens.

**Fix:** Catch the common base class. `JSONDecodeError` and `UnicodeDecodeError` are both
`ValueError`s, so one clause covers every value-level parse failure. Keep the detailed
message only for `JSONDecodeError`:
```python
    except json.JSONDecodeError as exc:
        return _recover_from_bad_state_file(
            resolved_state_path, f"content that could not be read as JSON ({type(exc).__name__}: {exc})"
        )
    except (ValueError, RecursionError) as exc:
        # Includes UnicodeDecodeError (str() quotes file bytes) and the int-digit limit; type only.
        return _recover_from_bad_state_file(
            resolved_state_path, f"content that could not be read as JSON ({type(exc).__name__})"
        )
```
Add a test with a 5000-digit integer. If you decide not to fix it in this release,
narrow line 21's first sentence to "A damaged `state.json` in any of these ways no
longer stops Triggarr from starting".

## Info

### IN-01: A `state.json` object whose `search_log` holds non-object entries still stops startup (pre-existing)

**File:** `triggarr/db.py:1768-1775` (called at `triggarr/search/scheduler.py:824-825`)

**Issue:** `load_state` accepts `{"search_log": [1]}`, and `_merge_defaults` keeps the
list. `migrate_from_state` then calls `entry.get(...)` on each entry and raises
`AttributeError` (reproduced on this head). Startup then goes through the failed-startup
cleanup and exits. This is not caused by the fix and only arises from a hand-edited
file, since `search_log` exists only in very old installs and is emptied after the
one-time import. It does, however, fall under the changelog's broad "damaged
`state.json`" wording.

**Fix:** In `_merge_defaults` (`state.py:218`), keep only dict entries:
`[e for e in loaded["search_log"] if isinstance(e, dict)]`. Or accept it and scope the
changelog wording as in WR-01.

### IN-02: The alert caveat reads as "any server error counts"

**File:** `CHANGELOG.md:11`

**Issue:** "server errors from the app still count toward the repeated-error alert". Per
`outcome.py:183-195`, server errors advance the counter only when no command in that
cycle was accepted. Any accepted command resets the counter. `README.md:66` states this
exactly.

**Fix (optional):** "...though a cycle whose commands got only server errors still counts
toward the repeated-error alert (Max Consecutive Failures)."

### IN-03: "There is no v2.13.0" is not shown in the in-app changelog

**File:** `CHANGELOG.md:7` (renderer `triggarr/changelog.py:70-`)

**Issue:** `parse_changelog` renders only version headers, `* Category:` lines and
bullets. Plain paragraph lines are dropped, and that has always been true of the
"Reliability:" / "Security updates..." intro lines too. The new line appears on GitHub
but not in the app, which is the audience SA-02 was about.

**Fix (optional):** Turn it into a bullet under an existing category (for example first
under "Internal" or "Upgrade notes"), or accept GitHub-only visibility.

### IN-04: The `v2.14.0` tag must go on the `main` commit that push CI ran on (carried forward)

**File:** `.github/scripts/release-policy.cjs:67-83`, `.github/workflows/release.yml`

**Issue:** Unchanged release mechanics. Version identity passes for `refs/tags/v2.14.0`
with `pyproject.toml:7`, `triggarr/__init__.py:1` and the lock all at `2.14.0`. The
preflight still requires a successful push CI on `main` at the tagged SHA, which will
be the merge commit.

**Fix:** After merging, wait for push CI on `main` to succeed and tag that head.

### IN-05: `_recover_from_bad_state_file` docstring still says "both broken-file cases"

**File:** `triggarr/state.py:245`

**Issue:** The helper now serves four causes: non-object root, `JSONDecodeError`,
`UnicodeDecodeError` and `RecursionError`. The docstring still names two. No behavior
effect.

**Fix:** "Shared by every bad-content case (D-09): a non-object JSON root and content
that could not be parsed (syntax error, invalid UTF-8, nesting too deep)."

## Set aside (needs ruling)

None.

## Not verified

- **Full suite and Docker build on this head.** Taken from the request (4088 passed, 1
  skipped; ruff clean). Here: targeted suites (166 passed), ruff, the fix-undone run.
- **Image-smoke run against an image built from this head.** Not executed; checked by
  reading the harness and running its unit tests.
- **Startup-failure cleanup (`CHANGELOG.md:25`) and the CVE identifier.** Unchanged since
  the previous round; see its "Not verified".
- **Open Dependabot alerts / PRs on GitHub.** Not queried.

---

_Reviewed: 2026-12-01T02:05:56Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
