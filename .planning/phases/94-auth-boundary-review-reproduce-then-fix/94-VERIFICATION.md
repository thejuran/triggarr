---
phase: 94-auth-boundary-review-reproduce-then-fix
verified: 2026-12-02T04:30:00Z
status: human_needed
score: 5/5 roadmap success criteria verified locally (CI and Phase 95 evidence still outstanding, listed below)
has_blocking_gaps: false
overrides_applied: 0
verified_head: 61968a2d
last_code_change: 604d19b7 (later commits change only docs, planning files and one docs test)
deferred:
  - truth: "R11: the `/login/` slash redirect builds an absolute Location from the Host header; behind a Host-rewriting or HTTPS-terminating proxy it may point at the wrong address"
    addressed_in: "Phase 95"
    evidence: "94-VERDICTS.md row R11 is `needs deployment evidence`, settled by COMPAT-03 (nginx with Host rewriting); Phase 95 goal: reverse-proxy access proven on the built image"
  - truth: "R3 and R7 confirmed behind a real reverse proxy (sub-path deployment; nginx with and without Host rewriting)"
    addressed_in: "Phase 95"
    evidence: "94-VERDICTS.md rows R3 and R7 name COMPAT-03 as the real-proxy confirmation; both are fixed and tested on a real uvicorn server in this phase"
human_verification:
  - test: "Open the phase PR and let the `browser-boundary` CI job run for the first time on GitHub (Chromium, Firefox, WebKit on ubuntu-latest)."
    expected: "The job passes with all three engines contributing evidence. If an engine cannot run in CI, it must be recorded in `ENGINES_WITHOUT_CI_EVIDENCE` and verdict rows R1, R5 and R6a must change to `needs deployment evidence` naming the Phase 95 check (D-06, owner decision OD-3)."
    why_human: "The job has never run on GitHub; the branch has not been pushed. Only the local macOS run exists (21 passed). This decides whether R1, R5 and R6a stay `ruled out`."
  - test: "Let the existing `browser-e2e` CI job run on the phase PR."
    expected: "The existing browser end-to-end tests pass unchanged against the built image."
    why_human: "BNDRY-02's acceptance says 'existing browser end-to-end tests pass'. That suite needs the built image (TRIGGARR_E2E_IMAGE) and runs only in CI; it has not run on this branch."
  - test: "Decide what to do with a finding made during this verification: a request with a non-ASCII `X-Api-Key` header value gets a 500 instead of a normal 401/redirect (Forms and Basic modes)."
    expected: "Owner chooses fix now or backlog. It fails closed (no access is granted), the 500 body is the generic message and carries the security headers. It existed before this phase and is the same kind of defect as R9 (non-ASCII username), which this phase fixed for usernames only."
    why_human: "Scope decision. The phase's review items do not name the API-key header, so it is not a failed must-have, and it is not recorded in the backlog. [Resolved after verification, 2026-12-01: the owner backlogged it; see 94-HUMAN-UAT.md item 3 and .planning/backlog/MAINTENANCE.md.]"
  - test: "Optional: re-run the fail-before evidence on the unfixed tree (`2e70ea54`): the nine boundary test files with `--runxfail`."
    expected: "`45 failed, 154 passed`, as recorded in 94-VERDICTS.md."
    why_human: "The verifier's attempt to extract that commit into the scratchpad and run it was blocked by the holdout guard hook ('reaches the sealed holdout folder'), and was not retried another way. Fail-before is confirmed here from the committed history and by reading the unfixed code, not by re-execution."
---

# Phase 94: Auth-Boundary Review, Reproduce Then Fix — Verification Report

**Phase Goal:** Every auth-boundary review item has a written verdict backed by tests, reproduced defects are fixed with regression tests, and the three owner-decided protections (a Basic-auth failed-attempt limit, wrong usernames counted like wrong passwords, cross-site browser requests rejected) are in place without breaking API-key, Basic or correctly proxied browser access.

**Verified:** 2026-12-02T04:30:00Z
**Head:** `61968a2d` on `phase-94-auth-boundary-review` (not pushed; no PR yet)
**Status:** human_needed
**Re-verification:** No — initial verification

The code does what the five success criteria ask, checked on the local machine by running the suites and by an independent probe written for this verification. Nothing failed. The phase is not finished: two CI jobs have never run on GitHub, three items belong to Phase 95, and one new finding needs an owner decision. This report does not mark the phase complete.

## Results of the requested runs

| Run | Command | Result |
| --- | --- | --- |
| Full suite | `uv run pytest tests/ -x -q` | `4658 passed, 1 skipped, 43 warnings in 178.53s`, exit 0 |
| Lint | `uv run ruff check triggarr/ tests/` | `All checks passed!`, exit 0 |
| Three-browser suite | `uv run python -m tests.browser_boundary.run_engines --junitxml <scratchpad>/bb-verify.xml` | `21 passed, 2 warnings in 16.13s`; `chromium: evidence (7 passed)`, `firefox: evidence (7 passed)`, `webkit: evidence (7 passed)`; junit: 21 tests, 0 failures, 0 errors, 0 skipped; exit 0 |

The one skipped test is a platform `skipif` outside this phase's files (none of the phase's test files contains a skip or an xfail marker). `tests/browser_boundary` and `tests/e2e` are excluded from the ordinary collection by design, so the full-suite number does not include them.

## Goal Achievement

### Observable Truths (ROADMAP success criteria)

| # | Truth | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Verdict table: every review item has a verdict with its test; written before any production change; real-server items on real uvicorn; each reproduced defect has a regression test that fails on the unfixed code; each "needs deployment evidence" row names its Phase 95 check | VERIFIED (fail-before by history and code reading, not re-executed) | `94-VERDICTS.md` has 17 rows (R1..R11) covering all six named items. It was first committed in `729a5c68`; the first commit touching `triggarr/` after the phase base is `c0ae769c`, later in history, and `git diff 51c951d5 2e70ea54 -- triggarr/` is empty. `tests/test_boundary_realserver.py` drives a real uvicorn server on both parsers (`h11`, `httptools`). At `2e70ea54` the boundary tests carried 22 strict-xfail marker sites for the reproduced rows; at HEAD there are none and the same tests pass. The unfixed code at `2e70ea54` was read and shows each defect (bare `startswith` exempt matching, raw `netloc` Origin compare, no `Sec-Fetch-Site` check, no Basic limiter, `compare_digest` on `str`, headers middleware innermost, oldest-first eviction, no `root_path` handling). R11 names COMPAT-03. R4a has no fail-before test by design (its test shows the observed shared limit) and the table says so. |
| 2 | Basic auth: at most 10 failed attempts per 5 minutes per address on its own counter; ordinary failure is 401 with the Basic challenge; limited client gets 429 with `Retry-After` and unlocks when the window passes even if it kept retrying; neither path's flood uses up the other's allowance; wrong username counts like wrong password on both paths; documented timing difference | VERIFIED | Probe against the production stack: 10 wrong passwords gave 401 with `WWW-Authenticate: Basic realm="Triggarr"`, the 11th 429 with a numeric `Retry-After`; 25 further refused requests left the record at 10 entries; with the clock moved 301 s the right password gave 200 and a session cookie; 10 wrong usernames then 429 on Basic and on the login form; after a Basic flood the login form was not limited and after a login-form flood Basic signed in; 9 failures + success left 9 counted. Code: `basic_auth_limiter` in `triggarr/web/rate_limit.py`, reserved before the password check in `AuthMiddleware._handle_basic_auth`; the login form uses its own `_login_limiter`. SECURITY.md "Sign-in limits" states the username-timing difference and its revisit condition. |
| 3 | A state-changing request with `Sec-Fetch-Site: cross-site` is 403 in Forms, Basic, External and Disabled modes, also with no Origin/Referer; header-less requests and same-origin/same-site browser requests incl. htmx keep working; docs state the header-less limitation | VERIFIED | Probe on real routes: POST, PUT, PATCH and DELETE with `Sec-Fetch-Site: cross-site` and no Origin/Referer gave 403 in all four modes (16 of 16), also with a valid API key and on the exempt `/login`. Header-less, same-origin, same-site, htmx and `Sec-Fetch-Site: none` POSTs were not refused in any mode. The three-browser suite confirms real browsers send the header on a cross-site form post and `same-origin` on sign-in and htmx. SECURITY.md "Cross-site rule" states the known limitation. |
| 4 | Legitimate proxied browser access is not wrongly refused (explicit default port, mixed-case host, trusted proxy accepted; foreign and look-alike origins refused); Docker proxy-trust docs with the warning against trusting every address; one rate-limited warning naming only the untrusted peer | VERIFIED | Probe: 8 Origin and 8 Referer same-origin variants (`:80`, `:443`, mixed case, IPv6, explicit port) accepted; 11 foreign variants refused (look-alike suffix and prefix hosts, userinfo tricks, port mismatch, `null`, sibling subdomain, non-http scheme); `X-Forwarded-Host` ignored. Trusted-proxy acceptance is tested on a real server (`test_client_addr_trusted_proxy_browser_post_not_blocked`). `_warn_untrusted_forwarder` logs only the peer address through a throttle; `tests/test_boundary_proxy.py` covers fires / quiet / throttled / no other effect. README has "Proxy in another Docker container" and the `*` warning. |
| 5 | Exempt paths match exactly; probe matrix behaves as specified; a test pins every route reachable without signing in; under a sub-path the public pages stay reachable, protected pages stay protected and the return address stays inside the app | VERIFIED | `is_exempt_path` matches the path or the path followed by `/`. Probe: `/loginx`, `/login-admin`, `/healthz`, `/setup-x`, `/staticx`, `/resetx` are gated; `/login`, `/health`, `/reset/request`, static CSS are public; dot-segment, encoded and doubled-slash probes never served settings. `test_public_routes_are_pinned` compares the whole route table with a pinned set of 10 and has negative controls. Under `root_path=/triggarr`: login, health, reset and static answer 200, `/settings` redirects to `/triggarr/login?next=/triggarr/settings`, and nine hostile `next` values all fall back to `/triggarr/`. Real-server sub-path tests pass on both parsers. |

**Score:** 5/5 roadmap success criteria verified locally.

### Plan-level truths

All twelve plans' must-have truths were checked against the code. They hold, with these differences from the plan text, each an owner decision on file in `94-OWNER-DECISIONS.md`:

| Plan truth | Current state | Basis |
| --- | --- | --- |
| 94-06 / 94-12: a chunked or over-64-KiB Basic body is passed through without a disconnect check (OD-4 exception) | Superseded. Such Basic requests are refused with 413 before the limiter and the password check, cost no unit and set no cookie (probe: 413 for 70,000 bytes and for a chunked body, limiter table empty) | CR-01, found in the fix-round-1 review (94-REVIEW-FIX1.md), fixed in fix round 2 (`138c8717`); owner decision 2026-12-01 |
| 94-06: eviction drops the least-loaded record | Now prunes expired attempts from every record first, then ranks by live attempts | Fix round 3 (`604d19b7`, reviewed in 94-REVIEW-FIX3.md); the plan text is kept as the historical record |
| 94-08: scheme not compared | In place and documented | OD-1, an owner-approved deviation from BNDRY-03's "scheme, host and port" wording |
| 94-04: `browser-e2e` job unchanged, `browser-boundary` required | `browser-boundary` is in `ci-ready` needs, the Python required set and `REQUIRED_JOBS` in `release-policy.cjs`; the `browser-e2e` job text is not in the phase diff | OD-3 |

Added in review, also verified in code and tests: a Basic request whose credentials were replaced while it waited is refused (F001), and a handler's own session cookie is never overwritten with one signed by a stale secret.

### Deferred Items

| # | Item | Addressed In | Evidence |
| --- | --- | --- | --- |
| 1 | R11 `/login/` slash redirect behind a Host-rewriting proxy | Phase 95 | Row R11 `needs deployment evidence`, settled by COMPAT-03 |
| 2 | R3 and R7 confirmed behind a real reverse proxy | Phase 95 | Rows name COMPAT-03; fixed and real-server tested here |

### Required Artifacts

| Artifact | Expected | Status | Details |
| --- | --- | --- | --- |
| `triggarr/web/middleware.py` | Exact exempt matching, Sec-Fetch-Site rule, normalized Origin compare, Basic limiter, security headers on every response, untrusted-proxy warning | VERIFIED | Substantive; installed by `install_security_middleware`, which `triggarr/__main__.py` calls |
| `triggarr/web/rate_limit.py` | `AttemptLimiter`, `basic_auth_limiter`, `WarningThrottle` | VERIFIED | Used by middleware and by `routes.py` (`_login_limiter`) |
| `triggarr/web/routes.py`, `triggarr/auth.py` | Sub-path-safe return address; abort of a queued login whose client left; byte-wise username compare | VERIFIED | `_safe_next_url(next, root_path)` used at all four call sites; `abort_if` wired from `login_post` |
| `triggarr/templates/reset.html`, `settings.html` | Sub-path-aware links | VERIFIED | Use `request.url_for(...)` |
| `tests/realserver.py`, `tests/test_boundary_*.py` (11 files), `tests/test_basic_rate_limit.py` | Characterization and regression tests | VERIFIED | Collected and passing in the full run |
| `tests/browser_boundary/` | Three-engine evidence and runner | VERIFIED locally | 21 passed, 7 per engine; never run in CI |
| `.github/workflows/ci.yml` `browser-boundary` | Required job | WIRED, NOT YET RUN | Needs the PR |
| `94-VERDICTS.md`, `94-OWNER-DECISIONS.md` | Verdict table, decisions | VERIFIED | Consistency test `tests/test_boundary_verdicts.py` passes |
| `README.md`, `SECURITY.md` | Proxy trust, sign-in limits, cross-site rule, username timing | VERIFIED | Text read; `tests/test_docs_accuracy.py` pins it |

### Key Link Verification

| From | To | Via | Status |
| --- | --- | --- | --- |
| `triggarr/__main__.py` | `install_security_middleware` | single call replacing three `add_middleware` lines | WIRED |
| `tests/realserver.py::build_production_app` | `install_security_middleware` | same installer as production | WIRED |
| `AuthMiddleware._handle_basic_auth` | `basic_auth_limiter.reserve` / `.release` | reserve before decode and check; release only on verified, delivered success | WIRED |
| `AuthMiddleware._handle_basic_auth` | `watch_client_disconnect` | around `verify_password_async` after the bounded body is read | WIRED |
| `OriginCheckMiddleware.dispatch` | `_same_origin`, `cross_site_warnings` | both branches return through `_forbidden` | WIRED |
| `AuthMiddleware.dispatch` | `get_route_path` | route path used for exempt matching | WIRED |
| `login_post` | `verify_password_async(abort_if=watch.client_gone)` | `PasswordCheckAborted` handled, unit kept | WIRED |
| `ci-ready` | `browser-boundary` | needs list, Python required set, `REQUIRED_JOBS` | WIRED |
| `tests/conftest.py` | `reset_boundary_state` | autouse fixture | WIRED |

### Behavioral Spot-Checks

An independent probe (131 assertions against `build_production_app`, the real router behind the production middleware installer) was written and run for this verification; it changes nothing in the repository.

| Behavior | Result | Status |
| --- | --- | --- |
| Basic limit, 429, unlock, separation, wrong-username counting, release-own-unit, 413 rule | all assertions passed | PASS |
| Cross-site rule in four modes and four methods; header-less, same-origin, same-site, htmx | all passed | PASS |
| Origin normalization accept and reject lists | all passed | PASS |
| Exempt matching, path probes, sub-path redirects and return address | passed; three first-run failures were probe mistakes (`/reset` is not a route; the in-process client needs the prefix in the path) and passed when corrected | PASS |
| Security headers on redirect, 401, 403, 429, 500 | passed | PASS |
| Non-ASCII `X-Api-Key` header | 500 (generic body, security headers present) | FINDING, see below |

### Probe Execution

No `scripts/*/tests/probe-*.sh` probes are declared for this phase. The phase's runnable evidence commands are the three in "Results of the requested runs".

### Requirements Coverage

Every requirement ID named in the plans' frontmatter is accounted for; REQUIREMENTS.md maps no other ID to Phase 94.

| Requirement | Source plans | Status | Evidence |
| --- | --- | --- | --- |
| BNDRY-01 | 01, 02, 03, 04, 05, 10, 11, 12 | Verified locally; NOT complete | Table, ordering, real-server tests and resolutions verified. Outstanding: rows R1, R5, R6a are `ruled out` on local browser runs only (first `browser-boundary` CI run pending); R11 waits for Phase 95. |
| BNDRY-02 | 04, 08, 12 | Verified locally; NOT complete | Rule verified in four modes, for API-key clients and through a trusted proxy (real-server test). Outstanding: "existing browser end-to-end tests pass" needs the `browser-e2e` CI job, which has not run. |
| BNDRY-03 | 02, 08 | Verified locally; real-proxy confirmation in Phase 95 | Normalized host and port compare verified; app code never reads `X-Forwarded-Host`; the one `X-Forwarded-For` read is detection only (OD-2). The scheme is deliberately not compared (OD-1, owner-approved deviation from the requirement wording). COMPAT-03 confirms it behind nginx in Phase 95. |
| BNDRY-04 | 02, 09 | SATISFIED | Exact matching, probe matrix, route pin, sub-path fix with real-server tests. |
| BNDRY-05 | 10, 12 | SATISFIED | README Docker section and `*` warning; warning fires for an untrusted peer, stays quiet for a trusted one, is throttled, carries only the peer address. |
| RLIM-02 | 06 | SATISFIED | See truth 2; reservation rules tested incl. 30 simultaneous wrong passwords running at most 10 checks, task cancellation and disconnect keeping the unit. |
| RLIM-03 | 03, 06, 07, 12 | SATISFIED | Wrong username counted on both paths; timing difference and the `Expect: 100-continue` signal documented. |

REQUIREMENTS.md currently shows BNDRY-01, BNDRY-02 and BNDRY-03 as Pending, which matches this report. This verification changed neither REQUIREMENTS.md, ROADMAP.md nor STATE.md.

### Review evidence on file (not re-judged here)

- BM reviews: `94-REVIEW.md`, `94-REVIEW-FIX1.md` (1 critical, 1 warning, fixed), `94-REVIEW-FIX2.md` (2 info), `94-REVIEW-FIX3.md` (1 info).
- Codex status files: head `40fe2936` attempts 1 and 2 incomplete (owner approved vibe-check as the fallback for that head only); `8512a3c6` complete, 0 findings; `54c6ff69` attempt 1 incomplete with 1 finding (fixed in `604d19b7`), attempt 2 complete, 0 findings; `2c2a2028` complete, 1 finding (plan text, owner: record, do not edit).
- The latest Codex pass inspected `2c2a2028`. The only commit after it, `61968a2d`, changes two planning files. There is no Codex pass on `61968a2d` itself.
- Backlog entries for the deferred review items are present in `.planning/backlog/MAINTENANCE.md` (Phase 94 SA-01, SA-02, the `/` instance-name 500, fix-round-1 SA-01, fix-round-2 IN-01 and IN-02, fix-round-3 IN-01).

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK` or placeholder markers in the files this phase changed. No stubs.

| File | Line | Pattern | Severity | Impact |
| --- | --- | --- | --- | --- |
| `triggarr/web/middleware.py` | step 5 of `AuthMiddleware.dispatch` | `secrets.compare_digest(api_key, stored_key)` on `str` raises `TypeError` for a non-ASCII header value | Warning | Any unauthenticated client can get a 500 by sending a non-ASCII `X-Api-Key`. No access is granted. Existed before the phase; same class as R9. [Resolved after verification: owner backlogged it 2026-12-01.] |
| `94-VERDICTS.md` | "State at phase end" | States commit `c2b8ceb1` and `4625 passed`; the current head gives `4658 passed` | Info | Stale record after the review rounds [Resolved after verification in `c3f7f476`.] |
| `94-VERDICTS.md` | note (g), row R8 | Calls the 413 change "review fix round 2"; `94-OWNER-DECISIONS.md` records CR-01 under fix round 1 | Info | Wording mismatch between two planning files [Resolved after verification: round numbers now follow the fix-batch naming below.] |
| `triggarr/web/middleware.py` | `_handle_basic_auth` | In Basic mode a cross-site request still runs a password check and gets a cookie before the 403 | Info | Already backlogged by the owner (Phase 94 SA-01) |

### Human Verification Required

1. **First `browser-boundary` CI run.** Push the branch, open the PR, let the job run. Expected: passes with three engines; otherwise the D-06 fallback changes rows R1, R5, R6a. Why: never run on GitHub.
2. **`browser-e2e` CI run.** Expected: existing browser end-to-end tests pass on the built image. Why: BNDRY-02 acceptance; CI only.
3. **Non-ASCII `X-Api-Key` 500.** Expected: owner chooses fix now or backlog. Why: scope decision; found in this verification.
4. **Optional re-run of the fail-before evidence** on `2e70ea54`. Expected: `45 failed, 154 passed`. Why: the verifier's attempt was blocked by the holdout guard hook and was not retried.

### Gaps Summary

No must-have failed, so there are no gaps to plan. What stands between this state and "phase complete" is evidence that does not exist yet (two CI jobs on the PR), the Phase 95 deployment checks for R11, R3 and R7, the usual PR review and owner acceptance, and one owner decision on the API-key finding.

---

_Verified: 2026-12-02T04:30:00Z_
_Verifier: Claude (bm-verifier)_

## Post-verification resolutions (2026-12-02)

This report is a snapshot of head `61968a2d`. After it was written:

- The non-ASCII `X-Api-Key` 500 was backlogged by owner decision (2026-12-01): 94-HUMAN-UAT.md item 3, `.planning/backlog/MAINTENANCE.md`, 94-OWNER-DECISIONS.md.
- The 94-VERDICTS.md "State at phase end" section was refreshed (`c3f7f476`).
- Round naming used in all phase records: **fix round N** is the Nth batch of review fixes, reviewed in `94-REVIEW-FIX<N>.md`. Fix round 1 = `c3d617ed`..`ec2c0290` (F001, WR-02, IN-01, IN-02); fix round 2 = `5961e3b7`, `945f9708`..`8afa57eb` (encoded-fragment redirect, CR-01 413, IN-01, IN-02); fix round 3 = `83abdbcb`..`5b6ff41d` (eviction ranking). A finding "from the fix-round-N review" is fixed in round N+1.
- The phase PR is #75 (head `aa47940f`), opened after this report.
