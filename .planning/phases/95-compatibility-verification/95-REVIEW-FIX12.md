---
phase: 95-compatibility-verification
reviewed: 2026-12-10T05:09:03Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/compat/burst.py
  - tests/test_compat_burst.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 95: Code Review Report (FIX12, 95-REVIEW-FIX11 WR-01: rule 2 no longer allows a short second cycle)

**Reviewed:** 2026-12-10T05:09:03Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (0 Critical, 0 Warning, 2 Info)
**Scope:** `git show 2632b7b1 -- tests/` (`tests/compat/burst.py`, `tests/test_compat_burst.py`)

## Summary

The fix is correct and complete for the code. Rule 2 is strict again (`len(cycles[1]) < len(cycles[0])` fails), and with this fixture and the stand-in as they are, a healthy run sends the same three timed requests in each cycle. Both remaining items are Info: a planning note that still states the wrong diagnosis, and the fact that the real compat run that confirms equal counts has not yet happened on this head.

- **(1) A healthy run cannot fail rule 2. Every request a cycle sends is sent again by the next cycle: confirmed.** The burst fixture (`tests/compat/fixtures/triggarr-compat-burst.toml`) enables one Radarr instance (`[radarr.ci-stub]`, `search_interval = 1`) with no tag and no Sonarr or Lidarr instance, so there are no Radarr/Sonarr differences to account for. I traced one scheduled cycle: `make_search_job.job` (`scheduler.py:209`) → `_run_one_cycle` (`scheduler.py:462`) → `run_radarr_cycle` (`engine.py:1104-1175`), then `run_tracking_check` (`scheduler.py:263`). The requests the stand-in sees are:
  - `/api/v3/wanted/missing` and `/api/v3/wanted/cutoff`, from `_fetch_wanted_queues` (`engine.py:806-861`). Both queues are fetched on every cycle whether they are active or not. The stand-in's empty envelope (`totalRecords: 0`, `arr_stub.py:36-38`) ends pagination after one page each.
  - `/api/v3/movie`, from `get_library_count` → `get_total_records` (`radarr.py:37-43`, `base.py:274-283`). This call runs on every cycle and is not cached. Only its *result* falls back to the previous value if it fails (`engine.py:1140-1143`).
  - No `/api/v3/tag`. `_resolve_tag_scope` returns before `fetch_tags` when no tag is configured, and the `_get_tags_cached` TTL cache (`scheduler.py:255-266`) is never consulted.
  - No `/api/v3/command`. The wanted lists are empty, so `search_movies` is never called (`engine.py:~1289,1317`).
  - No `/api/v3/history/movie`. `run_tracking_check` (`tracking.py:144-147`) returns before any client call when there are no trackable entries, and there are none because no search was sent.

  Outside the cycle, nothing else reaches the stand-in in a way that could add a request to cycle 1 alone. The startup `validate_connections` (`startup.py:125-170`) calls only `/api/v3/system/status` (Radarr gets no `detect_api_version`), and the stand-in counts that request but does not time it (`arr_stub.py:124`). The test's other app calls do not touch the media app: `/health` returns a constant (`routes.py:288-291`), `POST /settings/security` (`routes.py:2330`) neither reschedules jobs nor rebuilds clients, and sign-in and the burst are handled by the auth layer. The `update_check` job contacts the release feed, not the stand-in. The only way cycle 1 can have more requests than cycle 2 is the client's single retry (`base.py:137-160`) firing in cycle 1. That needs a transport error against a local stand-in that answers in milliseconds, which is an unhealthy run, so treating it as a failure is correct.
- **(2) A second cycle that drops any one request is now rejected: confirmed.** With equal real counts (3/3), dropping `wanted/cutoff` or the library count leaves 2 < 3 and rule 2 fires. Dropping the library count is the case rule 3 cannot catch, because the grade is unchanged (`engine.py:1137-1143`), and rule 2 now catches it. A longer second cycle (for example, one that includes a retry) is still allowed by design.
- **(3) Nothing else referenced the removed constant: confirmed.** `git grep CYCLE_CACHED_REQUESTS_MAX` outside `.planning/` returns nothing. `test_constants_have_the_documented_values` never pinned it. The old test name `test_second_cycle_may_skip_the_one_cached_request` appears only in the FIX11 report. The one stale prose statement left is IN-01 (planning only).
- **(4) The unit tests prove the rule: confirmed.** `test_second_cycle_one_request_short_is_rejected` (`CYCLE_1 + CYCLE_2[:4]`, 5 against 4) would have failed under the old `- 1` allowance, so it pins the fix. `test_second_cycle_two_requests_short_is_rejected` and `test_truncated_cycle_is_rejected` still cover larger gaps, and `test_realistic_sample_is_accepted` covers equal counts. `uv run pytest tests/test_compat_burst.py -q`: 35 passed. `ruff check` on both files: clean. The unit samples use synthetic five-request cycles and do not tie rule 2 to the stand-in's real three-request cycle. Only the Docker compat run can show 3 against 3 (IN-02).

## Narrative Findings (AI reviewer)

## Info

### IN-01: The 95-04 SUMMARY frontmatter still records the wrong key decision

**File:** `.planning/phases/95-compatibility-verification/95-04-SUMMARY.md:22`
**Issue:** The body's deviation 2 now has a correction note. The frontmatter `key-decisions` entry still says "The second cycle may send one request fewer than the first (the tag list is cached for an hour)". That diagnosis is wrong, as WR-01 and this commit establish, and the rule no longer works that way. Tooling and readers that scan the frontmatter, such as milestone audits and later phase context, will pick up the stale decision. This is planning text only; there is no code effect.
**Fix:** Change the entry to something like: "Rule 2 requires the second cycle to send at least as many requests as the first (the burst fixture has no tag, so nothing is cached between cycles; corrected 2026-12-10, 95-REVIEW-FIX11 WR-01)".

### IN-02: No real run has shown equal cycle counts on this head yet

**File:** `tests/compat/burst.py:113-119`, with `tests/compat/test_direct_and_apikey.py:264-337`
**Issue:** The trace in (1) shows that both cycles should send three timed requests. The only empirical evidence for the cycle shape is still the 95-04 run, which counted 4 against 3 with the probe included. Commit 2632b7b1 is not on the remote (`git branch -r --contains` is empty), so the compat matrix has not run the strict rule with the untimed probe. If the trace has missed something, the burst test would fail on rule 2 in CI, not let a defect through. That is a safe failure, but it would block the phase.
**Fix:** No code change. As the FIX11 disposition already says, confirm on the next compat-matrix run that both burst modes pass. The test's `burst[...]` log line reports the cycle gap but not the per-cycle counts. If rule 2 ever fails there, its message gives both counts. Optionally, add the two cycle lengths to that log line so a passing run also records 3/3 as evidence.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-10T05:09:03Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-10)

- **IN-01 (stale 95-04 frontmatter key decision):** fixed in the same commit as this report.
- **IN-02 (strict rule 2 not yet run in Docker):** to be answered by CI on the pushed head, where compat-matrix must pass both burst modes. Adding cycle counts to the log line goes to the backlog under the stopping rule.
