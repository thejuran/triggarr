---
phase: 95-compatibility-verification
reviewed: 2026-12-10T05:30:19Z
depth: standard
files_reviewed: 1
files_reviewed_list:
  - tests/test_compat_verdicts.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 95: Code Review Report (FIX13, Codex 2feafd28 a2 F001: consistency test accepts the plan-required backlog resolution)

**Reviewed:** 2026-12-10T05:30:19Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (0 Critical, 0 Warning, 2 Info)
**Scope:** `git show 41dd8c44 -- tests/` (`tests/test_compat_verdicts.py`)

## Summary

The fix is correct. The history wording it exempts matches plan 95-09 character for character. The exemption cannot hide a second mention of the stopped plan. The positive control runs the real consistency test through its loop and fails on the old check. The monkeypatching is undone after the test. Both remaining items are Info. The positive control cannot tell when the consistency test has stopped checking anything, and the exemption applies in the Evidence cell as well as the Resolution cell, although the plan prescribes the wording only for Resolution.

- **(1) The wording matches the plan character for character: confirmed.** Plan 95-09 prescribes the Resolution `sent to owner (backlog, <date>, after plan 95-NN stopped)` in two places (`95-09-PLAN.md:111` and `:194`). The helper removes exactly `f"after plan {stopped_plan} stopped"` (`tests/test_compat_verdicts.py:252`): lower-case `after`, single spaces, no punctuation inside. `check_routing` (`tests/harness/fix_routing.py:79-82`) requires only that Resolution starts with `sent to owner (backlog` and does not start with `fixed (`. The full prescribed string satisfies both, which the positive control confirms end to end. Plan 95-12 (`95-12-PLAN.md:89`, `:170`) prohibits only naming the stopped plan *as a fixing plan*, so Codex F001 was right that the old blanket `stopped_plan not in cell` contradicted the plan. The stopped plan id passed to the helper comes from the consistency test's own regex (`:236`, `stopped plan (95-\d\d)\)$`). It is always exactly two digits, and the greedy `.*` takes the last `stopped plan` on the line, which is the only one that the RECLASSIFIED format allows.
- **(2) The helper cannot be bypassed: confirmed.** `str.replace` removes only exact, non-overlapping copies of the history phrase. Any other occurrence of the plan id stays in the text and is caught, because an occurrence of `95-NN` cannot partly overlap the phrase: the phrase ends in ` stopped` and begins with `after plan `. Removing the phrase can only join text into a new match, which errs toward flagging. I probed the helper directly:
  - `"plan 95-19 fixed it after plan 95-19 stopped"`, `"after plan 95-19 stopped (95-19 fixed it)"` and `"fixed (abc1234, plan 95-19) after plan 95-19 stopped"`: all flagged.
  - Near-miss wordings (`"After plan 95-19 stopped"`, `"after plan  95-19 stopped"`): flagged. The exemption is exact, not fuzzy.
  - Prefix case: stopped plan `95-19` and a cell with `after plan 95-190 stopped` is flagged, because the phrase does not match and `95-19` remains inside `95-190`. This is a harmless false positive, since plan ids are always two digits. The reverse case (`95-1` against `95-19`) cannot arise, because the capture is `95-\d\d`.
  The one thing the helper accepts that a reader could take for a fix claim is text that cites the stopped plan *only* through the exact history phrase, for example `fixed (abc1234) after plan 95-19 stopped`. That text names no fixing plan, and in Resolution it is already rejected by `check_routing` (`fixed (` prefix). See IN-02 for the Evidence cell.
- **(3) The positive control exercises the consistency test and fails on the old logic: confirmed.** `_made_up_reclassified("M21", ...)` produces `RECLASSIFIED: M21 backlog (owner decision 2026-12-07, stopped plan 95-19)`. The test's regex matches it (`[('M21', '95-19')]`), so the loop body runs: M21 is found in the stub's "Sent to the owner" section, it is absent from "Fixed in this phase", and `rows["M21"]` resolves. Under the old check, `"95-19" in "sent to owner (backlog, 2026-12-07, after plan 95-19 stopped)"` is `True`, so the control would have raised. The helper-level controls `test_stopped_plan_history_wording_is_not_a_fix_claim` and `test_stopped_plan_named_as_fixing_plan_is_caught` cover the accept and reject directions. The third negative case (phrase plus a separate `fixed by 95-19`) pins the property that matters most: a cell cannot use the phrase as cover.
- **(4) No monkeypatching leaks: confirmed.** All three patches go through the `monkeypatch` fixture and are undone at teardown. `tests/` is a package (`tests/__init__.py`), so `__name__` is `tests.test_compat_verdicts`, and `sys.modules[__name__]` is the module whose `__dict__` the consistency test uses as its globals. The patches therefore reach the function that is called. No other test module imports from `tests.test_compat_verdicts` (`grep` finds none), so no stale binding can see the stubs. `uv run pytest tests/test_compat_verdicts.py -q`: 25 passed. `ruff check`: clean.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The positive control cannot tell when the consistency test has stopped checking anything

**File:** `tests/test_compat_verdicts.py:236-246` and `:266-278`
**Issue:** The real `95-FIX-ROUTING.md` has no `RECLASSIFIED:` line, so on real data the consistency test's loop never runs and the test passes without checking anything. Only the new positive control drives the loop. A positive control passes in two situations: when the check accepts the record, and when the check no longer reads the record at all. If the `RECLASSIFIED` regex at `:236` drifted (for example, if the format in plan 95-09 changed or the `stopped plan (95-\d\d)` capture stopped matching), the consistency test would stop checking every backlog id and this control would still pass. The new negative controls call `_names_stopped_plan_as_fix` directly, so they do not cover the wiring either. This does not affect correctness at this head, which the probe in (3) confirms.
**Fix:** Add one end-to-end negative control with the same stubs but a cell that names the stopped plan as a fix, and require it to fail. For example, call the same setup with `resolution = "sent to owner (backlog, 2026-12-07); fixed by 95-19"` and wrap the call in `pytest.raises(AssertionError, match="named as a fixing plan")`. Factor the three `monkeypatch.setattr` calls into a small helper shared by both controls.

### IN-02: The history-phrase exemption also applies in the Evidence cell

**File:** `tests/test_compat_verdicts.py:243-246`, `:249-252`
**Issue:** Plan 95-09 prescribes `after plan 95-NN stopped` only for the Resolution cell (`95-09-PLAN.md:111`, `:194`). The helper exempts the phrase in both Evidence and Resolution. In Resolution, a cell such as `fixed (abc1234) after plan 95-19 stopped` is still rejected by `check_routing` (`fix_routing.py:81-82`). Evidence has no such backstop, so an Evidence cell like `fixed after plan 95-19 stopped` passes. Strictly, it does not name 95-19 as the fixing plan, so this is not a violation of plan 95-12 `:170`. It is wider than the plan requires, and the claim that a backlog item was "fixed" is exactly what this test exists to keep out of the record.
**Fix:** Apply the exemption only to the Resolution cell. Check Evidence with the plain `stopped_plan not in cell`. For example, loop over `((row["evidence"], False), (row["resolution"], True))` and call the helper only when the flag is set.

## Set aside (needs ruling)

### SA-01: Only the last stopped plan of a fix-now-then-backlog history is checked

**Where:** `tests/test_compat_verdicts.py:236-246` (existing loop, not changed by this commit)
**Why excluded:** This is behavior from before this commit. The diff changed only the per-cell check, not which plans are checked. Suppose an item is reclassified twice: plan 95-15 stops, the owner answers `fix-now`, the replacement plan 95-19 stops, and the owner answers `backlog`. The loop matches only `RECLASSIFIED: ... backlog (... stopped plan 95-19)`, so a cell naming 95-15 as the fixing plan is not caught. Plan 95-12 `:170` says "its stopped fix plan" in the singular, so it is unclear whether earlier stopped plans are covered.
**Effect if left as is:** The table could credit an earlier stopped plan with a fix that never happened. This needs two stops on the same item, which has not happened in this phase (the real routing record has no reclassification at all).
**Needs:** A ruling from the developer: in scope (check every `RECLASSIFY:` stopped plan for the item), defer to the backlog, or accept.

---

_Reviewed: 2026-12-10T05:30:19Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-10)

- **IN-01 (the consistency test checks nothing on real data; no end-to-end negative control):** backlog under the stopping rule.
- **IN-02 (the history-wording exemption also applies to the Evidence cell):** backlog under the stopping rule.
- **SA-01 (an item whose fix plan stopped twice; only the last stopped plan is checked):** owner 2026-12-10: backlog note. Predates this commit and has not happened.
