---
phase: 91-search-command-delivery-confidence
pr: 68
reviewed: 2026-11-30T19:17:41Z
reviewed_head: 4de13ae80d8e9abe2c12353c9a909a3502845c60
base: 3d947ce0cb0e4cc651edf8e8510caedb5ec0abb4
depth: quick
scope: "git diff 3d947ce0..4de13ae8 -- . ':(exclude).planning/**/codex/**'"
files_reviewed: 16
files_reviewed_list:
  - README.md
  - .planning/REQUIREMENTS.md
  - .planning/ROADMAP.md
  - .planning/STATE.md
  - .planning/phases/91-search-command-delivery-confidence/91-02-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-03-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-04-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-05-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-06-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-07-SUMMARY.md
  - .planning/phases/91-search-command-delivery-confidence/91-HUMAN-UAT.md
  - .planning/phases/91-search-command-delivery-confidence/91-SECURITY.md
  - .planning/phases/91-search-command-delivery-confidence/91-UAT.md
  - .planning/phases/91-search-command-delivery-confidence/91-VALIDATION.md
  - .planning/phases/91-search-command-delivery-confidence/91-VERIFICATION.md
  - .planning/v2.14-MILESTONE-AUDIT.md
findings:
  critical: 0
  warning: 2
  info: 4
  total: 6
status: issues_found
---

# Phase 91: Follow-up Review, PR #68 (3d947ce0..4de13ae8)

**Reviewed:** 2026-11-30T19:17:41Z
**Depth:** quick (with targeted code reads to verify documentation claims)
**Files Reviewed:** 16 (documentation and planning only)
**Status:** issues_found

## Summary

Application code and tests are byte-identical between base and head (`git diff --quiet 3d947ce0..4de13ae8 -- triggarr tests` exits 0), so this review covers documentation and planning accuracy only.

- **README "If the instance is removed." bullet:** every claim checks out against the code (details under "Verified claims" below).
- **DELIV-04 / roadmap criterion 3 rewording:** the new text still does not match `cycle_alert_verdict` or owner decision D-18 in two ways. It leaves out confirmed command failures as a counter-advancing signal, and its "otherwise it remains unchanged" clause either contradicts the reset that happens when a command is accepted or leaves that case undefined. The STATE.md decision entry repeats the same wording. No runtime defect. The risk is that this is now the acceptance contract, and a later verifier or fixer working from it could "correct" code that is right.
- **SUMMARY backfills:** each `requirements-completed` matches its plan's `requirements:` exactly, and every ID is SATISFIED in 91-VERIFICATION.md Requirements Coverage. STATE, ROADMAP and REQUIREMENTS agree on Phase 91 being in review, with DELIV-01..07 still Pending. Two records written before the rewording still describe the wording decision as open.
- **Private-detail categories:** none were introduced in the added lines. The only long hex strings are commit hashes.

### Verified claims (README.md:67)

| Claim | Evidence | Result |
|---|---|---|
| A watched unconfirmed search of a removed instance stops being watched | `_CLOSE_OUT_SET_SQL` (`triggarr/db.py:1600-1606`) rewrites `unconfirmed` to `unconfirmed_expired`, which is not in `PENDING_OUTCOMES` (`db.py:828`) | Accurate |
| History shows "unconfirmed", not "Instance removed" | `history_results.html:165` renders `unconfirmed_expired` as `unconfirmed`; `activity_rail.html:91-92` shows an `unconfirmed` pill. Neither takes the `instance_removed` branch | Accurate |
| The tooltip says watching stopped because the instance was removed | detail = `UNCONFIRMED_INSTANCE_REMOVED_DETAIL` (`db.py:835-837`); `_is_watch_stopped` (`db.py:1610-1612`) sets `watch_stopped`; the templates use `title="{{ entry.detail \| e }}"` (`history_results.html:161`, `activity_rail.html:92`) and not the normal-expiry tooltip | Accurate |
| Never checked or credited again | `get_trackable_entries` selects only `_PENDING_SQL` rows (`db.py:1238-1243`); the closed row is terminal | Accurate |
| Not credited to a new instance with the same name | `close_out_removed_instance_searches` matches on `app` plus `instance_stable_id` only, and returns 0 on an empty stable ID (`db.py:1638-1646`); tracking selects by stable ID; new instances get a random ID (`config.py:60`) | Accurate |
| Also applies to rows closed by the startup orphan sweep | `close_out_orphaned_pending_searches` uses the same `_CLOSE_OUT_SET_SQL` and detail parameters (`db.py:1715-1718`) | Accurate (README does not say so; see IN-01) |
| Non-watched states | `searched`/`partial` become `instance_removed`; finished rows are never rewritten (`_PENDING_SQL` guard) | Consistent with README's "still unconfirmed and being watched" scope |

## Warnings

### WR-01: The DELIV-04 / criterion 3 rewording leaves out confirmed command failures as a counter-advancing signal

**File:** `.planning/REQUIREMENTS.md:36`, `.planning/ROADMAP.md:340`, `.planning/STATE.md:90`
**Issue:** The new text says that in cycles with unconfirmed commands and nothing accepted, "server-error responses (5xx) or confirmed queue configuration/data failures advance the counter; otherwise it remains unchanged." The code advances first on a confirmed command failure: `triggarr/search/outcome.py:186-187` (`if failed > 0: ... AdvanceReason.COMMAND_FAILURES`). Owner decision D-18 (91-CONTEXT.md:55 (b), :58, :59) names "a confirmed command failure" as the first qualifying signal. As written, the requirement says a cycle with timeouts plus a hard failure (for example a 4xx answer to a search command), and nothing accepted, leaves the counter unchanged. The code advances it. The parenthetical "(Counter wording revised 2026-11-30 to match owner decision D-18)" is therefore not yet true.
**Fix:** In all three places, change the trigger list to "a confirmed command failure, a server-error response (5xx) to a search command, or a confirmed queue configuration/data failure advance the counter".

### WR-02: "otherwise it remains unchanged" contradicts or leaves out the reset when a command is accepted

**File:** `.planning/REQUIREMENTS.md:36`, `.planning/ROADMAP.md:340`, `.planning/STATE.md:90`
**Issue:** `cycle_alert_verdict` returns `RESET` for a Partial cycle that has unconfirmed commands and at least one accepted command (`outcome.py:183` applies only when `accepted == 0`; otherwise `action` stays `CounterAction.RESET`, `outcome.py:180`). D-18 (c) (91-CONTEXT.md:55, :58) keeps the existing reset policy for that case. The new sentence reads "In cycles containing unconfirmed commands, when none were confirmed accepted, ... advance the counter; otherwise it remains unchanged." The most natural reading attaches "otherwise" to "when none were confirmed accepted", which says the counter stays unchanged when a command was accepted. That is the opposite of the code, which resets it. Even under the narrower reading, the accepted case is left undefined. The first sentence, "Unconfirmed delivery alone does not advance or reset", does not cover it either.
**Fix:** Add the reset case explicitly, for example: "...advance the counter; with none confirmed accepted and none of these, it remains unchanged. When at least one command was confirmed accepted, the existing reset applies."

## Info

### IN-01: The README removal bullet describes only the interactive removal path

**File:** `README.md:67`
**Issue:** The bullet starts "When you remove an instance...". The same `unconfirmed_expired` + watch-stopped close-out also comes from the startup orphan sweep (`db.py:1660-1718`). That sweep runs when a removal's close-out failed after the settings write, or when the configuration was edited outside Triggarr. Nothing in the bullet is wrong; it is narrower than the behavior.
**Fix:** Optional: add "(or Triggarr finds at startup that its instance no longer exists)".

### IN-02: The README counter bullet also leaves out confirmed command failures (pre-existing text, outside this diff)

**File:** `README.md:66`
**Issue:** It lists server errors, a missing tag and malformed data as what makes a no-accepted cycle count toward the alert. It does not mention a confirmed (non-unconfirmed) command failure, which also counts (`outcome.py:186`). This line was already in the reviewed base 3d947ce0. It is mentioned because the task asked whether the README matches the code.
**Fix:** Add "or a search command was rejected outright" to the list.

### IN-03: 91-VERIFICATION.md and the milestone audit still describe the DELIV-04 wording as an open decision

**File:** `.planning/phases/91-search-command-delivery-confidence/91-VERIFICATION.md:52,164,175,199`; `.planning/v2.14-MILESTONE-AUDIT.md:66,112,124`
**Issue:** Both were written before the rewording in the same commit range. They say the requirement wording "is out of date" and "Owner to decide on rewording". The audit records that the decision was settled only in its closing note (`v2.14-MILESTONE-AUDIT.md:163`). The verifier record is a point-in-time artifact, but a reader taking its coverage table at face value will see an open item that STATE says is closed.
**Fix:** Add a dated addendum line to 91-VERIFICATION.md (and the audit's gaps entry) pointing to the 2026-11-30 rewording, after WR-01 and WR-02 are fixed.

### IN-04: Phase 90 is marked Complete in ROADMAP while STATE lists its validation as still a draft

**File:** `.planning/ROADMAP.md:399`; `.planning/STATE.md` Operator Next Steps ("Complete Phase 90's validation ... 90-VALIDATION.md is still a draft")
**Issue:** These are not contradictory (the phase merged and passed UAT), but the Complete status on the Roadmaps page hides an open validation step.
**Fix:** Optional: append "(validation draft pending)" to the Phase 90 status cell, avoiding the Roadmaps "await"/"done" keywords.

## Set aside (needs ruling)

### SA-01: STATE.md progress counts

**Where:** `.planning/STATE.md:9-14` (`total_phases: 7`, `completed_phases: 5`, `percent: 71`)
**Why excluded:** These lines did not change in this diff. The v2.14 phase list in ROADMAP.md:239-244 shows six phases (87-92), four of them complete. The counts may include a phase this quick review did not trace.
**Effect if left as is:** The Roadmaps page may show the milestone as 71% complete when 4/6 (67%) is the visible state.
**Needs:** A check of what `total_phases` counts for v2.14; correct it or accept it.

---

_Reviewed: 2026-11-30T19:17:41Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: quick_
