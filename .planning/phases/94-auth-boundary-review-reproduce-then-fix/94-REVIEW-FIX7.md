---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-07T00:31:09Z
depth: standard
review_range: 5d15e2137ebeec678e83153d7a75fe2655d3d287..bac923046e1ac5c6b775de7b81f37f2b92d89152
fix6_wr01_resolved: true
fix6_in03_resolved: true
files_reviewed: 2
files_reviewed_list:
  - tests/test_stale_credentials_under_lock.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 7)

**Reviewed:** 2026-12-07T00:31:09Z
**Depth:** standard
**Files Reviewed:** 2
**Range:** `5d15e2137ebeec678e83153d7a75fe2655d3d287..bac923046e1ac5c6b775de7b81f37f2b92d89152` (bac92304, 94 FIX6 WR-01)
**Status:** issues_found (one Info; no BLOCKER or WARNING)

## Summary

The range changes only tests: `tests/test_stale_credentials_under_lock.py` (+11/-5) and `tests/test_web.py` (-1). There is no production change.

**FIX6 WR-01 is resolved.** `test_settings_save_refused_when_its_credential_was_replaced_while_queued` now does the following:
- It seeds an existing `radarr` instance `main` (`http://radarr:7878`, a saved 32-character key).
- It sends the real `radarr__main__url` / `radarr__main__api_key` form keys with a blank key field.
- It computes the instance-list token from the seeded settings, so the token check passes.
- It gives the app the state `save_settings` reads after its write (`triggarr_state`, the three client dicts, `tag_cache`).
- It asserts 401, an unchanged instance URL, and no `triggarr.toml`.

This matches the fix FIX6 proposed. The test also no longer uses `before`; the token is taken from `app.state.settings` after seeding, which is equivalent.

I checked it in a scratchpad copy of HEAD (`git archive HEAD`). I confirmed that copy imported its own `triggarr/web/routes.py`, not the repo's.
- **With the check (HEAD):** all 13 tests in the file pass, including the 3 parametrised `settings_save` cases (basic/Basic, session/Forms, api_key/Forms).
- **Check removed:** I deleted the two lines `if not credential_basis.still_current(request): return credential_basis.refused(request)` at `routes.py:803-804`. All 3 cases then fail on an assertion: `assert 303 == 401` at test line 163. There is no crash and no `AttributeError`; the route completes a normal 303 redirect.
- **Check removed, status assertion also neutralised:** all cases fail on the URL assertion at line 164: `AssertionError: a revoked credential repointed an instance` (`'http://attacker.example:7878' == 'http://radarr:7878'`). The URL assertion therefore catches the harm on its own and does not depend on the status code.
- **Probe of the harm without the check:** a separate probe with the same setup recorded status 303, URL `http://attacker.example:7878`, the saved key `"k"*32` kept, the instance id unchanged and `triggarr.toml` written. That is exactly the WR-01 harm (the saved key would follow the instance to a new address), and the test now pins it.

**FIX6 IN-03 is resolved.** The stray blank line between the docstring and the import in `test_remove_instance_cancelled_through_middleware_stack_still_closes_client` is removed. The removal changes no behaviour.

**Other effects.** None found:
- The new import `from triggarr.models.config import InstanceConfig` is used, and ruff is clean.
- The fixture changes are local to this one test function and do not touch shared helpers (`_app`, `_send_while_locked`, `_rotate`).
- The other 10 tests in the file are unchanged and pass.
- The seeded instance has `enabled=False`, so no scheduler or client work starts.
- `app.state.scheduler = None` was already set.
- The request is the only waiter on `search_lock`, so `_queued_on_lock` still identifies it.
- A 401 can only come from the route's `refused()`: the middleware admitted the request before rotation, since it was already queued on the lock.

Commands run:
- `uv run ruff check triggarr/ tests/`: all checks passed.
- `uv run pytest tests/ -q`: 4674 passed, 1 skipped.
- Scratchpad: `pytest tests/test_stale_credentials_under_lock.py`, with and without the check, as described above.

Process note: the first scratchpad run used the repo's `.venv` through `UV_PROJECT_ENVIRONMENT`. uv briefly pointed the editable `triggarr` install at the scratchpad copy. The next `uv run` from the repo reinstalled it. I confirmed `.venv` now resolves `triggarr` to `/Users/julianamacbook/triggarr/triggarr/__init__.py`. No repository file was changed apart from this report.

## Narrative Findings (AI reviewer)

### Is FIX6 WR-01 resolved?

Yes. The test now reaches the repoint path, and when the check is missing it fails on assertions about the harm: first the status, then the URL. It no longer depends on an incomplete-fixture crash.

### Does the test fail on an assertion, not a crash, without the check?

Yes. All three parametrised cases fail with `assert 303 == 401`. With that assertion neutralised, they fail on the URL assertion.

### Does it pass with the check?

Yes: 13/13 in the file, and the full suite passes (4674 passed, 1 skipped).

## Info

### IN-01: No positive control proves the form actually repoints the instance when nothing was revoked

**File:** `tests/test_stale_credentials_under_lock.py:145-165`
**Issue:** The refusal test's URL assertion is only meaningful while `radarr__main__url` is still the key `_settings_from_form` parses. The file has a `rotate=False` control for `/settings/api-key/regenerate` but none for `/settings`. Suppose the form-key format, or the instance-list token, changed later. With the check present, the test would still pass, because nothing would change either way. With the check removed, the test would fail only on the status assertion, or not at all if the save was refused for another reason with a 4xx. FIX6 WR-01 was exactly this kind of quiet vacuity (dotted keys that were never parsed). The current test is correct, so this is advisory.
**Fix:** Add a `rotate=False` companion asserting the form is valid and takes effect:
```python
@pytest.mark.parametrize(("kind", "auth_method"), _CASES)
async def test_settings_save_still_repoints_when_nothing_changed_while_queued(tmp_path, kind, auth_method):
    ...same setup...
    resp = await _send_while_locked(app, kind, auth_method, "/settings", form, rotate=False)
    assert resp.status_code == 303
    assert app.state.settings.radarr["main"].url == "http://attacker.example:7878"
```
Alternatively, factor the setup into a helper that both tests share.

## Set aside (needs ruling)

None. FIX5 SA-01 (a password change does not revoke the API key) was deferred by the owner on 2026-12-06. FIX6 IN-01 (no guard in `remove_instance`/`add_instance`) and FIX6 IN-02 (the `save_settings` return annotation) are outside this test-only range, and this round does not change them.

---

_Reviewed: 2026-12-07T00:31:09Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **IN-01:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule. The round has no blocker or warning, so the review loop for this fix ends here.
