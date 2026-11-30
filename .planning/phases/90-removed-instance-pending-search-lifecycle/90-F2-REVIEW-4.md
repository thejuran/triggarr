---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-30T01:22:28Z
depth: standard
checkpoint: 6abd7633
diff_base: ce5de57aea6be71202ed4986a9ba6bfe33570b73
files_reviewed: 3
files_reviewed_list:
  - triggarr/web/routes.py
  - triggarr/templates/settings.html
  - tests/test_web.py
findings:
  critical: 0
  warning: 1
  info: 2
  total: 3
status: issues_found
---

# Phase 90 (F2 fix, review round 4): Code Review Report

**Reviewed:** 2026-11-30T01:22:28Z
**Depth:** standard
**Checkpoint:** 6abd7633 (branch fix-stale-settings-form-omission), diff vs ce5de57a
**Files Reviewed:** 3
**Status:** issues_found

## Summary

Status of the round-3 items:

- **CR-01 (instance names ending in `_` were split wrongly):** fixed. The field now comes off the right with `rpartition("__")`, and the app comes off the left with `partition("__")`. No template field name (`enabled`, `url`, `api_key`, `search_interval`, `search_missing_count`, `search_cutoff_count`, `missing_tag`, `cutoff_tag`) starts with `_` or contains `"__"`. So any trailing underscores stay with the instance name, and the rightmost `"__"` is always the real separator. No app name contains `_`, so the first `"__"` in the rest of the key always ends the app name. I ran a probe against `_settings_from_form` with each name next to a sibling `Other`. Each of these round-tripped to the correct instance, and the sibling kept its own values: `Movies_`, `Movies`, `_Movies`, `a__b`, `Movies__`, `_`, `Movies.HD`, `My Movies`, `" Movies "`. That covers every name `validate_instance_name` accepts, plus hand-edited names with a leading `_`, an inner `"__"`, a trailing `"__"`, spaces and dots. No legitimate name is now refused or merged with another. The one exception is the empty name; see WR-01.
- **WR-01 (silent rejection):** fixed. All three `None` returns from `_settings_from_form` now redirect to `?rejected=1`: unknown instance, invalid URL, and pydantic `ValidationError`. The notice is fixed text and reflects no input.
- **IN-01 (docstring):** partly fixed. The new docstring has a new inaccuracy; see IN-01 below.

Questions from the brief:

- **Could a general field or `instance_list_token` be read as an instance field?** No. None of the general keys (`log_level`, `hard_max_per_cycle`, ..., `skip_unreleased`) and neither `instance_list_token` nor `auth_method` contains `"__"`, so `sep` is empty and the key is skipped. A key with only two parts, such as `radarr__url`, gives an empty `sep2` and is skipped, as it was before.
- **Can both notices show, or one show on the wrong outcome?** Both show only on a hand-typed `?stale=1&rejected=1`, which is harmless. `save_settings` never sends both. `?stale=1` is used only for a missing or mismatched token, and `?rejected=1` only when `_settings_from_form` returns `None`. A successful save still redirects to plain `/settings`.
- **Other places that assume a bare `/settings` on rejection:** the remaining `endswith("/settings")` assertions in `tests/test_web.py` are at lines 235, 367, 2800, 4767 and 4870, plus the new underscore test. All of them are success paths. They would fail if a success redirected to `?rejected=1`, so they still tell success from refusal. One rejection test still checks no location at all; see IN-02. Other routes that redirect to bare `/settings` on a refusal (`save_security` with an invalid method, `routes.py:2253`) are outside this diff and were silent before it.

The targeted tests pass (11 selected: underscore, rejected, unknown-instance and stale), and `ruff check` is clean. The JS/TS convention checker returned `findings: []` (Python and Jinja files, so no rule pack applies).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: The new `inst_name` guard silently deletes an instance whose name is empty when the app has other instances

**File:** `triggarr/web/routes.py:700-703`
**Issue:** The new condition `if sep and sep2 and inst_name and ...` drops every key whose instance part is empty. TOML allows a hand-edited `[radarr.""]`. `Settings` has no name validator, so it accepts `""` (the probe built that model without error). The template renders that instance's fields as `radarr____url`. Before this round, `split("__", 2)` gave `["radarr", "", "url"]`, so the instance was parsed and kept.

Now its fields are skipped. If `""` is the only radarr instance, `parsed_instances["radarr"]` is empty and the instance is kept by the preserve branch. If the app has any other instance, `new_config["radarr"]` is rebuilt from the parsed instances only, so `""` is left out. The token matches, nothing is unknown, and the save succeeds. **The instance is deleted on an ordinary save from an up-to-date tab.** Probe output: `'' {'Other': 'http://o2:1'}`.

This is the failure class F2 exists to close: a save silently drops an instance. It is graded WARNING, not BLOCKER, only because it needs a hand-written empty table name. The guard has no purpose: the template never sends an empty name for an instance that does not exist, and a forged key with an empty name would hit the unknown-instance refusal anyway.

**Fix:** Remove the `inst_name` test. An empty name then follows the same rule as any other name: it is kept if it exists and refused if it does not.
```python
head, sep, field = key.rpartition("__")
app_name, sep2, inst_name = head.partition("__")
if sep and sep2 and app_name in parsed_instances:
    parsed_instances[app_name].setdefault(inst_name, {})[field] = form[key]
```
Add `""` to the parametrized test's names, or add a direct `_settings_from_form` test with `""` next to a sibling. That test must assert that both instances survive.

## Info

### IN-01: The new docstring says instances the form does not mention are preserved. Within an app that has form fields, they are removed

**File:** `triggarr/web/routes.py:668-672`
**Issue:** "Instances an app's form fields do not mention are preserved unchanged" is true only for an app with **no** instance fields in the form (the `else` branch at line 745). If an app has any fields, `new_config[name]` contains only the parsed instances, so an instance the form leaves out is removed. Removal by omitting an instance from the form is existing, tested behaviour (`_form_without_4k`, the RES-03 comment). A maintainer who trusts the docstring could break it, or assume F2-style deletion cannot happen here. The `None` cases are also still not listed, as round 3 IN-01 asked.
**Fix:** "An app with no instance fields in the form keeps its instances unchanged. Within an app that has fields, only the instances the form names are kept. A form naming an instance that does not exist is refused. Returns None (already logged) for an unknown instance, an invalid URL, or a model validation error."

### IN-02: The unknown-instance refusal test does not assert the new `?rejected=1` location

**File:** `tests/test_web.py:3589-3592`
**Issue:** Round 3 WR-01 asked for location assertions for both the unknown-name case and the invalid-URL case. The invalid-URL case is covered by `test_save_settings_rejected_value_shows_notice`, and the both-counts-zero case is covered at line 336. `test_save_settings_refuses_form_naming_unknown_instance` checks only `status_code == 303` and that nothing was written. If someone changed the unknown-name path back to a plain `/settings` redirect, or to `?stale=1`, this test would not notice.
**Fix:** Add `assert response.headers["location"].endswith("/settings?rejected=1")` after line 3589.

## Set aside (needs ruling)

### SA-01: Hand-edited instance names that a browser rewrites in form field names

**Where:** `triggarr/web/routes.py:700-711` and `triggarr/templates/settings.html:197-249`
**Why excluded:** This is not introduced by this diff. A name can only get these characters through hand-editing `triggarr.toml`, because `validate_instance_name` forbids them.
**Effect if left as is:** Browsers normalise line breaks in form field names to CRLF. A TOML name containing `\n` (or a bare `\r`) therefore comes back as a different string. That name is "unknown", so every Save Settings is refused. Since this round the user at least sees the "Settings not saved" notice, but saving cannot work until the TOML is fixed.
**Needs:** A ruling: accept, or validate instance names when config is loaded.

The owner-accepted behaviours in the brief were not raised again: last save wins between up-to-date tabs, in-memory `[auth]` overwrites hand edits, a form with no fingerprint is refused, and the notices come back on a reload.

---

_Reviewed: 2026-11-30T01:22:28Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
