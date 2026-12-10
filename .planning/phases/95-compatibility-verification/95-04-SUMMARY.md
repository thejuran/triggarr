---
phase: 95-compatibility-verification
plan: 04
subsystem: testing
tags: [compat, api-key, basic-auth, scheduler, bcrypt, burst]
requires: [95-01, 95-03]
provides:
  - "tests/compat/test_direct_and_apikey.py: API-key, Basic and cycle-during-burst checks on the built image"
  - "tests/compat/burst.py: timing constants, cycle splitting, completion parsing, evaluate_burst"
  - "tests/test_compat_burst.py: 35 no-Docker tests of the burst rules and their negative controls"
  - "tests/compat/fixtures/triggarr-compat-burst.toml: one-minute search interval on the stand-in media app"
affects: [95-08]
key-files:
  created:
    - tests/compat/test_direct_and_apikey.py
    - tests/compat/burst.py
    - tests/test_compat_burst.py
    - tests/compat/fixtures/triggarr-compat-burst.toml
  modified: []
key-decisions:
  - "A wrong form sign-in is judged by 200 (flows.COUNTED), a wrong Basic attempt by 401; BurstSample carries wrong_credentials_status"
  - "The second cycle must send at least as many requests as the first (corrected 2026-12-10, 95-REVIEW-FIX11 WR-01: the earlier one-request allowance was the uncounted startup probe, not a cached tag list)"
requirements-completed: [COMPAT-02]
completed: 2026-12-02
---

# Phase 95 Plan 04: API-key, Basic and the scheduler during a sign-in burst Summary

On the built image, API-key and Basic clients work with no Origin or Referer, the Basic sign-in limit answers 429 on the eleventh wrong attempt, and the next scheduled search cycle starts within about 0.04 s of its due time and completes about 0.3 to 0.5 s after it while a burst of real bcrypt checks runs, on both the sign-in form and Basic.

## Commits

- 31c646c1 `test(95-04)` burst rules and their negative controls (Task 2, RED: collection error, module missing)
- a1ebc890 `test(95-04)` burst verdict function (Task 2, GREEN, 30 passed)
- a9b68c17 `test(95-04)` API-key and Basic clients on the built image (Task 1, 7 passed on first run)
- 85d11ff7 `test(95-04)` burst rules for form answers and the cached request (RED, 4 failed)
- 85c580e9 `test(95-04)` burst verdict judges form answers and allows the cached request (GREEN, 35 passed)
- 0deca006 `test(95-04)` scheduled cycle completes on time during a hashing burst (Task 3)

No file under `triggarr/` and none of the shared compat files (conftest, envs, flows, proxies) was changed; the own-commit check printed 0.

## Verification (observed)

- `uv run pytest tests/test_compat_burst.py`: 35 passed in 0.05 s. `uv run ruff check triggarr/ tests/`: all checks passed. `uv run pytest tests/ -x -q`: 4774 passed, 1 skipped.
- Task 1 tests, first run of the module before the burst test existed: 7 passed in 15 s.
- Task 3 gate on `triggarr:local` rebuilt from the current tree (image ID checked through EXPECTED_IMAGE_ID): `9 passed in 185.70 s`, 0 failed, 0 errors, 0 skipped.
- Cleanup scoped to the recorded session (id 8a8b84652790, the full-module run with `E2E_SESSION_RECORD`): 0 containers and 0 networks with its label. After the last run no `triggarr-ci-compat` container remained. Teardown logs "network not found" warnings, which only mean the ordered teardown had already removed them.
- Not run here and only in CI: the CI job that invokes this package with the browser image pins; Chromium is not used by this module.

## Calibration (research assumption A7): three local runs per mode

Every run: cycle 1 and 2 grade `nothing_needed`, duration 0.0 s (the stand-in has empty queues); health always 200.

| Run | Mode | Gap between cycle starts | Due time to completion seen | Health median / worst | Burst answers (all wrong-credentials answer) | Control (200 answers) |
|-----|------|--------------------------|-----------------------------|-----------------------|-----------------------|-----------------------|
| 1 | forms | 60.04 s | 0.49 s | 0.008 / 0.037 s | 231 (200s) = 6.6/s | 0.219 s = 913/s |
| 1 | basic | 60.03 s | 0.31 s | 0.007 / 0.014 s | 260 (401s) = 7.4/s | 0.097 s = 2062/s |
| 2 | forms | 60.04 s | 0.34 s | 0.009 / 0.145 s | 202 = 5.8/s | 0.247 s = 810/s |
| 2 | basic | 60.04 s | 0.38 s | 0.008 / 0.036 s | 246 = 7.0/s | 0.071 s = 2817/s |
| 3 | forms | 60.04 s | 0.35 s | 0.008 / 0.012 s | 240 = 6.9/s | 0.264 s = 758/s |
| 3 | basic | 60.04 s | 0.31 s | 0.007 / 0.016 s | 261 = 7.5/s | 0.102 s = 1961/s |

The burst runs at 6 to 7.5 answers per second against 760 to 2800 for the no-hash control, a factor of more than 100 (the rule needs 3). That is about 130 ms per hash on two threads, inside the 1,400 ceiling and far above the 30 minimum. Every constant has wide margin; none was changed. The `/health` check never exceeded 0.15 s during a burst.

## Reproduced items

None. No test was marked xfail.

## Urgent items fixed

None. The urgent stop did not trigger and no 95-04-URGENT.md exists. Observed on the built image: a wrong API key is refused (401, or 302 to `/login?next=...` with a browser Accept, and 401 on a state-changing request); wrong or missing Basic credentials get 401 with `WWW-Authenticate: Basic`; no cross-site log line appeared for key or Basic clients.

## Deviations from Plan

**1. [Rule 1 - Bug in plan] A wrong form sign-in is answered 200, not 401**
- **Found during:** Task 3 first run (burst answers `{'200': 246}`), after the carry-forward from 95-03
- **Issue:** Plan rules 5 and 6 say every burst and control answer is 401. For the sign-in form the product re-renders the sign-in page with 200; 401 holds only for Basic.
- **Fix:** `BurstSample.wrong_credentials_status` (default `"401"`); rules 5 and 6 compare against it; the test passes `flows.COUNTED` for forms. Unit tests for the form case and for a form sample judged as Basic were added (RED first). The rules themselves (all answers equal that code, count bounds, ceiling, 3x slowdown vs control) are unchanged.
- **Cost if wrong:** If the product later answers a wrong form sign-in differently, the burst test fails loudly rather than passing hollow.
- **Commits:** 85d11ff7, 85c580e9

**2. [Rule 1 - Bug in plan] The second cycle sends one request fewer than the first**
- **Found during:** Task 3 first run (rule 2: 3 requests against 4)
- **Issue:** The first cycle fetches the tag list, which is cached for an hour (`_TAG_CACHE_TTL_SECONDS`, triggarr/search/scheduler.py), so the second cycle legitimately skips one request. Rule 2 as written ("at least as many") would fail with no defect.
- **Fix:** Rule 2 now requires the second cycle to send at least the first's count minus `CYCLE_CACHED_REQUESTS_MAX = 1`; a cycle two short is still rejected (test added). A cycle that starts and hangs is still caught by rule 3.
- **Cost if wrong:** A cycle that dropped exactly one real request would pass rule 2; rule 3 (completion, grade, duration) still applies.
- **Commits:** 85d11ff7, 85c580e9
- **Correction (2026-12-10, 95-REVIEW-FIX11 WR-01):** the diagnosis above was wrong. The burst fixture configures no tag, so no cycle fetches the tag list; the fourth request in the first cycle was the app's startup `system/status` connection check, which joined cycle 1. After the stand-in stopped timing connection checks (Greptile 4867563311), the allowance was removed: rule 2 again requires the second cycle to send at least as many requests as the first.

**3. [Rule 3 - Blocking] The burst application is started with `open_net` and `open_app_on`, not `app_factory.start`**
- **Found during:** Task 3 design
- **Issue:** `app_factory.start` blocks through first-run setup before returning, so the moment cycle 1 began (needed for the due time on the runner's clock) would be known only seconds late.
- **Fix:** A background poller of the stand-in (`_StubWatcher`, 0.1 s interval) starts before the application and records when the first request arrived; the due time is that plus 60 s. `envs.py` is unchanged. Trust is still exactly the environment's client address (`trust_client=True`; no `*`).
- **Cost if wrong:** None for later plans.
- **Commit:** 0deca006

**4. [Minor] `test_wrong_api_key_is_not_accepted` also checks a wrong key on a state-changing request (401)**, as a cheap extra on the pinned behavior.

**5. Process note:** one edit of `tests/test_compat_burst.py` was made through a short Python script in Bash rather than the Edit tool; the hook did not block it and the result was verified by the test run.

## Assumption Drift (advisory)

- **Found during:** Task 3. **Planned:** every wrong sign-in is a 401 and cycle 2 repeats cycle 1's request count. **Actual:** the form answers 200, and cycle 1 has one extra cached-tag request. **Why:** see deviations 1 and 2. **Cost if wrong:** low; both are pinned by unit tests.

## Notes for later plans

- The stand-in returns empty queues, so cycles finish in 0.0 s with grade `nothing_needed`; the on-time and same-result rules are checked against that, not against a cycle that does work.
- The burst test takes about 85 s per mode; the module takes about 3 minutes in total.
- Basic mode counts a wrong username as an attempt but does not hash it (D-02), so only the configured account name exercises the password check; the control uses `nobody`.

## Known Stubs

None.

## Threat Flags

None. The only state-changing request used is `POST /settings/security` and the regenerate call on a disposable application; the API key and cookies are registered with the sensitive-value registry when read and are never printed.

## Self-Check: PASSED

The four created files exist and the six commits above are on `phase-95-compatibility-verification`.
