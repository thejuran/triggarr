---
phase: 95-compatibility-verification
reviewed: 2026-12-07T00:00:00Z
depth: standard
review_kind: review-after-fixes (FIX5)
range: b4c6bb9031856e9dec16f8af89d85742338157db..1fe8fb65 -- tests (code change: 83bb2654)
files_reviewed: 5
files_reviewed_list:
  - tests/compat/flows.py
  - tests/compat/test_direct_and_apikey.py
  - tests/compat/test_matrix_nginx.py
  - tests/e2e/conftest.py
  - tests/test_e2e_secret_hygiene.py
findings:
  critical: 0
  warning: 1
  info: 4
  total: 5
status: issues_found
---

# Phase 95: Code Review Report (FIX5, review after fixes)

**Reviewed:** 2026-12-07
**Depth:** standard
**Files Reviewed:** 5
**Status:** issues_found

## Summary

Commit 83bb2654 (test-only) fixes the three Greptile P2 findings on PR #78. I traced each fix against the paths
that could still leak:

1. **API key in failure reports or JUnit XML:** closed. `ApiKey.value` uses `repr=False`, so the funcargs pytest
   prints for the test frame (default `--tb=auto`, which CI uses) show `ApiKey()`. Nothing calls `str()` on the
   key or puts it in an assert message. The old `assert wrong != api_key`, which would have printed both keys, is
   gone. `wrong_api_key` returns a different key every time (its first character always differs) without an
   assert. In `new_api_key`, the key is registered before the function returns. The only assert that runs after
   the key is in memory is `assert match`, and it can only fail when `match is None`. The app's redacting sink
   collects the new key (`setup_logging(..., collect_secrets(...))` in `regenerate_api_key_endpoint`), and the
   middleware never logs a key someone presents. So the container-log tail that
   `tests/compat/conftest.py::pytest_runtest_makereport` adds to a failing report cannot contain the key either.
   The nginx configs in `docs/reverse-proxy/` define no `log_format` that records headers.
2. **Reset token never registered:** closed for every log path that goes through `SensitiveRegistry.redact`.
   Those paths are the compat makereport tail and `tests/e2e/conftest.py::_save_container_logs` (both the
   unhealthy-start path and the failure path). `routes.py:2571-2574` is the only place the token is logged, and
   it is one log line, so withholding that whole line is enough. The token can't appear on a second line: loguru
   output is one line per record, and the kwarg `extra` lands in the same serialized line. Splitting on `"\n"`
   and joining again leaves every other line exactly as it was. `container_logs` joins stdout and stderr with no
   separator. In the worst case that withholds one extra unrelated line, and it never exposes the token. A drift
   guard (`test_reset_token_log_marker_matches_the_application`) fails loudly if the log wording changes. No
   other log collector (`tests/harness/image_smoke.py`) mints reset tokens.
3. **Host-rewrite API-key test:** the test now sends a key. Regenerating the key and saving `auth_method=Forms`
   on the module-scoped `nginx_host_rewrite` environment does not break the tests that run after it in that
   module. `save_security` only changes `auth.method`, and the environment already uses Forms after setup.
   Regenerating only replaces `auth.api_key`. The only later test in the module (slash redirect) uses neither
   the key nor a session. The module has no limiter test, so the extra direct sign-in cannot shift an allowance.

ruff passes on all five files, `tests/test_e2e_secret_hygiene.py` passes (8 tests), and the conventions pack
reported nothing.

The remaining findings are one lost assertion and minor robustness and consistency items. None of them is a
leak.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Host-rewrite row lost its "Origin-less form POST is not refused" assertion

**File:** `tests/compat/test_matrix_nginx.py:184-210`
**Issue:** The old body of `test_nginx_host_rewrite_api_key_client_is_unaffected` sent a wrong sign-in with no
`Origin` and no `Sec-Fetch-Site` through the Host-rewriting proxy. It asserted the request was *counted* (200),
not refused as cross-site (403), and also checked `/health` returned 200. The fix replaced that body instead of
extending it. The docstring still opens with "The refusal is specific to browser Origin checks", but only API-key
requests now support that claim. In this row, the only remaining checks on cross-site refusal send an `Origin`
(default-behavior and forged forwarded host). If a future change refused Origin-less, non-key form posts behind a
Host-rewriting proxy, non-browser clients and scripts would break there and nothing in this row would catch it.
Greptile asked for an API key to be added, not for this check to be removed.
**Fix:** Keep the earlier check next to the new key checks, inside the same client block:
```python
        no_origin = {"Origin": None, "Sec-Fetch-Site": None}
        origin_less = flows.wrong_sign_in(client, env.base_url, extra_headers=no_origin)
    ...
    assert origin_less.status_code == flows.COUNTED, origin_less.status_code
```
Do this before `blocked_before` is read, or include it in the delta, because a counted wrong sign-in logs no
`cross_site_request_blocked` line. Alternatively, rename the test or edit the docstring so it no longer claims
the broader behavior.

## Info

### IN-01: The `cross_site_request_blocked` count delta can pass without proving anything

**File:** `tests/compat/test_matrix_nginx.py:196,209-210` (via `tests/compat/flows.py:178`)
**Issue:** `app_log_count` reads `docker logs` right after the last response. The log driver writes container
output asynchronously, so a blocked line produced by the final requests may not be readable yet. The `blocked == 0`
check can then pass on an incomplete log. The status asserts (200/303, not 403) already prove that nothing was
blocked, so this is redundant rather than wrong. The direct-row test has the same pattern.
**Fix:** Accept the redundancy, or make the negative check meaningful by first waiting for a positive marker the
app logs for the last request (or a short poll until the log line count stops changing).

### IN-02: An `ApiKey == ApiKey` assert would still print the key

**File:** `tests/e2e/conftest.py:133-138`
**Issue:** `repr=False` hides the value from `repr()` and from funcargs. pytest's dataclass equality explanation
(`_compare_eq_cls`) does not use `repr`: it walks every field with `compare=True` and prints each differing
attribute value. No current test compares two `ApiKey` objects, so nothing leaks today. A future
`assert key == expected` would print both keys in the failure report and the JUnit XML.
**Fix:** Add a sentence to the docstring: "Never assert equality on ApiKey; compare via fingerprints." Or give
the class a custom `__eq__` (with `eq=False` on the dataclass) so pytest's dataclass diff is not used.

### IN-03: The direct-row tests still hard-code the paths that are now shared constants

**File:** `tests/compat/test_direct_and_apikey.py:44,94,102,116-118`
**Issue:** The fix added `flows.KEY_READ_PATH` / `KEY_WRITE_PATH` / `KEY_WRITE_FORM` for both rows. The direct
row still uses the literals `"/partials/stats-row"` and `"/settings/security"` and aliases `_STATE_CHANGE =
flows.KEY_WRITE_FORM`. If one row's endpoint changes, the two rows can silently drift apart.
**Fix:** Use `flows.KEY_READ_PATH`, `flows.KEY_WRITE_PATH` and `flows.KEY_WRITE_FORM` directly in the
direct-row tests and drop `_STATE_CHANGE`.

### IN-04: The proxied API-key write does not check where it redirects

**File:** `tests/compat/test_matrix_nginx.py:205`
**Issue:** The direct row checks that the 303 from `/settings/security` points to `/settings`
(`test_direct_and_apikey.py:105`). The host-rewrite row only checks the status. This row exists precisely
because the app sees the upstream name as Host. An absolute `Location` built from that rewritten Host would send
an API client that follows redirects to an unreachable upstream address, and this test would not notice.
**Fix:** `assert write.headers.get("location", "").endswith("/settings")`, and also check that the location is
not an absolute URL on the upstream alias, the same way `check_slash_redirect` does.

## Set aside (needs ruling)

### SA-01: The key can still show up in local runs with `--tb=long` or `-l/--showlocals`

**Where:** `tests/compat/flows.py:261-279`, `tests/compat/test_matrix_nginx.py:199-202`,
`tests/compat/test_direct_and_apikey.py:94,102`
**Why excluded:** CI runs the compat job with the default `--tb=auto` and without `--showlocals`
(`.github/workflows/ci.yml:473`). In that mode only the first and last traceback frames show their arguments, and
neither holds the key. With `--tb=long`, every httpx frame shows its arguments, including
`headers={'X-Api-Key': '<key>'}` from `Client.get/post`. With `--showlocals`, the locals `key` and `match`
(whose repr includes the matched `value="..."`) in `new_api_key` are printed. Both modes are developer-chosen
local options, and the key is a disposable one in a throwaway container.
**Effect if left as is:** A developer who reruns a failing compat test locally with `--tb=long` or `-l` sees a
disposable key on their own terminal. CI output and the uploaded JUnit file are unaffected.
**Needs:** A ruling from the owner. If the suite's guarantee should hold for any pytest option, the fix is to
have the capture guard in `pytest_collection_finish` also refuse `--showlocals` and `--tb=long/full` for
credential_pages. Otherwise, accept that the guarantee covers CI only.

---

_Reviewed: 2026-12-07_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-08)

- **WR-01:** fixed in `b830918e`. The no-Origin wrong sign-in check is restored next to the key checks. The nginx Host-rewrite row passes 5/5 against a locally built image.
- **IN-01..IN-04:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule.
- **SA-01:** owner decision 2026-12-08: "Accept, CI only". Recorded in the backlog as accepted.
