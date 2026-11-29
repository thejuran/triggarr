---
phase: 90-removed-instance-pending-search-lifecycle
reviewed: 2026-11-19T00:00:00Z
iteration: 4
reviewed_head: db2f6b0804cfd18954731533c5b61b2595e3e9db
diff_base: 4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd
depth: standard
files_reviewed: 13
files_reviewed_list:
  - triggarr/db.py
  - triggarr/search/scheduler.py
  - triggarr/tracking.py
  - triggarr/web/routes.py
  - triggarr/templates/partials/activity_rail.html
  - triggarr/templates/partials/history_results.html
  - tests/test_attribution_disclosure.py
  - tests/test_config_dir.py
  - tests/test_db.py
  - tests/test_removed_instance_lifecycle.py
  - tests/test_scheduler.py
  - tests/test_tracking.py
  - tests/test_web.py
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 90: Code Review Report (PR #65 head)

**Reviewed:** 2026-11-19
**Reviewed head:** db2f6b0804cfd18954731533c5b61b2595e3e9db (diff base 4c9abdae; last code commit 22b99325, later commits are planning and evidence only)
**Depth:** standard
**Files Reviewed:** 13
**Status:** issues_found (Info only)

## Summary

This pass reviewed the full Phase 90 diff (`4c9abdae..db2f6b08 -- triggarr/ tests/`) on the PR head, not only the last fix round. It covered:

- the shared pending rule (`_PENDING_SQL` / `_NOT_PENDING_SQL`) and every query that now uses it: the pending cap, the prune, `get_trackable_entries`, and the Legacy predicate;
- both close-out functions, the rollback, retire and replace helpers, and the detail CASE fragment;
- the startup orphan sweep and where it sits in the lifespan (after `init_db`, `migrate_from_state` and the cutover, before `app.state.db` is published);
- queued-work revalidation in `make_search_job` and `search_now`;
- Radarr/Lidarr selection and credit by stable ID in `tracking.py`;
- close-out wiring in `remove_instance` and `save_settings`, including the cancellation and retired-connection paths;
- the History and activity-rail templates;
- the new and changed tests.

Checks run on the reviewed head:
- `uv run ruff check triggarr/ tests/` is clean.
- The seven affected test modules give 598 passed.
- The conventions check (`verify conventions --check`) on the four changed source files returns no findings.

Verified points:

- **The startup connection replacement is safe.** The lifespan rebinds the local `db` before `app.state.db = db`. Shutdown closes `app.state.db`, and failed-startup cleanup closes the local, so a connection replaced at startup is the one that gets closed. A connection replaced by a route is swapped into `app.state.db` while `search_lock` is held. Every lock-holding consumer (`make_search_job`, `_run_one_cycle`, `run_tracking_check`) reads `app.state.db` at call time, so none of them can use the retired connection.
- **All pending searches are now written by revalidated callers.** `insert_search_entry` is reached only through the engine, and the engine is reached only through `_run_one_cycle`. Its two callers (`make_search_job` and `search_now`) both revalidate inside the lock. `refresh_counts` writes no search history (see SA-01).
- **Stable IDs reach Radarr and Lidarr rows.** The engine has passed `instance_config.id` for all three apps since Phase 81, at `engine.py:1183/1211/1493/1538/1796/1824`. Radarr/Lidarr rows written after v10 therefore carry a stable ID. The sweep closes only rows that v10 could not associate, which matches A1.
- **The templates render the new outcome safely.** No user content is passed through `| safe`. The new filter value round-trips through `urlencode`. History's `searched` filter (`COALESCE(outcome,'searched') IN (...)`) does not match `instance_removed` rows. Closed rows are never shown as Legacy, because `is_legacy` only applies to pending rows.
- **SQL is safe.** The f-string fragments are module constants. Every value is a bound parameter.
- **Logging stays redacted.** Failure lines use `_sanitize_exc` or type names only. The close-out success line and the sweep's per-app lines contain only the app label, the display name and counts.

The items already recorded are not raised again: the earlier rounds' dispositions, the owner rulings (SA-01 D-06, SA-02, A1) and the "Phase 90 review leftovers" backlog entry (the partial-with-NULL-detail test gap, the positional `?` fragment, the 90-07 plan check). None of them turned out worse than recorded. No blocker or warning was found. One new Info note follows, plus one item set aside.

## Structural Findings (fallow)

No structural pre-pass was provided.

## Narrative Findings (AI reviewer)

## Info

### IN-01: In production, a removal request that is cancelled while its settings write runs never closes out its pending searches

**File:** `triggarr/web/routes.py:1378-1401` (close-out call in `remove_instance`); compare `routes.py:1082-1112` (`_close_removed_client`) and `routes.py:1053-1079` (`_await_claimed_write`)
**Issue:** If the request is cancelled after its settings write has been claimed, `remove_instance` stores the cancellation in `cancelled`, waits for the write, applies the removal, and then still calls `close_out_removed_instance_searches`. In production every request passes through three `BaseHTTPMiddleware` layers. Their anyio cancel scopes deliver the cancellation again at every await; `routes.py:1087` documents this. So the close-out's first `await db.execute(UPDATE ...)` is always cancelled. The function then rolls back correctly and re-raises, and the route holds that cancellation.

On this path the close-out is therefore skipped every time, not just occasionally. The two other post-commit steps (finishing the write, closing the client) are explicitly run through a shield so they finish under this kind of cancellation. The close-out is the only post-commit step that is not. Nothing is corrupted, and the startup sweep closes the rows at the next restart, as the code comment says. Until then, the removed instance's searches stay in History and the activity rail as `searched` (pending), with nothing left to resolve them. On a long-running container that can last weeks.

The trigger is rare: the request has to be cancelled during the write, which mostly happens at shutdown. That is why this is Info. No test covers close-out under the middleware stack: `test_remove_instance_cancelled_through_middleware_stack_still_closes_client` checks only the client close.
**Fix:** Run the close-out the same way as the other post-commit steps. One option is to wrap it in the existing shield-until-done pattern (`_run_to_completion`-style), so it finishes even while the cancellation is being re-delivered. The lock is already held across it, so holding it a little longer changes nothing. If the current behavior is kept, extend the middleware-stack test to assert that the rows stay pending and are closed by the next sweep, and reword the comment from "a close-out that failed or was interrupted" to say that a cancelled removal always leaves this to the startup check. This would fit with the backlog item that unifies the wait loops.

## Set aside (needs ruling)

### SA-01: A queued "Refresh counts" for a just-removed instance still runs, and can fail with a server error

**Where:** `triggarr/web/routes.py:1568-1636` (`refresh_counts`); `triggarr/search/engine.py:1901` (`ist = state["radarr"][instance_name]`)
**Why excluded:** 90-07 deliberately left `refresh_counts` out of scope, and 90-VERIFICATION records it as Info: it writes no search history, so it cannot create or credit a pending search. The behavior predates this phase.
**Effect if left as is:** The recorded note is accurate about search history, but it understates what the user sees. Like `search_now` before this phase, `refresh_counts` reads its client and configuration before waiting for `search_lock` and does not check them again. Suppose a refresh is queued behind a Remove Instance for the same instance. `remove_instance` has already removed `triggarr_state[app][instance]`, so `ist = state["radarr"][instance_name]` (and the Sonarr/Lidarr equivalents) raises `KeyError`. That is outside the route's narrow catch, so the user gets a 500 instead of the card. If the removal came from Save Settings instead, the state entry is kept, and the refresh may contact the removed server through a client that is about to be closed. That contradicts the spirit of D-10 ("removal adds no network step"). The trigger is a narrow race: a Refresh click while a removal holds the lock.
**Needs:** Owner ruling: either add the same `_revalidate_queued_instance` check to `refresh_counts` (one call, returning the existing "Instance not enabled" answer), or accept it and widen the 90-VERIFICATION note to mention the 500.

---

_Reviewed: 2026-11-19_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (owner, 2026-11-19)

- **IN-01:** accepted as nonblocking debt and recorded in `.planning/backlog/MAINTENANCE.md` ("Phase 90 PR #65 head review leftovers", item 1). Info-level, below the stopping rule's critical/warning bar; the next startup sweep closes the rows.
- **SA-01:** accepted as nonblocking debt and recorded in `.planning/backlog/MAINTENANCE.md` (same entry, item 2). PR #65 ships without the `refresh_counts` revalidation.
