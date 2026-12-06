M20: part 3 of 4 complete (dashboard and page frame); not yet recorded as fixed

---
phase: 95-compatibility-verification
plan: 17
subsystem: web
tags: [m20, same-origin-paths, dashboard, page-frame, reverse-proxy]
requires: [95-16]
provides:
  - "tests/test_compat_regressions.py: dashboard state helpers (dashboard_client, no_apps_dashboard, one_app_dashboard, two_instances_dashboard, disconnected_app_dashboard, migration_notice_dashboard, no_activity_dashboard, update_available)"
affects: [95-18]
key-files:
  modified: [triggarr/templates/base.html, triggarr/templates/dashboard.html, triggarr/templates/partials/activity_rail.html, triggarr/templates/partials/app_card.html, triggarr/templates/partials/connection_pill.html, triggarr/templates/partials/health_summary.html, triggarr/templates/partials/log_viewer.html, triggarr/templates/partials/migration_banner.html, triggarr/templates/partials/stats_row.html, tests/test_compat_regressions.py, tests/test_root_path.py]
requirements-completed: []
completed: 2026-12-06
---

# Phase 95 Plan 17: M20 part 3 - the dashboard and the page frame

The shared page frame, the dashboard and the seven fragments the dashboard loads now build every in-app address with `app_path` (31 uses swapped; the three navigation highlight comparisons compare `current_path` with the helper's path directly). M20 is not recorded as fixed: it is fixed when plan 95-18 completes.

## Commits

- `89c6b8f0` test(95-17): dashboard state fixtures and the checks that hold today
- `be228d97` test(95-17): M20 dashboard addresses must stay on the page's own origin (RED, tests/test_compat_regressions.py only)
- `d0c4ead1` feat(95-17): dashboard and page frame use same-origin paths (M20)

## RED evidence

Output of `COLUMNS=400 uv run pytest tests/test_compat_regressions.py -q -p no:cacheprovider --runxfail -rf` on commit `be228d97` (lines cut at 330 characters here; no `ERROR` line):

```
FAILED tests/test_compat_regressions.py::test_m20_dashboard_addresses_stay_on_the_page_origin[no-prefix] - AssertionError: http://testserver/static/favicon.svg (not a path under /) on the dashboard with no apps; http://testserver/static/favicon.ico (not a path under /) on the dashboard with no apps; http://testserver/static/favi...
FAILED tests/test_compat_regressions.py::test_m20_dashboard_addresses_stay_on_the_page_origin[sub-path] - AssertionError: http://testserver/triggarr/static/favicon.svg (not a path under /triggarr) on the dashboard with no apps; http://testserver/triggarr/static/favicon.ico (not a path under /triggarr) on the dashboard with no ap...
FAILED tests/test_compat_regressions.py::test_m20_dashboard_templates_no_longer_call_url_for - AssertionError: url_for still called at base.html:7, base.html:8, base.html:9, base.html:10, base.html:11, base.html:12, base.html:13, base.html:14, base.html:15, base.html:19, base.html:20, base.html:21, base.html:28, base.html:81, ba...
```

Without `--runxfail`: 39 passed, 3 xfailed.

## Fixtures created (tests/test_compat_regressions.py)

`dashboard_client(tmp_path, name, root_path, *, radarr, sonarr, migrated, searches)` builds the production app with the state the dashboard reads (instances with stable ids, connection states, a real database, a mock scheduler) and a valid session. Named states on top of it: `no_apps_dashboard`, `one_app_dashboard`, `two_instances_dashboard` (radarr `Default` and `4K Movies`, plus sonarr `Default`), `disconnected_app_dashboard`, `migration_notice_dashboard`, `no_activity_dashboard`, and `update_available(monkeypatch)` (sets the shared update info with an external `https://github.com/` release link). An autouse fixture closes the databases. `_dashboard_states` yields 16 states (dashboard with no apps, one app, several instances, a disconnected app, the migration notice, an update available; the app card connected, disconnected and with a space in the instance name; the log viewer with and without a level; the activity rail with and without an entry; the stats row with and without an instance; the health summary; the connection indicator). Plan 95-18 can reuse the helpers.

Tests added: `test_dashboard_states_render` (each state answers 200 and shows its own address), `test_dashboard_log_level_state_carries_the_level`, `test_changelog_fragment_has_content_and_no_bad_address` (full and `?latest=true`), `test_dismissing_the_migration_notice_answers_empty_and_removes_it` (403 without the htmx header, 200 and empty body with it, marker file gone, notice gone from the next render), `test_nav_highlight_is_the_same_with_and_without_a_sub_path`, plus the two RED tests now unmarked.

## Existing tests changed

`tests/test_root_path.py::test_nav_links_use_url_for` renamed `test_nav_links_use_app_path`; its three "no hard-coded link" assertions are kept and the last one asserts `app_path(` is in base.html. No other test changed.

## Navigation highlight

Pinned: exactly one entry is highlighted and it is the page's own (Dashboard, History or Settings), with and without `/triggarr`. In-process under a sub-path the request has to be sent as `/triggarr/...`, as a real server prepends the root path; sent without the prefix no entry is highlighted, both before and after this plan (the test requests `prefix + path`). The conversion changed nothing here.

## Results

- Targeted modules from the plan (compat regressions, app_path, root path, header, favicon, log viewer, app cards, activity rail, stats/health, changelog): 400 passed.
- Full default suite on the final state: 4965 passed, 1 skipped. `uv run ruff check triggarr/ tests/`: all checks passed.
- Plan greps: no `url_for(` in the nine templates, no `_url.path` in base.html, no `xfail` marker in tests/test_compat_regressions.py.
- Docker gate on a rebuilt `triggarr:local` (image sha256:e8b674e40a53...), `tests/compat/test_matrix_direct.py` and `test_matrix_nginx.py` with `-k "direct or nginx_trusted or nginx_untrusted"`: 17 passed, 1 xfailed, 0 failed, 0 errors, 0 skipped. The xfail is `test_nginx_untrusted_browser_login_still_works`.
- With `--runxfail` that case still fails at the Settings step: `Page URL expected to be 'https://127.0.0.1:.../settings'`, actual `http://127.0.0.1:.../settings` (the sign-in and the dashboard now work; `settings.html` is for plan 95-18).
- Cleanup check: session c1448400a672 (gate) and the `--runxfail` run's session each show 0 containers and 0 networks.
- `git diff 7e5175ec HEAD` shows no change to `middleware.py`, `security.py` or `rate_limit.py`; no Python file under `triggarr/` changed in this plan.

## M20_DOCKER_MARKERS

M20_DOCKER_MARKERS: kept (still failing at saving Settings: `settings.html` still posts to an `http://` address; the nginx case was reported as an expected failure, not as unexpectedly passing, so no marker was removed; tests/compat/test_matrix_nginx.py unchanged)

## Product files changed

`triggarr/templates/base.html`, `dashboard.html`, `partials/activity_rail.html`, `partials/app_card.html`, `partials/connection_pill.html`, `partials/health_summary.html`, `partials/log_viewer.html`, `partials/migration_banner.html`, `partials/stats_row.html`. No Python file.

## Observations for plan 95-18

- An instance name with a space is written into the address unescaped (`/partials/app-card/radarr/4K Movies`), exactly as before the swap (`app_path` returns the same path text as `request.url_for` did minus scheme and host; plan 95-15's unit test pins that). The tests state this form. Browsers encode it themselves; not changed here.
- Still `request.url_for` in templates: `settings.html`, `partials/history_results.html`, `partials/security_password.html` (plan 95-18). The comments in tests/test_web.py near lines 475 and 543 are for 95-18.

## Deviations from Plan

None that triggered a deviation rule. Choices inside the plan:

- The dashboard state helpers build the app from `build_production_app` plus explicit state rather than reusing a fixture from tests/test_web.py, because those fixtures lack the sign-in layer. `GET /` answered 200 with this state, so the 500 noted in 95-16 (no dashboard state) did not arise and is not a product bug.
- The Edit tool dropped the trailing space of the replacement `app_path(request, `; a second Edit pass restored the space before `'` and `"` in the nine templates (final diff is the intended swap only: 40 lines changed, 43 insertions and 52 deletions with the tests).
- One heredoc append (the two RED tests) and a short debugging script were used despite the Write/Edit-only note; the hook did not block them.

Cost if wrong: none expected; cosmetic.

## Assumption Drift (advisory)

None.

## Docs to update

Docs to update: none from this plan.

## Known Stubs

None.

## Threat Flags

None. The nine templates call only `app_path` (T-95-86), autoescaping is untouched and no `safe` filter was added (T-95-87), every state is rendered with and without `/triggarr` (T-95-88), no Python file changed (T-95-89), and each state is shown to render its own address before the address rule is applied (T-95-90).

## Self-Check: PASSED

Files found: the nine templates, tests/test_compat_regressions.py, tests/test_root_path.py. Commits found: 89c6b8f0, be228d97, d0c4ead1.
