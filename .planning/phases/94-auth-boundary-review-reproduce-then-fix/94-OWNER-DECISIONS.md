# Phase 94: Owner decisions

Date: 2026-12-01

All five decisions below were answered by the owner in the plan-phase question dialog, 2026-12-01, and are quoted here as the orchestrator recorded them. No agent chose them.

## OD-1: Scheme in the cross-site check

SCHEME_COMPARISON: agnostic

"Scheme in cross-site check: KEEP IGNORING SCHEME. Compare host and port only; record as a deliberate, owner-approved deviation from BNDRY-03's "scheme, host and port" wording in the verdict file and docs. The existing scheme-agnostic test stays."

Carried out by plan 94-08; the deviation is recorded in 94-VERDICTS.md and documented by plan 94-12.

## OD-2: Untrusted-proxy warning

UNTRUSTED_PROXY_WARNING: detection-only

"Untrusted-proxy warning: ALLOW the one X-Forwarded-For comparison, DETECTION ONLY — read solely to decide whether to log the rate-limited warning, never for trust, client address or rate limiting; a test pins that it has no other effect."

Carried out by plan 94-10, built only if row R4a is `reproduced`.

## OD-3: Browser CI

BROWSER_CI: required-job-with-d06-fallback

"Browser CI: NEW REQUIRED `browser-boundary` job (merge + release prerequisite) WITH D-06 FALLBACK — if an engine cannot run in CI, that verdict row stays "needs deployment evidence" with a named Phase 95 check instead of a red build. Existing `browser-e2e` job unchanged."

Carried out by plan 94-04.

## OD-4: Basic disconnect, body size

BASIC_DISCONNECT_LARGE_BODY: accepted-exception

"Basic disconnect, body size: ACCEPT THE GAP, DOCUMENT IT. Disconnects are observed for Basic requests with non-chunked bodies up to 64 KiB; larger or chunked Basic requests are an owner-accepted, documented exception to RLIM-02's inherited disconnect rule. Docs (94-12) and the verdict row state it."

Plan 94-06 builds the disconnect check for bodies up to 64 KiB that are not chunked and pins the exception with tests; plan 94-12 documents it; row R8's resolution states it.

## OD-5: Limiter table at capacity

LIMITER_TABLE_RESIDUAL: accepted-documented

"Limiter table at capacity: SHIP LEAST-LOADED EVICTION + DOCS. The residual case (all tracked records equally exhausted → a victim record can still be evicted) is owner-accepted and documented. R4c is recorded as "fixed (mitigated; residual owner-accepted per OD-5)", not plain "fixed". Still add a capacity-pressure regression with equally exhausted records that pins the documented residual behavior, and one with a partially consumed victim record showing it is preserved over lighter records."

Plan 94-06 ships least-loaded eviction when row R4c is `reproduced` and pins the residual with tests; plan 94-12 documents it; row R4c is recorded as `fixed (mitigated; residual owner-accepted per OD-5)`.

## Planner decisions for the record

These are technical choices made by the planner, listed so the owner can see them in one place. They are not owner decisions.

- A Basic request with no credentials from a locked-out address still gets the normal 401 challenge, not 429 (plan 94-06).
- The Basic disconnect rule uses a bounded cached body and has a recorded fallback (plan 94-06).
- SA-01 is checked after the hash slot is obtained and before hashing starts, on the login form only (plan 94-07).
- The reset-confirm limiter's different timing is documented, not aligned (plan 94-12).
- The eviction rule changes only if row R4c is `reproduced` (plan 94-06). What is done about its residual is the owner's decision OD-5 above, not a planner choice.
- The missing security headers on 500 pages are fixed in this phase only if the fix is the one small handler; otherwise the owner is asked (plans 94-10, 94-11).

## D-05 escalations

D05_ESCALATIONS: none

Reviewed 2026-12-02. Checked three places that agree: no row in 94-VERDICTS.md has a `Resolution` starting with `sent to owner`, its "Sent to the owner" list reads "(no entries)", and no strict-xfail marker remains in the boundary tests (the only match is a docstring in tests/test_boundary_realserver.py). The SUMMARYs of plans 94-06 to 94-10 each report no escalations for 94-11 (R6c and R12 were both fixed or not needed).

## Review-round decisions (2026-12-01)

Owner decisions on the phase code review (94-REVIEW.md) and the independent review of head `40fe293661b8282c662241f7a92132f43ddc6a2d`:

- F001 (high; Basic auth admits a request whose credentials were replaced while it waited): fix now.
- WR-02 (untrusted-proxy warning wording), IN-01 (upload the browser-boundary junit result) and IN-02 (SECURITY.md lockout-warning cap): fix now.
- SA-01 (cross-site Basic requests still run a password check and get a cookie) and SA-02 (unhandled-exception tracebacks skip the redacting sink): backlog, recorded in `.planning/backlog/MAINTENANCE.md`.
- Codex fallback: Codex attempts 1 and 2 on head `40fe293661b8282c662241f7a92132f43ddc6a2d` were INCOMPLETE. The owner approved vibe-check pass 1 on that head as the recorded Codex fallback for that exact head only. It does not carry over to any other head.
- CR-01 (fix round 1, 94-REVIEW-FIX1.md) — Basic requests with chunked or >64 KiB bodies are refused with 413 (supersedes the OD-4 pass-through for Basic); SA-01 (fix round 1: session-cookie and API-key requests are authorized once at request start) → backlog, recorded in `.planning/backlog/MAINTENANCE.md`; stopping rule: from the next review round on, only blocker/warning findings are fixed in-phase, info items go to the backlog.
- Fix round 2 review (head `54c6ff69`) — limiter eviction ranking defect (Codex 54c6ff69 attempt 1 F001, reproduced: records were ranked by unpruned attempt lists) fixed now; BM 94-REVIEW-FIX2 SA-01 (`Expect: 100-continue` reveals whether a Basic username is correct) accepted as part of D-02 and documented in SECURITY.md; 94-REVIEW-FIX2 IN-01 and IN-02 backlogged under the stopping rule, recorded in `.planning/backlog/MAINTENANCE.md`.
- Fix round 3 review (head `2c2a2028`) — Codex `2c2a2028` attempt 1 F001 (plan `94-06-PLAN.md` Task 2 still prescribes the pre-fix eviction recipe): record, don't edit; the executed plan stays as the historical record and its eviction recipe is superseded by `604d19b7` (prune every record, then rank by live attempts). BM 94-REVIEW-FIX3 SA-01 (full-table eviction now costs about 5.7 ms per new address instead of about 2.3 ms): accepted. 94-REVIEW-FIX3 IN-01 (no real-server test pins the `Expect: 100-continue` behavior) backlogged under the stopping rule, recorded in `.planning/backlog/MAINTENANCE.md`.
- Verification finding (head `61968a2d`) — a non-ASCII `X-Api-Key` header returns 500 in Forms and Basic modes (pre-existing, fails closed): backlog, recorded in `.planning/backlog/MAINTENANCE.md`.
- Round naming note: "fix round 1" in the CR-01 line above refers to the review of fix round 1 (94-REVIEW-FIX1.md) where CR-01 was found; the 413 change itself landed in fix round 2 (`138c8717`).
