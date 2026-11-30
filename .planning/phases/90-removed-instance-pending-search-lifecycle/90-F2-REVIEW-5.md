---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-30T01:36:21Z
depth: standard
checkpoint: a788a047
diff_base: 6abd7633395ed044750cda9ebf6bd514163450bd
files_reviewed: 2
files_reviewed_list:
  - triggarr/web/routes.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 0
  info: 3
  total: 3
status: issues_found
---

# Phase 90 (F2 fix, review round 5): Code Review Report

**Reviewed:** 2026-11-30T01:36:21Z
**Depth:** standard
**Checkpoint:** a788a047 (branch fix-stale-settings-form-omission), diff vs 6abd7633
**Files Reviewed:** 2
**Status:** issues_found (Info only)

## Summary

**Stopping rule: no blocker and no warning remains.** The three findings below are Info only. One item is set aside for an owner ruling. It is older than this diff, which did not cause it.

Status of the round-4 items:

- **WR-01 (empty instance name dropped by the parse guard):** fixed in the parser. `if sep and sep2 and app_name in parsed_instances` now keeps `radarr____url` as instance `""` of radarr. I ran a probe directly against `_settings_from_form`, with live settings holding `""` and `Other`. A form naming both kept both (`['', 'Other']`). The TOML write and `load_settings` reload also round-trip `[radarr.""]` correctly. But the scenario cannot be reached from the rendered page. See IN-01 and SA-01.
- **IN-01 (docstring):** fixed. The new docstring matches the code exactly:
  - An app with no parsed instance keys goes to the `else` branch (`routes.py:750`), which keeps everything.
  - Otherwise `new_config[name]` contains only the parsed instances, so an instance the form leaves out is removed.
  - The three `None` returns are logged and listed correctly: unknown instance at `:719-724`, invalid URL at `:726-730`, and `ValidationError` at `:756-760`.
- **IN-02 (unknown-name test location):** fixed. `tests/test_web.py:3590` asserts `endswith("/settings?rejected=1")`.

Questions from the brief:

- **Could removing the guard make a key that is not an instance field look like one, or cause a refusal or a 500 on a legitimate save?** No.
  - No general field, nor `instance_list_token`, `auth_method`, `instance_name` or `app_name`, contains `"__"`. For those keys `rpartition` gives an empty `sep`, or `partition` gives an empty `sep2`, so the key is skipped. (`instance_name` and `app_name` belong to the separate `add-{app}` forms in any case.)
  - The rendered page only sends `{app}__{inst}__{field}` with a non-empty field from a fixed list.
  - The crafted key `radarr____` now parses as instance `""`, field `""`. The probe shows how that plays out:
    - With no `""` instance, it is refused through `?rejected=1` (logged, no 500).
    - When `""` exists, the key adds a harmless unused `""` field to that instance's dict.
    - Sent alone, it turns the app into "form has instance fields". The unknown-instance check then refuses the save, so it cannot cause a silent delete.
  - A crafted key can never empty an app's instance list without being refused.
- **Does the docstring match the code?** Yes; see above.

Targeted tests pass (6 selected: empty-name, unknown-instance, underscore, rejected). `ruff check triggarr/ tests/` is clean. The convention checker returned `findings: []`.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The new test's docstring says an empty-named instance "renders as radarr____url". The settings page actually returns a 500 for such an instance

**File:** `tests/test_web.py:4773-4790`
**Issue:** I added a probe test to the `multi_instance_app` fixture that puts `radarr[""]` into the live settings and runs `GET /settings`. Rendering fails at `triggarr/templates/settings.html:186` with `request.url_for('remove_instance', ..., instance_name=inst_name)`. Starlette's `StringConvertor` asserts `"Must not be empty"`, so the page returns a 500 and never sends `radarr____url`.

The new test builds the form by hand with `_instance_fields`, so it passes without the page ever having rendered. The parser fix is correct and harmless. It also guards against a future template change. But the docstring and the round-4 premise ("must survive a save" from the rendered page) describe a path no user can reach today. A maintainer reading this test would wrongly conclude that empty names are supported end to end.
**Fix:** Change the docstring to describe what the test proves, for example: "The parser keeps an empty instance name (radarr____url) instead of dropping it; the page itself cannot render such an instance yet (see F2 round 5 SA-01)." Alternatively, depend on the ruling in SA-01.

### IN-02: The empty-name test does not assert that the sibling instances survive, which round 4 asked for

**File:** `tests/test_web.py:4787-4790`
**Issue:** Round 4 WR-01's fix said the test "must assert that both instances survive". The test checks only `radarr[""]`. `Default` and `4K` come from `_multi_form_data()` and should survive. But a regression that folded `""` keys into a sibling (the CR-01 class of bug) would not be caught here unless it also broke `""`.
**Fix:** Add `assert set(app.state.settings.radarr) == {"", "Default", "4K"}` and `assert app.state.settings.radarr["4K"].id == "sid-4k"`.

### IN-03: Removing the comment left three blank lines before `_sanitize_card_id`

**File:** `triggarr/web/routes.py:196-198`
**Issue:** The removed regex comment sat between two blank lines, so `def _sanitize_card_id` now has three blank lines above it. `ruff --preview --select E303` reports this. The project's ruff config does not enable preview, so CI is unaffected. It is cosmetic.
**Fix:** Delete one of the blank lines.

## Set aside (needs ruling)

### SA-01: A hand-edited empty instance name (`[radarr.""]`) makes the settings page return a 500

**Where:** `triggarr/templates/settings.html:186` (the `remove_instance` `url_for`). This has been there since before 6abd7633 and is not introduced by this diff.
**Why excluded:** It is outside the reviewed diff, and it needs a hand edit of `triggarr.toml`, because `validate_instance_name` refuses an empty name from Add Instance. It is the same class of problem as round-4 SA-01 (line-break names that come back as a different string).
**Effect if left as is:** The settings page returns an error for anyone who has an empty-named instance. They cannot change any setting from the UI, or remove the bad instance, until they fix the TOML by hand. Round 5's parser change does not help them, because the page never renders. (I did not check whether the dashboard and other pages that build per-instance URLs fail the same way.)
**Needs:** A ruling. One option is to accept it. The other is to validate instance names when config is loaded, refusing or reporting empty and line-break names with a clear message. That one change would settle both this item and round-4 SA-01.

The owner-accepted behaviours in the brief were not raised again: last save wins between up-to-date tabs, in-memory `[auth]` overwrites hand edits, a form with no fingerprint is refused, notices come back on a reload, and line-break names are refused with the notice.

---

_Reviewed: 2026-11-30T01:36:21Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
