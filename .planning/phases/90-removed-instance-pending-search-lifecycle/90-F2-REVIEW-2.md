---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-30T00:32:36Z
depth: standard
checkpoint: 4d844a3e
diff_base: a335996ce723e1e0f519b3894b711c9052fc5840
files_reviewed: 6
files_reviewed_list:
  - triggarr/models/config.py
  - triggarr/config.py
  - triggarr/web/routes.py
  - triggarr/templates/settings.html
  - tests/test_web.py
  - tests/test_config.py
findings:
  critical: 0
  warning: 2
  info: 2
  total: 4
status: issues_found
---

# Phase 90 (F2 fix, review round 2): Code Review Report

**Reviewed:** 2026-11-30T00:32:36Z
**Depth:** standard
**Checkpoint:** 4d844a3e (branch fix-stale-settings-form-omission), diff vs a335996c
**Files Reviewed:** 6
**Status:** issues_found

## Summary

Every round-1 item is resolved:

- **WR-01:** fixed. `from_values` raises when a section is missing, and `test_from_values_refuses_a_missing_section` covers it.
- **WR-02:** fixed. `load_settings` and `backfill_instance_ids` now use `partial=True`. No `Settings(**...)` call is left in `triggarr/`. Both `partial=True` callers pass the output of `tomllib` for the file they just read (or the text they just built), so each gets that file's own contents.
- **WR-03:** fixed. The preserve branch now copies the validated `InstanceConfig` objects. Nothing in `triggarr/` changes an `InstanceConfig` in place, so sharing the objects between the old and new settings is safe. The spy test checks both branches.
- **IN-01 and IN-02:** fixed.
- **Round-1 SA-01 and SA-02:** both are now covered by the instance-list token. A tab loaded while an app had no instances gets a different token once an instance is added, so its save is refused.

Flows checked against the new stale-save check:

- **Remove in the same tab:** succeeds and navigates through HX-Redirect or a 303. A failed removal changes nothing, so the token stays valid.
- **Add in the same tab:** a plain form post that redirects with 303. Its error pages leave the instance list unchanged.
- **Security form:** posts to `save_security` and is never checked.
- **Two up-to-date tabs:** both are accepted. `test_concurrent_settings_save_serialized` would catch a wrong refusal, because it requires two writes.
- **Instances with an empty stable id:** the token still tells them apart by name.
- **`?stale=1` notice:** fixed text, no reflected input. The token is a SHA-256 of names and random ids and leaks no secret.
- **Other callers:** no other template or JS posts `/settings`.
- **`ValueError` from `from_values`:** it cannot reach any route as a 500. `_settings_from_form` always builds all five sections, and `add_instance` builds its dict with `_settings_to_dict`, which emits all five.

Two problems remain:

1. A token with non-ASCII characters crashes the save with a 500 instead of showing the "not saved" notice. I confirmed this by running a probe test.
2. The pre-existing removal-race test now passes because its save is refused, which is not the path it describes. Its assertions cannot tell an accepted save from a refused one.

The JS/TS convention checker ran on the changed files and reported nothing (`findings: []`).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A non-ASCII `instance_list_token` crashes Save Settings with a 500 instead of the stale notice

**File:** `triggarr/web/routes.py:766-771`
**Issue:** `hmac.compare_digest(str, str)` raises `TypeError: comparing strings with non-ASCII characters is not supported` when either argument contains a non-ASCII character. `isinstance(submitted_token, str)` lets any string through. I posted `instance_list_token = "é" * 64` with the `multi_instance_app` fixture: the response was `500 Internal Server Error`, and the request held `search_lock` until the exception unwound. The user gets a bare error page instead of the fixed "Settings not saved" notice, and the log gets an unhandled traceback instead of the single warning line. Reaching this takes a tampered form, an extension, or a proxy that rewrites the body. It is same-origin only, because `OriginCheckMiddleware` blocks cross-site posts, and it changes no state. But it is an unhandled exception on request input, on an auth-adjacent route, in a check whose design goal is "refuse with a fixed notice".
**Fix:** Compare bytes, which accepts any input, or reject non-ASCII before comparing. Either way the token is a public fingerprint, not a secret, so constant-time comparison is not needed:
```python
submitted_token = form.get(INSTANCE_LIST_FIELD)
expected = _instance_list_token(current_settings)
if not isinstance(submitted_token, str) or not hmac.compare_digest(
    submitted_token.encode("utf-8"), expected.encode("ascii")
):
    ...
```
Add a test that posts a non-ASCII token and asserts a 303 to `/settings?stale=1` with nothing written.

### WR-02: The removal-race test now passes because its save is refused, and its assertions cannot tell which defense worked

**File:** `tests/test_web.py:1771-1846` (`test_general_settings_save_during_removal_write_does_not_resurrect_removed`)
**Issue:** The test calls `_with_list_token(ac, {"log_level": "info"})` when it creates the task, while `4K` still exists. By the time the queued save gets the lock, the removal has finished, so the token no longer matches. The save is now refused: running it with `-s` logs `Settings save refused: the instance list changed since the settings page was loaded`. The docstring still describes the old path ("general-only ... every instance is preserved from the current settings"). The assertions pass on both paths:
- `save_response.status_code == 303` holds for an accepted save and for the `?stale=1` refusal.
- `general.log_level == "info"` is the `GeneralConfig` default, so it is true even when nothing was saved.

The test still fails if the settings read moves outside the lock, because then the token matches the stale snapshot and `4K` comes back. But it no longer checks that a general-only save is refused rather than applied, and the wrap step said it would keep each test's original intent. No other test queues a Save Settings behind a removal.
**Fix:** Pin the refusal and state the new intent:
```python
assert save_response.status_code == 303
assert save_response.headers["location"].endswith("/settings?stale=1")
```
Rewrite the docstring to say the queued save carries the pre-removal token and must be refused whole. Replace the `log_level == "info"` check with one that would detect a write. For example, submit `page_size="25"` and assert `general.page_size != 25`, or assert the file was written exactly once (by the removal).

## Info

### IN-01: The stale notice comes back on every reload of `/settings?stale=1`

**File:** `triggarr/web/routes.py:571`, `triggarr/templates/settings.html:18-26`
**Issue:** The notice depends only on the query string, which stays in the address bar after the refusal. Reloading or bookmarking the page shows "Settings not saved" again even though nothing new was refused. The redirect after a successful save drops the parameter, so the effect is cosmetic. Separately, the refusal log line is the same for a missing token (a tab loaded before this release) and a mismatched one (a real conflict), so an operator cannot tell them apart.
**Fix:** Optionally use a one-shot flash (cookie or session) instead of the query parameter. Log `"missing"` versus `"changed"` in the warning (fixed words, no user input).

### IN-02: The success-path tests do not show that the token is what lets them through

**File:** `tests/test_web.py:38-48` (`_with_list_token`)
**Issue:** The helper computes the token from `app.state.settings` at call time, which is correct for every wrapped test I checked. The removal holders, the concurrent-save test and the omission tests all compute it before the instance list changes. The only refusal tests are the three new ones plus the notice-page test. That coverage is enough. One gap: no test posts a token that has the right format but is wrong, such as an all-zero hex string, without changing any instance.
**Fix:** Optionally add a test that posts `"0" * 64` and asserts the `?stale=1` refusal.

## Set aside (needs ruling)

### SA-01: Two up-to-date tabs still overwrite each other's edits to existing settings without warning

**Where:** `triggarr/web/routes.py:766-779`
**Why excluded:** The owner decision covers instance add and remove only. The token deliberately fingerprints names and ids, not field values. This behavior existed before this round.
**Effect if left as is:** Tab A changes an instance URL or a General value and saves. Tab B, loaded before that save, then saves, and A's change is silently reverted to B's older values. An empty API key field keeps the stored key, so A's new key is not lost. URLs, intervals, tags and General values are.
**Needs:** Owner ruling: accept last-writer-wins for field edits, or widen the token to a fingerprint of the whole settings.

### SA-02: A tampered Save Settings form can still create an instance and skip Add Instance's name checks

**Where:** `triggarr/web/routes.py:711-728` (the `new_instance_id()` branch for names not in the current settings)
**Why excluded:** This behavior existed before and is not changed by this diff. The token check compares only the listing the page was rendered from. A form that matches it but adds an extra `radarr__<name>__url` field is accepted. Only an authenticated, same-origin user can do this.
**Effect if left as is:** Such a form can create an instance whose name `validate_instance_name` would reject (length, characters). The max-5 limit still applies. The normal UI cannot do this.
**Needs:** Owner ruling: accept, or have `_settings_from_form` ignore form instance names that are not in `current_settings` (adding is only possible through `add_instance`).

---

_Reviewed: 2026-11-30T00:32:36Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
