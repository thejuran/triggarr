---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-30T01:53:37Z
depth: standard
checkpoint: 26e6ba2d
reviewed_head: 26e6ba2d
diff_base: a788a0475473202efa47cc38c0779765b88ec8f5
files_reviewed: 6
files_reviewed_list:
  - triggarr/web/routes.py
  - triggarr/models/config.py
  - triggarr/config.py
  - triggarr/templates/settings.html
  - tests/test_web.py
  - tests/test_config.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 90 (F2 fix, review round 6): Code Review Report

**Reviewed:** 2026-11-30T01:53:37Z
**Depth:** standard
**Checkpoint:** 26e6ba2d (PR #67, branch fix-stale-settings-form-omission), diff vs a788a047
**Files Reviewed:** 6
**Status:** issues_found (Info only, docs)

## Summary

**No blocker and no warning.** The code and tests at this head are byte-identical to a788a047, which round 5 reviewed. The two Info items concern only the planning docs.

Scope check:

- `git rev-parse HEAD` gives `26e6ba2d70e9e24f5cb20108286dbdebe72be196`.
- `git diff --stat a788a047..26e6ba2d` touches 8 files, all under `.planning/`: MAINTENANCE.md, 90-HUMAN-UAT.md, 90-F2-REVIEW-5.md and five `codex/a788a0475473-f2-local-a1.*` evidence files.
- `git diff a788a047..26e6ba2d -- triggarr tests` is empty (0 bytes). So the round-5 result, and the Codex result for a788a047 (`status: complete`, 0 findings, `inspected_head` a788a047, trusted local mode, 3540 passed / 1 skipped), apply to this code unchanged.

I checked each claim in the docs against the code at this head:

| Doc claim | Code evidence | Accurate |
|---|---|---|
| Root cause: `Settings` is pydantic-settings with a TOML source, so `Settings(**dict)` merged the file back in | `models/config.py:195` `toml_file: CONFIG_PATH`; `from_values` docstring `:242-248` | Yes |
| The tests missed it because `CONFIG_PATH` does not exist under test | Consistent with the class-level `toml_file` being a fixed path (`:42`) | Yes |
| The same merge restored `[auth]` on every save | `test_save_settings_keeps_auth_section` (`tests/test_web.py:4591`) pins the new behavior | Yes |
| `Settings.from_values` is used everywhere a dict becomes settings | The only constructions are `routes.py:756`, `routes.py:1059`, `config.py:346`, `config.py:446`. No `Settings(**...)` / `SettingsModel(**...)` is left in `triggarr/` | Yes |
| A stale form is refused whole, with a "Settings not saved" notice | Token compared under `search_lock` (`routes.py:778-794`), redirects to `?stale=1`; `settings.html:18-25` shows "Settings not saved / An instance was added or removed since that page was loaded" | Yes, matching the UAT re-test wording |
| A form with no token is refused | `routes.py:786-788` | Yes (owner-accepted in round 5) |
| A form naming an unknown instance is refused | `_settings_from_form` returns `None`, then `?rejected=1` (`routes.py:791-794`) | Yes |
| Last save wins on values between up-to-date tabs | The token fingerprints only app, name and id (`routes.py:652-661`), not values | Yes |
| `test_save_settings_new_form_instance_gets_id` became `test_save_settings_refuses_form_naming_unknown_instance` | The old name is absent; the new one is at `tests/test_web.py:3547`; `git log -S` shows the change in ce5de57a | Yes |
| "Five BM + Codex + vibe-check rounds (90-F2-REVIEW*.md)" | 90-F2-REVIEW.md, -2, -3, -4, -5 | Yes |
| Backlog: a line-break name makes every save refused with the notice; an empty name makes the Settings page fail to render (Remove URL) | Matches round-4 SA-01 and round-5 SA-01 (`settings.html:186` `url_for` asserts a non-empty name) | Yes |
| UAT re-test: Spare stays configured with its pending search, nothing is closed out, and a reload saves normally | The refusal returns before any write, swap or close-out (`routes.py:786-794`). A reload renders a fresh token (`routes.py:568`) | Yes |

The docs describe the code and the owner decisions accurately, and the earlier production observations in 90-HUMAN-UAT.md are kept rather than rewritten. Two small staleness issues in MAINTENANCE.md follow.

## Narrative Findings (AI reviewer)

## Info

### IN-01: Older MAINTENANCE.md sub-items under "Settings read before search_lock" still read as open or unverified, though the new F2 update resolves them

**File:** `.planning/backlog/MAINTENANCE.md:28-30`
**Issue:** The new "Update (F2 fix, 2026-11-29)" bullet (line 28) sits above two older sub-bullets that this fix overtakes:
- The Phase 87 deep-review sub-bullet says "STILL OPEN under this item: a Save whose form carries fields for an instance that no longer exists ... recreates it with a new id". F2 now refuses that form.
- The "Correction to check before the follow-up" sub-bullet calls the file-merge behavior a "reviewer's observation, not independently re-verified, no owner ruling". The F2 root cause confirms it, and it also confirms that `test_save_settings_form_removal_invalidates_tag_cache` pinned a deletion that production did not perform.

Someone reading top to bottom sees "resolved" and then "STILL OPEN" / "confirm this". The history is kept on purpose, which is correct, but nothing tells the reader those lines are superseded.
**Fix:** Add a short "(superseded by the F2 fix update above)" marker to each of the two sub-bullets, or move the F2 update to the end of the item so the history reads in order. Keep the original text.

### IN-02: MAINTENANCE.md header date not refreshed

**File:** `.planning/backlog/MAINTENANCE.md:3`
**Issue:** The header still says "Updated 2026-11-18", but this commit (and other entries dated 2026-11-29) changed the file. A reader judging how current the backlog is will be misled.
**Fix:** Change it to "Updated 2026-11-29." when the file is next touched. This commit can ride with the next substantive push.

## Set aside (needs ruling)

None.

Owner-accepted behaviors from 90-F2-REVIEW-5.md were not raised again: last save wins between up-to-date tabs, in-memory `[auth]` overwrites hand edits, a form with no fingerprint is refused, notices come back on a reload, line-break names are refused with the notice, and the empty-name page failure is now backlogged by owner ruling. The three round-5 Info items (test docstring IN-01, sibling-survival asserts IN-02, extra blank line IN-03) are unchanged because no code changed. They stay as round 5 recorded them.

---

_Reviewed: 2026-11-30T01:53:37Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
