---
phase: 91-search-command-delivery-confidence
pr: 68
reviewed: 2026-11-30T21:30:00Z
reviewed_head: 0df7c2702b5f1849bf413345c3ab0363170e6997
base: 4de13ae80d8e9abe2c12353c9a909a3502845c60
depth: quick
scope: "git diff 4de13ae8..0df7c270 -- . ':(exclude).planning/**/codex/**'"
files_reviewed: 6
files_reviewed_list:
  - README.md
  - .planning/REQUIREMENTS.md
  - .planning/ROADMAP.md
  - .planning/STATE.md
  - .planning/phases/91-search-command-delivery-confidence/91-CHECKPOINT-PR68-4de13ae8.md
  - .planning/phases/91-search-command-delivery-confidence/91-REVIEW-PR68-4de13ae8.md
findings:
  critical: 0
  warning: 2
  info: 3
  total: 5
status: issues_found
---

# Phase 91: Follow-up Review, PR #68 (4de13ae8..0df7c270)

**Reviewed:** 2026-11-30T21:30:00Z
**Depth:** quick (plus targeted code reads and a write-free reproduction to check documentation claims)
**Files Reviewed:** 6 (documentation and planning only)
**Status:** issues_found

## Summary

Application code and tests are byte-identical between base and head (`git diff --quiet 4de13ae8..0df7c270 -- triggarr tests` exits 0). This review covers documentation and planning accuracy only.

- **Prior dispositions:** every item marked "fixed (next head)" is fixed in this diff: WR-01, WR-02, IN-01, IN-02, SA-01 and Codex F001. See the table below.
- **Counter rule vs. code:** every case the task listed matches `grade_cycle` / `cycle_alert_verdict` (`triggarr/search/outcome.py:50-99, 144-205`). I reproduced the cases with the production tally and verdict (write-free `python3 -B -c`):
  - unconfirmed + accepted: Partial, reset
  - unconfirmed + none accepted + confirmed failure: advance (`command_failures`)
  - unconfirmed + none accepted + 5xx: advance
  - unconfirmed + none accepted + tag load only: unchanged
  - no unconfirmed + failed tag load + no commands: Failed, advance

  Two gaps remain:
  - The README's list of what counts and its "timeouts ... never count" sentence miss the command that could not connect on either attempt (WR-02).
  - The nested DELIV-04 / criterion 3 bullets render with the two closing sentences absorbed into the "Otherwise" sub-bullet (WR-01).
- **Startup sweep claim (README:67):** accurate. `close_out_orphaned_pending_searches` (`triggarr/db.py:1660-1718`) uses the same `_CLOSE_OUT_SET_SQL` and `_CLOSE_OUT_DETAIL_PARAMS` as the interactive removal. It runs on every startup (`triggarr/search/scheduler.py:855-862`) and selects only non-Legacy pending rows whose (app, stable ID) is not configured.
- **Planning counts:** STATE `total_phases: 6`, `completed_phases: 4`, `percent: 67` match ROADMAP (Phases 87-90 `[x]`, 91-92 `[ ]`; Progress table rows 87-92). REQUIREMENTS keeps DELIV-01..07 Pending, which is consistent with Phase 91 being in review.
- **Private-detail categories:** none were introduced. A scan of the added lines found no hosts, addresses, credentials, local paths or personal identifiers; the only long hex strings are commit hashes and CI run IDs.
- **README docs tests:** the phrases asserted by `tests/test_docs_accuracy.py:110-127` (lower-cased) are all still present after the rewording.

## Original vs. refreshed findings

| Prior ID (4de13ae8) | Prior severity | Disposition claimed | Status at 0df7c270 | Evidence |
|---|---|---|---|---|
| `bm:PR68:WR-01` (confirmed command failures missing from DELIV-04) | Warning | fixed (next head) | **Fixed** | REQUIREMENTS.md:38, ROADMAP.md:342, STATE.md:90 now list "confirmed command failures (including explicit rejections such as HTTP 400)" first; matches `outcome.py:185-186` |
| `bm:PR68:WR-02` (reset when a command is accepted undefined or contradicted) | Warning | fixed (next head) | **Fixed** (content); rendering issue in the new bullets, see WR-01 below | REQUIREMENTS.md:37, ROADMAP.md:341, STATE.md:90 state "any confirmed-accepted command resets"; matches `outcome.py:178` default plus `:183` guard `accepted == 0` |
| `bm:PR68:IN-01` (README removal bullet omits the startup sweep) | Info | fixed (next head) | **Fixed** | README.md:67 adds "The same happens at startup to such a search left behind by an instance removed earlier."; verified against `db.py:1660-1718` |
| `bm:PR68:IN-02` (README counter list omits command failures) | Info | fixed (next head) | **Partially fixed**: outright rejections are now listed, but a command that could not connect on either attempt, which is also a confirmed failure, is still missing; see WR-02 | README.md:66 |
| `bm:PR68:IN-03` (VERIFICATION and audit describe the wording as open) | Info | nonblocking_debt | Unchanged (accepted as debt) | n/a |
| `bm:PR68:IN-04` (Phase 90 Complete while its validation is a draft) | Info | nonblocking_debt | Unchanged (accepted as debt) | n/a |
| `bm:PR68:SA-01` (STATE progress counts) | Set aside | fixed (next head) | **Fixed** | STATE.md:10-14 is now 6 / 4 / 67%, matching ROADMAP.md:239-244 |
| `codex:4de13ae80d8e:a1:F001` (README "tag list could not be loaded never counts" too broad) | low | fixed (next head) | **Fixed** | README.md:66 now scopes the exception with "In such a cycle" and adds "Cycles without unconfirmed commands keep the existing rule: a cycle graded Failed counts toward the alert, including one where the tag list could not be loaded." This matches the reproduction (`failed`, `advance`) |

## Warnings

### WR-01: The nested DELIV-04 / criterion 3 bullets render with the closing sentences inside the "Otherwise" sub-bullet

**File:** `.planning/REQUIREMENTS.md:39-41`, `.planning/ROADMAP.md:343-344`
**Issue:** The lines after the last sub-bullet have no blank line before them:
- REQUIREMENTS.md: `  Timeouts and dropped connections alone remain neutral. Cycles without unconfirmed commands retain existing behavior.` and `  (Counter wording revised …)`
- ROADMAP.md: `     Timeouts and dropped connections …`

Their indentation (2 and 5 spaces) is less than the sub-bullet's content indent (4 and 7), but under CommonMark and GFM they are *lazy continuation lines* of the open paragraph "Otherwise, leave the counter unchanged." So GitHub and the Roadmaps page render the third sub-bullet as:

> - Otherwise, leave the counter unchanged. Timeouts and dropped connections alone remain neutral. Cycles without unconfirmed commands retain existing behavior. (Counter wording revised …)

That places "Cycles **without** unconfirmed commands retain existing behavior" under the heading "For cycles **containing** unconfirmed commands:". The rendered acceptance contract reads as self-contradictory, although the source text is the owner's wording and is correct.

**Fix:** This changes formatting only, not wording. Insert a blank line before each trailing paragraph and keep its indentation at the parent item's content column. That ends the sub-list and makes each sentence a paragraph of the parent item:
```markdown
  - Otherwise, leave the counter unchanged.

  Timeouts and dropped connections alone remain neutral. Cycles without unconfirmed commands retain existing behavior.

  (Counter wording revised 2026-11-30 to match owner decision D-18 in 91-CONTEXT.md.)
```
In ROADMAP.md, use a blank line, then `     Timeouts …` (5 spaces, the content column of `  3. `).

### WR-02: The README's counter list omits commands that could not connect, and "timeouts ... never count" is false for connect timeouts

**File:** `README.md:66`
**Issue:**
1. The README says that in a cycle with unconfirmed commands and none accepted, the cycle counts toward the alert "if the app rejected a search command outright (for example HTTP 400), if it answered … with server errors, if a configured tag isn't found, or if the app returned malformed data". The list reads as complete, but it is not.
2. A search command whose connection could not be established on either attempt is a confirmed failure:
   - `ArrClient.post` retries once on `ConnectError` / `ConnectTimeout` / `PoolTimeout` (`triggarr/clients/base.py:60-65, 177-210`). If the retry also fails before sending, it re-raises the httpx error.
   - The engine records that error with `tally.record_failed` (`triggarr/search/engine.py:622-630`).
   - `cycle_alert_verdict` then advances on `failed > 0` (`outcome.py:185-186`).
3. The app did not "reject" anything in that case, so the list does not cover it.
4. The next sentence says "In such a cycle, timeouts and dropped connections alone never count toward it." A cycle whose commands all timed out (some read timeouts, recorded as unconfirmed, and one connect timeout on both attempts, recorded as failed) does advance the counter.
5. Reproduced: `record_unconfirmed("ReadTimeout")` + `record_failed("ConnectTimeout")` gives grade `partial`, action `advance`, reason `command_failures`.

**Effect:** An operator who reads the README sees a Max Consecutive Failures alert in a cycle the README says never counts.
**Fix:** Broaden the first trigger, for example: "if a search command failed outright (the app rejected it, for example HTTP 400, or Triggarr could not connect to send it even after its one retry)". Then qualify the neutral sentence: "timeouts after a command was sent and dropped connections alone never count toward it". DELIV-02 already defines the never-sent connect case, so this matches existing terminology.

## Info

### IN-01: The alert for the newly listed rejection case does say "failed"

**File:** `README.md:66`; `triggarr/search/scheduler.py:410-435`
**Issue:** The README now lists outright rejections in the same sentence that ends "and the alert names what happened rather than saying the searches failed". For `AdvanceReason.COMMAND_FAILURES`, the alert keeps the default label `"search cycle failed"`. Its reason reads `cycle graded Partial with no accepted command (N failed, …)`. Only the server-error and queue-problem reasons get their own labels (`scheduler.py:430-434`). The alert is factually right, because a rejected command did fail, but the README sentence no longer fits every case it now lists.
**Fix:** Scope the clause, for example "…and for server errors or queue problems the alert names what happened rather than saying the searches failed."

### IN-02: STATE and ROADMAP still say the PR is being prepared or pending

**File:** `.planning/STATE.md:5-6, 34`; `.planning/ROADMAP.md:404`
**Issue:** `status: "Phase 91 in review — PR being prepared"`, `stopped_at: "… branch being pushed for the phase PR"` and the Progress row "In review; verification and UAT passed, PR pending" all predate PR #68. This head records PR #68 review evidence (`91-CHECKPOINT-PR68-4de13ae8.md`, CI runs on `4de13ae8`). STATE is meant to be authoritative for current status.
**Fix:** Update to something like "Phase 91 in review — PR #68 open" (avoid the "await" and "complete/done" keywords), refresh `stopped_at` and `last_updated`, and change the ROADMAP Progress cell to "In review (PR #68)".

### IN-03: Code line citations in the prior checkpoint's dispositions are off by two

**File:** `.planning/phases/91-search-command-delivery-confidence/91-CHECKPOINT-PR68-4de13ae8.md:80`
**Issue:** The WR-01 disposition cites `outcome.py:183-184` for the confirmed-command-failure advance, but `failed > 0 → COMMAND_FAILURES` is at `outcome.py:185-186`. Lines 183-184 are the Partial/unconfirmed/no-accepted guard and the `queue_problems` sum. The WR-02 citation (`:178-179`, reset default) is correct.
**Fix:** Cite `outcome.py:183-186` in the next head's checkpoint, or leave it as a point-in-time record.

## Set aside (needs ruling)

### SA-01: Whether "timeouts" in DELIV-04 / criterion 3 includes connect timeouts

**Where:** `.planning/REQUIREMENTS.md:40`, `.planning/ROADMAP.md:344`, `.planning/STATE.md:90`
**Why excluded:** This is the owner's own wording, and it is not factually wrong. DELIV-01 uses "the response timed out" for post-send timeouts, and "confirmed command failures" in the advance bullet covers a connect timeout on both attempts. Read that way, the requirement matches `outcome.py:185-186`.
**Effect if left as is:** A verifier who reads "Timeouts … alone remain neutral" literally could treat the connect-timeout case in WR-02 as a defect in the code rather than in the README.
**Needs:** An owner ruling: accept as is (timeouts = after sending, per DELIV-01), or add a note. Recommendation: accept as is and fix only the README (WR-02).

---

_Reviewed: 2026-11-30T21:30:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: quick_
