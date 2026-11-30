---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-30T01:07:55Z
depth: standard
checkpoint: ce5de57a
diff_base: 4d844a3e1fc3a130b97c45653e8f2ab65611b3e5
files_reviewed: 2
files_reviewed_list:
  - triggarr/web/routes.py
  - tests/test_web.py
findings:
  critical: 1
  warning: 1
  info: 1
  total: 3
status: issues_found
---

# Phase 90 (F2 fix, review round 3): Code Review Report

**Reviewed:** 2026-11-30T01:07:55Z
**Depth:** standard
**Checkpoint:** ce5de57a (branch fix-stale-settings-form-omission), diff vs 4d844a3e
**Files Reviewed:** 2
**Status:** issues_found

## Summary

Status of the round-2 items:

- **WR-01 (non-ASCII token gave a 500):** fixed. The handler now compares bytes with `secrets.compare_digest`. The parametrized test covers non-ASCII, wrong-hex and empty tokens. `str.encode()` can only fail on lone surrogates, and Starlette's form parser cannot produce them: urlencoded bodies go through `unquote_plus` with `errors="replace"`, and multipart parts use `_user_safe_decode`, which falls back to latin-1. A non-str value (an `UploadFile`) is caught by the `isinstance` check first.
- **WR-02 (removal-race test could not tell refusal from acceptance):** fixed. The test now checks the `?stale=1` location, that only one write happened, and that `log_level` is unchanged both on disk and live. It submits `debug`, which differs from the default.
- **IN-01:** partly fixed. A missing token and a mismatched token now log different fixed messages. The notice still comes back on every reload of `?stale=1`. That part was optional and is not raised again.
- **IN-02:** fixed by the `"0" * 64` case.
- **SA-02 (tampered form creates an instance):** resolved by the owner decision. Unknown names are refused.

Questions from the brief:

- **Returning None before URL validation:** this changes no outcome. Both paths return None and redirect to plain `/settings` without writing anything. A side benefit: the `URL rejected` log line, which includes `inst_name`, is now reached only for names that already exist.
- **Tests that still expect Save Settings to create instances:** none. I ran the full suite (3536 passed, 1 skipped) with a probe that wraps `routes.logger`. Only `test_save_settings_refuses_form_naming_unknown_instance` hits the unknown-name refusal.
- **Name mangling:** names with spaces, dots or single inner underscores parse correctly. **A name ending in `_` does not** (CR-01). Add Instance accepts such a name. Afterwards every Save Settings is either refused without explanation, or it silently deletes an instance.

The JS/TS convention checker returned `findings: []` (Python files, no rule pack).

## Narrative Findings (AI reviewer)

## Critical Issues

### CR-01: An instance name ending in `_` breaks Save Settings. The round-3 refusal blocks every save, and a sibling name silently deletes an instance

**File:** `triggarr/web/routes.py:694-698` (key split), `triggarr/web/routes.py:707-716` (new refusal); name rule at `triggarr/web/validation.py:16,50`
**Issue:** `validate_instance_name` forbids `"__"` but allows a trailing underscore: `validate_instance_name("Movies_") == (True, "")`. Add Instance therefore accepts `Movies_`. The template renders its fields as `radarr__Movies___url`, and `key.split("__", 2)` returns `["radarr", "Movies", "_url"]`, because the first `"__"` it finds is the name's own `_` plus the separator. I confirmed both outcomes with probes against `_settings_from_form`:

1. **Only `Movies_` exists.** Its fields are filed under `Movies`, which does not exist, so the new round-3 check returns None. The form covers every app and the General section, so **every** Save Settings is refused from then on. The user gets a plain 303 to `/settings` with no notice. Probe output: `Radarr: settings save refused -- the form names an instance that does not exist`, `result: None`. Before this round the same input silently replaced `Movies_` with a new, disabled `Movies` that had an empty URL and key. Both behaviours are wrong. Round 3 turned silent corruption into a permanent lockout the user cannot explain.
2. **Both `Movies` and `Movies_` exist** (a legitimate pair under the name rules). The `Movies_` fields merge into `Movies`'s dict as `_url`, `_api_key` and so on. Nothing is unknown, the token matches, and `new_config["radarr"]` contains only `Movies`. **`Movies_` is deleted** on an ordinary save from an up-to-date tab. Probe output: `radarr after save: ['Movies']`. This is the exact failure class F2 is meant to close: a save dropping an instance. Neither the token nor the unknown-name refusal catches it.

No test uses a name with a trailing underscore. Hand-edited TOML names containing `"__"` are also never validated on load (`Settings` has no name validator), and they fail the same way.
**Fix:** Split the field off the right and the app off the left. Field names (`url`, `api_key`, `search_interval`, ...) never contain `"__"`, and app names come from `APP_TYPES`:
```python
for key in form:
    head, sep, field = key.rpartition("__")
    if not sep:
        continue
    app_name, sep, inst_name = head.partition("__")
    if sep and app_name in parsed_instances:
        parsed_instances[app_name].setdefault(inst_name, {})[field] = form[key]
```
With this split, `radarr__Movies___url` parses as `("radarr", "Movies_", "url")`, and `radarr__a__b__url` parses as `("radarr", "a__b", "url")`. Add a regression test with `Movies` and `Movies_` together: a save keeps both and applies each one's fields to the right instance. Add a second test where only `Movies_` exists and the save is accepted. Optionally, also reject a trailing `_` in `validate_instance_name` for defense in depth. Do not rely on that alone, because names already in existing config files would still break.

## Warnings

### WR-01: The new unknown-name refusal redirects as if the save succeeded

**File:** `triggarr/web/routes.py:712-716`, `triggarr/web/routes.py:784-785`
**Issue:** When `_settings_from_form` returns None, `save_settings` redirects to `/settings` with no query flag. The page looks the same as after a successful save, so the user only learns nothing was saved by noticing their values reverted. Invalid URLs already worked this way. Round 3 adds a second silent path. Combined with CR-01, a user with a `Movies_` instance can never save, and nothing on screen tells them why. Only the server log does.
**Fix:** Redirect the None case with a fixed flag, for example `/settings?rejected=1`, and show a fixed-text notice ("Settings not saved -- a value was rejected; see the log"). The notice must contain no reflected input, as with `?stale=1`. A test should assert the location for the unknown-name case and the invalid-URL case.

## Info

### IN-01: `_settings_from_form` docstring still describes the pre-token race path

**File:** `triggarr/web/routes.py:667-670`
**Issue:** The docstring says instances preserved during general-only saves "reflect any removal or addition that completed while this request waited for the lock". Since the token check, such a save never reaches `_settings_from_form`, because it is refused first. The docstring also omits the new None case for unknown instance names.
**Fix:** Say that the caller has already verified the instance-list token. List the None cases: an invalid URL, an unknown instance name, and a validation error.

## Set aside (needs ruling)

None. The owner-accepted behaviours listed in the brief were not re-raised: last save wins between up-to-date tabs, in-memory `[auth]` overwrites hand edits, and a missing token counts as stale.

---

_Reviewed: 2026-11-30T01:07:55Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
