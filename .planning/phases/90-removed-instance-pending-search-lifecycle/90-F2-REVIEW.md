---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-29T00:00:00Z
depth: standard
checkpoint: a335996c
diff_base: b23a2b3e4847714282b27d788e2dc0bcb3bf0ccf
files_reviewed: 3
files_reviewed_list:
  - triggarr/models/config.py
  - triggarr/web/routes.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 3
  info: 2
  total: 5
status: issues_found
---

# Phase 90 (F2 fix): Code Review Report

**Reviewed:** 2026-11-29
**Depth:** standard
**Checkpoint:** a335996c (branch fix-stale-settings-form-omission), diff vs b23a2b3e
**Files Reviewed:** 3
**Status:** issues_found

## Summary

The fix is correct for the two call sites it changes. Checks run against pydantic 2.14.1 and pydantic-settings 2.16.1:

- `Settings.from_values()` does not read the TOML file, even when `Settings.model_config["toml_file"]` points at a file that still lists the omitted instance. The old `Settings(**form)` brought back `['A', 'B']`; `from_values` returns `['A']`.
- It returns a real `Settings`, not the private subclass.
- All validators still run: the max-5 limit, the SSRF and apikey URL checks, and extra keys are rejected. Plain-string `api_key` values are still converted to `SecretStr`.
- `model_construct` skips nothing that matters here. `Settings` has no private attributes, aliases or computed fields, and every field was already validated by `_InMemorySettings`.
- `Settings.model_validate(...)` is not a simpler alternative: pydantic-settings applies the TOML merge there too.
- No other setting is lost. Every `GeneralConfig` and `InstanceConfig` field is set explicitly in both form branches, and `auth` is the only top-level section the form omits. The fix carries it over.
- All `[auth]` writers (setup, password, method, API key, reset) hold `search_lock` and reload the app's in-memory settings after writing, so the in-memory `auth` that is carried over matches the disk.
- The full suite passes (3525 passed, 1 skipped) and ruff is clean.

The remaining risks are latent. `from_values` defaults any section the caller leaves out, and a missing `auth` puts the app into first-run setup. Two `Settings(**...)` calls still go through the TOML merge. The new field-coverage test does not check the branch that copies instances unchanged, which is where a forgotten field would now silently reset.

The JS/TS convention checker ran on the changed files and reported nothing (`findings: []`).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: `from_values` silently resets any section the caller leaves out, and a missing `auth` re-opens first-run setup

**File:** `triggarr/models/config.py:241-252`
**Issue:** Before this fix the TOML merge refilled any top-level section left out of the dict. Now `from_values` fills it with model defaults instead: `Settings.from_values({"general": {}, "radarr": {...}})` returns `auth.username == ""` (verified). Empty `username` means `AuthConfig.needs_setup` is True. The middleware (`triggarr/web/middleware.py:123-124`) then sends every request to `/setup`, where anyone who can reach the UI can create new admin credentials. Both current callers pass `auth`: the form path at `routes.py:670`, and `add_instance` through `_settings_to_dict`. But the docstring tells future code to "Use this for any settings assembled from a form or edited dict", so the next caller that builds a partial dict will wipe auth on disk with no error.
**Fix:** Make leaving out a section an error, or merge from an explicit base instead of from disk:
```python
@classmethod
def from_values(cls, data: dict) -> Settings:
    missing = set(cls.model_fields) - data.keys()
    if missing:
        raise ValueError(f"from_values needs every settings section; missing: {sorted(missing)}")
    validated = _InMemorySettings(**data)
    return cls.model_construct(_fields_set=validated.model_fields_set, **dict(validated))
```
Add a unit test that `from_values` without `"auth"` raises. If a caller really wants defaults, it should pass them explicitly.

### WR-02: Two `Settings(**...)` calls still merge the module-level `CONFIG_PATH`, not the file they were given

**File:** `triggarr/config.py:445` (`load_settings`), `triggarr/config.py:346` (`backfill_instance_ids`)
**Issue:** `load_settings(config_path)` says it "bypass[es] the class-level toml_file config so any path can be used". That is false. `Settings(**data)` still runs `TomlConfigSettingsSource`, which reads `CONFIG_PATH`, fixed at import. Whenever `config_path != CONFIG_PATH` and `CONFIG_PATH` exists, sections and instances from the other file are merged in. That happens, for example, when tests run inside the Docker image or on a host with `/config/triggarr.toml` or a real `TRIGGARR_CONFIG_DIR`, or when the environment variable changes after import. Production is safe today only because the two paths are normally the same file. The auth routes call `load_settings` after every write (`routes.py:1916, 2181, 2230, 2254, 2583`), so this merge path is live. The new test docstring states the hidden assumption ("Settings reads a CONFIG_PATH that does not exist under test"), but nothing enforces it.
**Fix:** Send both through the new constructor so file-derived settings depend only on the file that was read:
```python
# load_settings
return Settings.from_values(data)
# backfill_instance_ids
validated = Settings.from_values(parsed)
```
Update the `load_settings` docstring and the `from_values` docstring sentence that says `Settings(**parsed)` "stays right". Optionally, add an autouse fixture in `tests/conftest.py` that points `Settings.model_config["toml_file"]` at a path that does not exist, so tests cannot pick up a host config.

### WR-03: The field-coverage test skips the branch that copies instances unchanged, and it parses source text

**File:** `tests/test_web.py:4608-4625`; `triggarr/web/routes.py:712-724`
**Issue:** The commit says this guard exists because "a field the form path forgets would silently reset to its default on every save". The `else:` branch in `_settings_from_form` (no form fields for that app) also lists all nine `InstanceConfig` fields by hand. Before the fix, the TOML deep-merge refilled a field missing from that list. Now it resets to the default. The test's `instance` slice stops at the first `"else:"`, so it never looks at that branch: a future field such as `search_upgrade_count` could be added to the form branch only, and the test would pass while every save that keeps that app's instances unchanged resets the field. Finding fields by slicing source text with `str.index` on `'"general": {'` and `"else:"` also breaks on harmless refactors, with a `ValueError` or a wrong slice.
**Fix:** Remove the hand-copy so the issue cannot happen, and replace the source parsing with a test of actual behavior:
```python
else:
    for inst_name, existing_cfg in current_instances.items():
        new_config[name][inst_name] = existing_cfg  # validated InstanceConfig; SecretStr kept
```
Then add a test: give every `InstanceConfig` and `GeneralConfig` field a non-default value, post a form that has no fields for one app, and assert `model_dump()` of that app's instances is unchanged.

## Info

### IN-01: Out-of-date comment in remove_instance

**File:** `triggarr/web/routes.py:1206-1207`
**Issue:** "No re-validation via SettingsModel(**config_dict) is needed here (unlike add_instance)". `add_instance` now uses `SettingsModel.from_values`, and `SettingsModel(**...)` is the pattern this fix removes, so the comment points readers at it.
**Fix:** Change it to "...via SettingsModel.from_values is needed here (unlike add_instance)...".

### IN-02: No regression test covers add_instance's switch to `from_values`

**File:** `triggarr/web/routes.py:1020`
**Issue:** Changing this call back to `SettingsModel(**config_dict)` would fail no test, because every `add_instance` test runs with no TOML file at `CONFIG_PATH`. In-memory settings and disk normally match, so the visible effect is small. If they differ (a removal whose write failed partway, or WR-02's path mismatch), the old constructor would bring disk-only instances back.
**Fix:** Add an `add_instance` test that monkeypatches `Settings.model_config["toml_file"]` to a file listing an extra instance, the same way `test_save_settings_form_removal_survives_toml_source_merge` does, and asserts the extra instance is not in `app.state.settings`.

## Set aside (needs ruling)

### SA-01: A stale tab now really deletes an instance added after that tab loaded, including its API key, with no warning

**Where:** `triggarr/web/routes.py:681-711` (form path), via the now-working removal-by-omission
**Why excluded:** This is the RMINST-01 behavior that F2 asked to make work: leaving an instance out of a Save Settings form removes it. It is not a defect in this diff.
**Effect if left as is:** Take a user who adds and sets up an instance in one tab and later clicks Save in an older tab. The new instance's URL and API key are erased, and its pending searches are closed out as "Instance removed". Before this fix the merge hid this. Now it happens every time.
**Needs:** Owner ruling: accept it as designed, or add stale-form detection (e.g. a settings version or hash in a hidden field, rejected if it does not match).

### SA-02: Leaving out all of an app's instances keeps them instead of removing them

**Where:** `triggarr/web/routes.py:712-724`
**Why excluded:** This behavior existed before the fix and the diff does not change it.
**Effect if left as is:** Suppose a tab was loaded while an app had no instances, then an instance was added elsewhere. Saving that tab keeps the instance, while leaving out one of several instances removes it. Removal-by-omission behaves differently depending on whether any of the app's instances are in the form.
**Needs:** Owner ruling on whether the stale-form rules for RMINST-01 should treat these two cases the same.

### SA-03: Hand-edits to `[auth]` in triggarr.toml made while the app runs are now overwritten by the next Save Settings

**Where:** `triggarr/web/routes.py:670`
**Why excluded:** Changing config by hand while the app runs is not a supported workflow, and the new behavior matches how instances work.
**Effect if left as is:** Previously, an operator who edited `[auth]` on disk (e.g. `method = "Disabled"` for recovery) without restarting would see the edit take effect, and be written back, on the next Save Settings. The save now writes the in-memory auth and quietly undoes that edit. A restart still picks up hand-edits as before.
**Needs:** Owner ruling: accept, or document that restarting is the only way to apply `[auth]` hand-edits.

---

_Reviewed: 2026-11-29_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
