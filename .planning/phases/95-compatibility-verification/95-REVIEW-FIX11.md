---
phase: 95-compatibility-verification
reviewed: 2026-12-10T05:02:08Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/harness/arr_stub.py
  - tests/test_ci_harness.py
findings:
  critical: 0
  warning: 1
  info: 1
  total: 2
status: issues_found
---

# Phase 95: Code Review Report (FIX11, Greptile 4867563311: the stand-in stops timing connection checks)

**Reviewed:** 2026-12-10T05:02:08Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (1 Warning, 1 Info)
**Scope:** `git show 4fe7a35e` (`tests/harness/arr_stub.py`, `tests/test_ci_harness.py`)

## Summary

The change does what Greptile asked: the startup connection check no longer affects the burst test's cycle timing. Status requests are still counted, so the readiness checks that depend on the count are unaffected. However, removing the probe exposes an earlier mistake. In Phase 95-04, the extra request in the first cycle was blamed on the tag cache, but it was really this startup probe. With the probe gone, rule 2's one-request allowance covers nothing real, and a second cycle can now drop one of its three requests and still pass. That is WR-01.

- **(1) The startup probe is removed from `first_seen`, `split_cycles`, and both rules: confirmed.** The only code in the app that calls a status path is `triggarr/startup.py:125-170` (`validate_connections`). It calls `ArrClient.validate_connection()` (`triggarr/clients/base.py:358-366`, `_status_path`) and, for Sonarr only, `SonarrClient.detect_api_version()` (`triggarr/clients/sonarr.py:44`). The stand-in now records both as `timed=False` (`arr_stub.py:124`), because both use `/api/v3/system/status`, which is in `_STATUS_PATHS`. As a result, `/__control/state` returns `api_request_times` without that entry. `_StubWatcher._run` (`tests/compat/test_direct_and_apikey.py:202-207`) sets `first_seen` only after a timed time appears, so `first_seen` and `due = first_seen + 60` now start from cycle 1's first request (`/api/v3/wanted/missing`). `BurstSample.stub_times` (line 325) is the same list, so the probe no longer reaches `split_cycles` or either sample count in rules 1 and 2. A side benefit: `due` was previously early by the length of startup, so the burst lead (15 s) and `seconds_from_due_to_second_completion` were skewed. Both are now measured from the real due time, to within the 0.1 s poll interval.
- **(2) No search cycle calls a status path.** `validate_connection` and `detect_api_version` are called only from `validate_connections` (grep of `triggarr/`). Nothing in the search engine, the scheduler, `search_now`, `refresh_counts`, or the instance-save reschedule (`routes.py:888-903`) calls either one. Against this fixture (one Radarr instance, no tag configured), a cycle sends `wanted/missing`, `wanted/cutoff` and `movie` (`get_total_records`). There is no `/api/v3/tag` request, because `_resolve_tag_scope` returns before `fetch_tags` when neither queue has a tag (`engine.py:933-939`), and no command, because the wanted lists are empty. Cycle splitting and rule 1 are therefore correct. Rule 2's counts changed in a way that weakens it, which is WR-01.
- **(3) Every other consumer still gets what it needs.** `api_request_times`/`request_times()` are read only by `_stub_times` (the burst test) and by the `test_ci_harness.py` stub tests. `api_requests` is still incremented for every API request, including status requests and requests without authorization. It is read by `test_stub_control_state_get_returns_up_and_request_count` (`>= 2`, still true), by the updated `test_stub_state_reports_request_times`, and by the two new tests. Nothing calls `tests/e2e/conftest.py`'s `StubHandle.state()`. `image_smoke.py`, `checks.py` and `envs.py`/`e2e` `_wait_for_stub` only poll `/__control/state` for readiness. `_MAX_REQUEST_TIMES` capping is unchanged and still covered by `test_stub_request_times_are_capped`. Because the stub is mounted read-only from `tests/harness/` (`stack.py:329`), CI picks up the change without an image rebuild.
- **(4) The new tests prove the stand-in's behaviour, not the burst rules.** `test_stub_counts_but_does_not_time_connection_checks` covers the real HTTP path: 2 counted, 1 timed. `test_stub_untimed_request_is_counted_only` covers the `_StubState` contract. `test_stub_state_reports_request_times` was correctly switched to `/api/v3/tag`, so it still checks three timed requests. All 21 stub tests pass (`uv run pytest tests/test_ci_harness.py -k stub`), and ruff is clean. No test pins the real cycle shape against rule 2 (WR-01).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: Rule 2 now lets the second cycle drop one of its three requests

**File:** `tests/compat/burst.py:46-47,108-112` (`CYCLE_CACHED_REQUESTS_MAX = 1`, rule 2), together with `tests/harness/arr_stub.py:124`
**Issue:** `CYCLE_CACHED_REQUESTS_MAX = 1` was added in 85c580e9 after the first CI run showed "rule 2: 3 requests against 4" (`95-04-SUMMARY.md`, deviation 2). That deviation blamed the cached tag list. But the burst fixture (`tests/compat/fixtures/triggarr-compat-burst.toml`) configures no tag, so `_resolve_tag_scope` never calls `get_tags` and neither cycle sends `/api/v3/tag`. The fourth request in cycle 1 was the startup `system/status` probe. It merged into cycle 1 because it came less than 20 s earlier.

Before this commit, the probe used up the allowance: cycle 1 counted 4, and rule 2 required cycle 2 to send at least 3, which is every real request. After this commit both cycles count 3, and rule 2 requires at least 2. A second cycle that silently skips `wanted/cutoff` or the library count during the hashing burst now passes rule 2. Rule 3 may not catch it either: a skipped library count is designed not to change the grade (`engine.py:1137-1142`). The risk 95-04 recorded as "Cost if wrong" ("a cycle that dropped exactly one real request would pass rule 2") is now live in every run. The check is weaker than the one that produced Phase 95's green compat evidence, and its stated reason does not apply to this fixture.
**Fix:** Remove the allowance and make rule 2 strict again. The burst fixture has no tag, and the stand-in no longer times the probe, so both cycles send the same requests:
```python
# tests/compat/burst.py
# The fixture configures no tag scope, so no tag list is fetched or cached: both cycles send the same requests.
CYCLE_CACHED_REQUESTS_MAX = 0
```
In `tests/test_compat_burst.py`, replace `test_second_cycle_may_skip_the_one_cached_request` with a test that one missing request (`CYCLE_2[:4]`) is rejected by rule 2, and correct the 95-04 deviation note. If a tag-scoped burst fixture is ever added, bring the allowance back for that fixture only. A stricter alternative is to record `(time, path)` in the stand-in and compare the path sets of the two cycles instead of their counts. Confirm on the next compat-matrix run that both burst modes show equal counts (3 and 3).

## Info

### IN-01: The untimed list is a fixed path tuple, so a v1 status probe would still be timed

**File:** `tests/harness/arr_stub.py:32,124`
**Issue:** The stand-in skips timing only for `_STATUS_PATHS = ("/api/v3/system/status",)`. Lidarr probes `/api/v1/system/status` (`triggarr/clients/lidarr.py:25`). The stand-in answers that path with 404 and records its time. No fixture points a Lidarr instance at the stand-in today, so nothing is affected. If one were added, its startup probe would again mark the start of the first cycle, the same defect this commit fixes.
**Fix:** Decide timing by suffix (`path.endswith("/system/status")`), or add a comment next to `_STATUS_PATHS` saying it must list every status path the app probes at startup.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-10T05:02:08Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-10)

- **WR-01 (rule 2 allowance now hides a dropped request):** fixed in the next commit. `CYCLE_CACHED_REQUESTS_MAX` is removed, rule 2 requires the second cycle to send at least as many requests as the first, the unit test now expects a one-short cycle to fail, and the 95-04 SUMMARY deviation 2 has a correction note. Still to confirm: the next compat-matrix run must pass both burst modes.
- **IN-01 (Lidarr v1 status path would still be timed):** backlog under the stopping rule. No fixture points a Lidarr instance at the stand-in.
