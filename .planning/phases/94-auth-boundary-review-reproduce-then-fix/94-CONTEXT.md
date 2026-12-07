# Phase 94: Auth-Boundary Review, Reproduce Then Fix - Context

**Gathered:** 2026-12-01
**Status:** Ready for planning

<domain>
## Phase Boundary

Every auth-boundary review item gets a written verdict backed by tests: reproduced, ruled out, or needs deployment evidence. Reproduced defects are fixed with regression tests. Three owner-decided protections are built whatever the verdicts say: a Basic-auth failed-attempt limit (RLIM-02), wrong usernames counted like wrong passwords (RLIM-03) and cross-site state-changing requests rejected by `Sec-Fetch-Site` (BNDRY-02). API-key, Basic and correctly proxied browser access must keep working. Requirements: BNDRY-01..05, RLIM-02, RLIM-03. The fixed scope and success criteria are in `.planning/ROADMAP.md` (Phase 94) and `.planning/REQUIREMENTS.md`. This discussion does not change them.

Built on the Phase 93 branch (`phase-93-password-hashing-off-event-loop`, PR #72). Phase 94's branch is `phase-94-auth-boundary-review`. Merge hold: PR #72 merges immediately before Phase 94's PR, once both have passed their checks, and production is redeployed only after both are merged (93-CONTEXT D-01..D-03, `93-MERGE-HOLD.md`).

</domain>

<decisions>
## Implementation Decisions

### Carried forward (already decided, not re-discussed)
- **D-01 (milestone):** Basic auth gets its own limit: 10 failures per 5 minutes per client address, separate from the login form's counter. A limited client gets 429 with `Retry-After`; an ordinary wrong credential still gets 401 with `WWW-Authenticate: Basic realm="Triggarr"`. Requests refused while limited run no password check and do not extend the lockout (RLIM-02).
- **D-02 (milestone):** The response-time difference between a wrong username and a wrong password is accepted and documented, not equalized. Wrong usernames still use up the allowance exactly like wrong passwords on both paths (RLIM-03; equal timing is FUT-15).
- **D-03 (milestone):** Mutating requests with `Sec-Fetch-Site: cross-site` are rejected with 403 now, in Forms, Basic, External and Disabled modes, including when Origin and Referer are absent. Header-less clients keep working, User-Agent is never used to identify browsers, and the docs state that a header-less request is a known limitation (BNDRY-02).
- **SA-01 (owner, 2026-12-01):** a login whose client has disconnected while it waits for a hash slot is aborted before its password check and still counts as a failed attempt (the reservation is kept). Planned together with the Basic-auth limiter, which reuses the same reservation helper (`.planning/backlog/MAINTENANCE.md`, "Phase 93 review follow-up for Phase 94").
- **Plan shape (roadmap):** a reproduce plan comes first: characterization tests and the verdict table, with no production edits. A fix plan follows. The three protections above are built whatever the verdicts say. If an active credential exposure or exploitable bypass is found, its fix is pulled forward into its own early plan.

### Size of fixes for reproduced defects
- **D-04:** A reproduced defect is fixed in Phase 94 even when the fix is large. The likeliest case is sign-in under a sub-path (`ROOT_PATH`), which may need exempt-path matching and the post-login return address made sub-path aware. It is not split into a decimal phase. The owner accepts that this can lengthen the merge hold.

### Severity triage for reproduced items
- **D-05:** A reproduced item that is minor and not exploitable (for example, a CSP header missing on a 500 page) is fixed in this phase when the fix is small and contained, with a regression test. If a minor item needs a larger change, stop and bring it to the owner to choose between fixing it now and sending it to the backlog. Anything exploitable is always fixed, and D-04 still applies to the sub-path defect. Write down which items were fixed and which went to the owner.

### Evidence for "ruled out" browser items
- **D-06:** An item that depends on browser behavior can be marked ruled out only after automated Playwright tests against a real server pass in **Chromium, Firefox and WebKit**. These items are: Origin/Referer always sent on cross-origin POST, `Sec-Fetch-Site` values, cookie flags and `SameSite=Lax`, and CSP. The tests must be repeatable. If an engine cannot give evidence in CI, the row stays "needs deployment evidence" and names the Phase 95 check, and is not marked ruled out. No manual spot-check by the owner is required.

### Visibility of lockouts and cross-site blocks
- **D-07:** A Basic-auth lockout and a cross-site block each log one **rate-limited warning**. It names the client address and the protection that fired, follows the existing failed-login log style, and is limited so a flood cannot fill the log. It never includes credentials, cookies, or header values other than the peer address. There is no dashboard or UI change and no new setting. It is separate from the BNDRY-05 untrusted-proxy warning, which is still added only if the shared-bucket problem reproduces.

### Claude's Discretion
- Wording and body of the 403/429 responses, as long as Basic clients still get correct status codes and headers.
- Where the new documentation goes (README security/proxy sections or a docs page), the Docker-network trusted-proxy instructions and the username-timing note.
- How the real-uvicorn test fixture and the verdict-table file are structured.
- Whether the reset-confirm limiter (`last_reset_time`) is aligned with the new limiter or its difference is documented (research gap). Either is fine; record which.
- How the warnings are rate-limited (interval or one per address per window).

</decisions>

<specifics>
## Specific Ideas

- Probe matrix for exempt paths (BNDRY-04): `/loginx`, `/login/`, `/login/../settings`, `//login`, `/%6Cogin`, `/static/../settings`, `/healthz`, `/reset`, `/resetx`, `/reset/`. Try the `ROOT_PATH` item first, because it is the likeliest real defect (research SUMMARY).
- Origin matrix (BNDRY-03): `Origin: null`; Basic, API-key and cookie clients each with and without Origin; a foreign origin; a look-alike host; host with and without an explicit default port; mixed-case host; a request through a trusted proxy.
- Cookie assertions cover every place a cookie is set or cleared: `triggarr/web/middleware.py` (Basic success) and `triggarr/web/routes.py` (login, setup, reset, password change, logout `delete_cookie`), including logout expiry under `root_path`.
- Test the capped limiter dict eviction (`_MAX_TRACKED_IPS`) with spoofed addresses. Fix it only if an attacker can flush a victim's record in a supported configuration.

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope and requirements
- `.planning/ROADMAP.md` § Phase 94: goal, success criteria, plan shape, SA-01 note
- `.planning/REQUIREMENTS.md`: BNDRY-01..05, RLIM-02, RLIM-03; milestone standing rules (no new runtime package, auth mode or setting; keep `BaseHTTPMiddleware`; evidence first)
- `.planning/research/SUMMARY.md`: hypotheses, likely verdicts, pitfalls, gaps (uvicorn and `X-Forwarded-Host`, `ROOT_PATH`, limiter eviction, reset-confirm limiter)
- `.planning/research/` (other files): detailed pitfalls and architecture notes behind SUMMARY

### Prior phase (reused building blocks, merge hold)
- `.planning/phases/93-password-hashing-off-the-event-loop/93-CONTEXT.md`: Phase 93 decisions; the reservation helper is built to be reused for Basic auth
- `.planning/phases/93-password-hashing-off-the-event-loop/93-MERGE-HOLD.md`: merge order and the PR/checkpoint wording to reuse
- `.planning/backlog/MAINTENANCE.md` § "Phase 93 review follow-up for Phase 94" (SA-01) and § "Phase 93 final review leftovers" (IN-01/IN-02, not in scope unless touched)

### Review and process
- `docs/review-classification-policy.md`, `docs/codex-adversarial-review-contract.md`, `docs/review-checkpoint-record.md`: this phase is sensitive auth code, so expect a high-risk checkpoint (BM review, then the paired Codex pass, then the required vibe-check)
- `docs/PLANNING-FORMAT.md`: format for STATE/ROADMAP updates

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `triggarr/web/rate_limit.py`: the Phase 93 attempt limiter, with atomic reserve and own-entry release. Make a second instance for Basic auth with its own counter.
- `triggarr/auth.py`: async password check wrappers and `_HashSlots` (slot `release()`). Make SA-01's queued-and-disconnected abort here or at the call site.
- `triggarr/web/disconnect.py`: disconnect watch from Phase 93, reusable for SA-01.
- `tests/test_root_path.py`, `tests/test_middleware.py`, `tests/test_auth_middleware.py`: existing boundary tests to extend.
- `tests/e2e/` (Playwright, container-based browser suite): the base for the three-engine evidence in D-06.

### Established Patterns
- `triggarr/web/middleware.py`: `EXEMPT_PREFIXES = ("/health", "/static", "/login", "/setup")` uses bare `startswith`, while `/reset` already uses exact-or-`/reset/`. That is the pattern BNDRY-04 extends.
- `OriginCheckMiddleware` compares raw `urlparse(origin).netloc != host` and allows a request when both headers are absent. BNDRY-03 normalization and the BNDRY-02 `Sec-Fetch-Site` rule go here.
- The Basic branch of the auth middleware (`authorization.startswith("Basic ")`) logs a warning on failure and sets the session cookie on success. The limiter and D-07 warning attach here.
- Logging is Loguru with a redacting sink; SecretStr is read only at client init.

### Integration Points
- `.github/workflows/ci.yml` `browser-e2e` job currently runs `playwright install --with-deps chromium` only. D-06 needs Firefox and WebKit as well. That adds coverage and must not weaken or replace the existing job.
- `TRUSTED_PROXY_IPS` and `ROOT_PATH` are read at startup (README "Startup-level environment variables"). The proxy docs (BNDRY-05) go next to the README proxy/auth-mode sections.

</code_context>

<deferred>
## Deferred Ideas

- Equal response time for wrong usernames (FUT-15). Revisit if multi-user support is added.
- Showing lockouts and blocks in the dashboard activity feed. Not chosen (D-07); would be a UI change for the UI Redesign milestone if ever wanted.
- Phase 93 Info leftovers IN-01/IN-02 (`disconnect.py` `aclose()`). Stay in the backlog unless the SA-01 work changes that code.

</deferred>

---

*Phase: 94-auth-boundary-review-reproduce-then-fix*
*Context gathered: 2026-12-01*
