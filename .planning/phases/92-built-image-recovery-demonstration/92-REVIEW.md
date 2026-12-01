---
phase: 92-built-image-recovery-demonstration
reviewed: 2026-12-01T01:00:35Z
depth: standard
head: 7ac9054be2062ec75956ff5bafe8faa2dc47e4e2
pr: 69
previous_head: b8f3655f90a74fe6f2982c60b14cc681b8ad4312
diff_base: 03a0246bfa05f7c06c895620fd1c6c55b097bbd8
files_reviewed: 6
files_reviewed_list:
  - docs/ci-negative-demonstrations.md
  - tests/harness/fixtures/stage_v9_blocked_db.py
  - tests/harness/image_smoke.py
  - tests/harness/stack.py
  - tests/test_ci_harness_stack.py
  - tests/test_image_smoke_recovery.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 92: Code Review Report (PR #69 head `7ac9054b`, review after fixes)

**Reviewed:** 2026-12-01T01:00:35Z
**Head:** `7ac9054be2062ec75956ff5bafe8faa2dc47e4e2` (PR #69)
**Previous reviewed head:** `b8f3655f90a74fe6f2982c60b14cc681b8ad4312` (snapshot `92-REVIEW-b8f3655f90a7.md`)
**Diff base:** `03a0246bfa05f7c06c895620fd1c6c55b097bbd8`
**Depth:** standard
**Files Reviewed:** 6
**Status:** issues_found (info only; no critical, no warnings)

## Summary

This is a review after fixes. Since `b8f3655f`, one commit changed source: `bd26d866`. The head commit `7ac9054b` is planning only. `bd26d866` makes two changes:
- It raises `_STATE_REWRITE_TIMEOUT` in `tests/harness/image_smoke.py:61-65` from 30 s to 150 s and adds a comment.
- It adds `test_state_rewrite_wait_covers_a_failed_first_search_cycle` (`tests/test_image_smoke_recovery.py:953-968`).

The change fixes Greptile 4747168825. I also re-read the full file set. The other four files did not change since `b8f3655f`.

**The 150 s bound holds against the real code.** I traced the path from start to the state save:
- **Request timeout.** The scheduler builds the long-lived client with `timeout=settings.general.request_timeout` (`scheduler.py:887-892`). The default is 30.0 (`models/config.py:147`), and the fixture `triggarr-ci.toml` does not override it. `ArrClient` passes it as `httpx.Timeout(30)` (`clients/base.py:130`). In the installed httpcore, `anyio.connect_tcp`, which includes the DNS lookup, runs inside `anyio.fail_after(connect_timeout)` (`httpcore/_backends/anyio.py:114-115`). So slow or failing DNS is cut off at 30 s per attempt.
- **Retry.** `_request_with_retry` (`base.py:137-172`) makes one attempt, sleeps 2 s, makes one retry, then re-raises. One failing GET is therefore at most 30 + 2 + 30 = 62 s.
- **Cycle abort.** Lifespan seeds `radarr.ci-stub` into the recovered default state (`scheduler.py:790-797`), so `run_radarr_cycle` does not return early at `engine.py:1105-1107`. The fixture leaves `search_missing_count` and `search_cutoff_count` at their defaults of 5 (`config.py:66-67`), so both queues are active. `_fetch_wanted_queues` (`engine.py:806-860`) fetches the active missing queue first without a try block. That failure propagates to the abort block (`engine.py:1123-1129`), which marks the instance unreachable and returns the state. It does not raise. So the real worst case is one failing fetch, about 62 s.
- **Save.** No exception reaches `_run_one_cycle`, so it falls through to `save_state` (`scheduler.py:534-537`). Note that the save is skipped only when the cycle itself raises (`:518-520`). The abort path above returns normally, so the rewrite does happen.
- **When the wait starts.** The job is scheduled with `next_run_time=now` and `scheduler.start()` follows immediately (`scheduler.py:984-1002`), so the default 1 s misfire grace is not a risk. Step F starts the 150 s wait only after health, setup-closed, login and dashboard (`image_smoke.py:344-349`). By then the cycle has been running for that whole time, so the effective margin is larger than 150 − 62.
- **Startup validation** (`startup.py:154-160`) uses the client default of 30 s, not `request_timeout`. It makes one attempt only and runs before the server listens, so it counts against `_RECOVERY_HEALTH_TIMEOUT` (90 s), not the rewrite wait. It does not affect this fix.

**The new test does catch a regression.** I set `image_smoke._STATE_REWRITE_TIMEOUT` to different values in-process and ran the test function:

| Value | Result |
|---|---|
| 30.0 (old value) | fails |
| 123.0 | fails |
| 124.0 | passes |
| 150.0 | passes |

It also fails if the fixture or `GeneralConfig` raises `request_timeout` above about 36 s. It does not track the retry count or the 2 s delay (IN-02). Its arithmetic models two fetches, but the code can reach at most one (IN-01). That makes the bound about 2× conservative, which is harmless.

**Job budget.** I checked whether 150 s per value could push the `image-smoke` job past its `timeout-minutes: 15` (`.github/workflows/ci.yml:251`) in the slow-DNS case the fix assumes. Each of the 9 step F starts and 6 step G starts would add about 30 s of startup validation. The step F cycles overlap with that time. The total stays roughly 9-11 minutes. That is under the job limit, so I raise no finding. Step G's 60 s exit wait also still covers a 30 s startup validation plus the migration failure.

Evidence at this head (`7ac9054b`):
- `uv run pytest tests/ -x -q`: 4086 passed, 1 skipped.
- `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py`: 150 passed.
- `uv run ruff check tests/harness/ tests/test_ci_harness_stack.py tests/test_image_smoke_recovery.py`: clean.
- `gsd-tools verify conventions --check` on the changed Python files: no findings.

I did not run the Docker smoke. The fix only makes the positive wait longer. Recipe 6's expected failure is `state-recovery-crash`, which comes before the rewrite wait, so it is unaffected. A defect where the state stays a non-object would now be reported after 150 s instead of 30 s, but it is still reported. By D-03's "materially change" condition, Recipes 6 and 7 do not need repeating. The owner's Recipe 1 ruling stands (`92-HUMAN-UAT` item 3).

I did not repeat items already deferred in `.planning/backlog/MAINTENANCE.md` under the three "Phase 92" sections. That includes all four Info items from the `b8f3655f` review.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The new comment and test docstring say the cycle fetches both wanted queues, but it can fetch at most one before it aborts

**File:** `tests/harness/image_smoke.py:61-64`; `tests/test_image_smoke_recovery.py:954-958`, `:966-967`
**Issue:** The constant's comment says the cycle "can spend two attempts ... plus a 2 s retry delay on each wanted-queue fetch". The test docstring says "allow both queues", and the test computes `required = 2 * per_fetch` (124 s). In `_fetch_wanted_queues` (`triggarr/search/engine.py:839-842`), active queues are fetched first with no try block, so the first active fetch that fails aborts the cycle. An inactive queue is fetched only after every active fetch has succeeded. That cannot happen while the host is unreachable. Two failing fetches would need both queues inactive, which `InstanceConfig` rejects for an enabled instance (`triggarr/models/config.py:134-135`). The fixture uses the defaults (5/5), so the real worst case is one fetch, about 62 s. The bound is safe, just 2× generous. The stated reasoning is wrong, though. A maintainer who trusts it could misjudge how much room is left, for example when changing the retry policy or the fixture's queue counts.
**Fix:** Correct the reasoning and keep the generous ceiling on purpose, for example:
```python
# state.json is rewritten by the first search cycle's save. With the fixture's *arr unreachable, the first
# active wanted-queue fetch fails (one attempt of request_timeout, a 2 s delay, one retry) and aborts the
# cycle before the save, ~62 s worst case. 150 s is a deliberate ~2x margin (Greptile 4747168825).
```
In the test, use `required = per_fetch` with an explicit margin, such as `assert 2 * required <= ...`. Name the margin as a margin rather than "both queues".

### IN-02: The test pins `request_timeout` but hard-codes the retry policy it models

**File:** `tests/test_image_smoke_recovery.py:966` (models `triggarr/clients/base.py:146-160`)
**Issue:** `per_fetch = 2 * timeout + 2.0` copies two facts from `_request_with_retry` as literals: exactly one retry and a 2 s `asyncio.sleep(2)`. The docstring says "If request_timeout or the fixture changes, this bound moves with it". That is true only for the timeout. If the client gained a second retry or exponential backoff, the real worst case could pass 150 s while this test still passes. That is the same failure Greptile flagged, and nothing would warn about it. Today it is still covered, because the 2× slack from IN-01 would absorb one extra retry.
**Fix:** Either expose the delay and retry count as module constants in `triggarr/clients/base.py` and read them in the test, or narrow the docstring to say only `request_timeout` is tracked and name `ArrClient._request_with_retry` as the other input to re-check when it changes.

## Original vs. refreshed findings

Compared against `92-REVIEW-b8f3655f90a7.md` (head `b8f3655f`).

| Original (b8f3655f) | Severity | Status at 7ac9054b | Notes |
|---|---|---|---|
| IN-01: `HarnessSession` and module docstrings say a failed create is never recorded | Info | Deferred (backlog) | Unchanged; owner stopping rule at `b8f3655f`. Not repeated. |
| IN-02: test comment "125 ... no container was created" contradicts the new test | Info | Deferred (backlog) | Unchanged; not repeated. |
| IN-03: step G per-attempt "touched" message; half the condition can never be true | Info | Deferred (backlog) | Unchanged (`image_smoke.py:506-509`); not repeated. |
| IN-04: `docker run` failure in A/B/C/G is reported only as `unexpected-error CalledProcessError` | Info | Deferred (backlog) | Unchanged; not repeated. |
| Greptile 4747168825 (P2): slow DNS can make step F's 30 s state-rewrite wait fail a correct image | P2 (Greptile) | **Fixed** (`bd26d866`) | The 150 s ceiling covers the real worst case (about 62 s; traced above). The new test fails at the old 30 s value and passes at 150 s. |
| Codex `codex:b8f3655f90a7:a1:F001` (executed plans describe post-run registration) | Medium (Codex) | Deferred (backlog) | Plan text only; not in this file set. |
| — | — | New: IN-01 | The comment and test say "both queues", but the abort path allows one fetch. The bound is conservative and the reasoning is wrong. |
| — | — | New: IN-02 | The test hard-codes the retry count and delay, so a retry-policy change would not be caught. |

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-01T01:00:35Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
_Head: 7ac9054be2062ec75956ff5bafe8faa2dc47e4e2 (PR #69)_
