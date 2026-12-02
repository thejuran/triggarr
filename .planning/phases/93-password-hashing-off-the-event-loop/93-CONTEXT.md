# Phase 93: Password Hashing Off the Event Loop - Context

**Gathered:** 2026-11-30
**Status:** Ready for planning

<domain>
## Phase Boundary

Checking or hashing a password (login, first-run setup, password change, password reset, Basic-auth request) no longer stalls other web requests or scheduled searches. Sign-in results stay exactly as today. The login form's failed-attempt limit (10 per 5 minutes per client address) still holds when many guesses arrive at once, via atomic reserve-before-check / refund-on-success. Requirements: HASH-01, HASH-02, HASH-03, RLIM-01 (all locked in `.planning/REQUIREMENTS.md` and ROADMAP success criteria 1-5; not restated here).

Out of this phase: the Basic-auth failed-attempt limit (RLIM-02) and wrong-username counting (RLIM-03) are Phase 94, which reuses the reservation helper built here. Lock scope for password change and reset is unchanged.

</domain>

<decisions>
## Implementation Decisions

### Merge and deploy sequencing (Basic-auth interim gap)
- **D-01:** Phase 93 is NOT merged to `main` on its own. Production follows the `:main` image, so merging 93 alone would expose the offloaded-but-unlimited Basic path to production even without a version release, and direct-only access (milestone D-04) is not treated as sufficient restriction on guessing.
- **D-02:** Sequence: open the Phase 93 PR, complete its review/acceptance as normal; build Phase 94 on top of the Phase 93 branch; merge 93 then 94 in order only once BOTH have passed their checks; redeploy production only after both are merged. This pairs Basic's responsiveness improvement with its failure limit.
- **D-03:** Accepting Phase 93 does not lift the merge hold. The Phase 93 PR, STATE.md and the PR's checkpoint record must state the hold explicitly ("accepted, merge held for Phase 94") so no one merges it early. Phase 93 still offloads the Basic path as HASH-01 requires; the hold, not a scope change, closes the gap.

### Refusal while attempts are pending (RLIM-01)
- **D-04:** Each in-flight reservation counts in the window from the moment it was made (its arrival), exactly like a recorded failure. When refused, `Retry-After` is the time until the earliest-expiring entry among everything currently consuming allowance (recorded failures plus in-flight reservations) leaves the 5-minute window.
- **D-05:** Round up: the `Retry-After` header seconds are rounded up, and the displayed minutes are rounded up from that. This is a conservative estimate, not an exact prediction: pending attempts may succeed and release their reservations sooner.
- **D-06:** Keep today's wording and response unchanged: "Too many login attempts, try again in N minute(s)" with status 429 and the existing template. The two assertions in `tests/test_auth_routes.py` (lines ~1162, ~1204) stay unmodified (HASH-02).

### Acceptance evidence
- **D-07:** Phase 93 is accepted on automated tests only; no built-image demo in this phase (built-image verification stays in Phase 95, COMPAT-01/02). Required evidence:
  - Responsiveness: the same event-loop responsiveness test (heartbeat/event-ordering, not wall-clock thresholds, real cost-12 hash) fails on the pre-change code and passes on the new code.
  - Cap: never more than 2 concurrent hash operations (fewer on single-core), including cancellation/disconnect cases with no leaked slot and no slot released before its hash finishes; full capacity restored after a burst with disconnects.
  - Burst: 25-30 concurrent wrong passwords from one address cause at most 10 checks, with the rest refused; success refunds only its own reservation (9 failures, success, failure → not refused); retry timing follows D-04/D-05.
  - Compatibility: existing auth suite and existing rate-limit unit tests pass unmodified; concurrent password-change and reset protections (lock scope + re-check) still hold.

### Claude's Discretion
- Offload mechanics, limiter lifecycle per event loop, reservation-token design, test fixtures, and log lines, within the research recommendations (`anyio.to_thread.run_sync` with a dedicated `CapacityLimiter`; keep existing helper names `_check_rate_limit`, `_record_failure`, `_reset_rate_limiter` because `tests/conftest.py` imports `_reset_rate_limiter`).
- How "fails on pre-change code" is demonstrated and recorded (for example running the new test against the parent commit), as long as it is reproducible.

</decisions>

<specifics>
## Specific Ideas

- The owner wants the Retry-After wait described as conservative: it can only overstate the wait, never understate it.
- "Hold the merge" is a sequencing decision for this milestone only, not a general change to the one-PR-per-phase workflow; each phase still gets its own PR.

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements and scope
- `.planning/REQUIREMENTS.md` — HASH-01..03 and RLIM-01 acceptance criteria (slot lifetime, reservation rules), standing milestone rules, owner decisions D-01..D-04
- `.planning/ROADMAP.md` §Phase 93 — success criteria 1-5 and the note that the reservation helper must be reusable for Phase 94

### Research
- `.planning/research/SUMMARY.md` — resolved decisions: anyio `to_thread.run_sync` + dedicated `CapacityLimiter`, queue not fail-fast, keep lock scope, reserve/refund by token, declare anyio in `pyproject.toml`
- `.planning/research/STACK.md`, `.planning/research/ARCHITECTURE.md`, `.planning/research/PITFALLS.md` — supporting detail (bcrypt GIL measurement, call-site map, pitfalls)

### Project workflow
- `CLAUDE.md` — review workflow, one PR per phase, checkpoint records
- `docs/PLANNING-FORMAT.md` — STATE/ROADMAP format, needed when recording the merge hold (D-03)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `triggarr/auth.py` `hash_password` / `verify_password`: sync bcrypt core (72-byte check, rounds=12) that stays unchanged; async wrappers go around it.
- `triggarr/web/routes.py` ~2017-2062: `_login_failures` dict, `_check_rate_limit`, `_record_failure`, `_reset_rate_limiter` (eviction at 10,000 IPs, 10 attempts, 300 s window).

### Call sites to convert (all currently call sync bcrypt on the event loop)
- Login: `routes.py` ~2101 (`login_post`, check then verify then `_record_failure`)
- First-run setup: `routes.py` ~1928 (`hash_password`)
- Password change: `routes.py` ~2186 verify + ~2196 hash, both inside `search_lock` (keep the lock scope)
- Password reset: `routes.py` ~2597 hash inside the lock (window already stamped before hashing)
- Basic auth: `triggarr/web/middleware.py` ~193 (`verify_password` inside `BaseHTTPMiddleware`)

### Established Patterns
- Single process, single uvicorn worker; config writes use `run_in_executor(None, _atomic_toml_write)`, which must not be queued behind hashes (hence a dedicated limiter).
- `tests/conftest.py` imports `_reset_rate_limiter` and calls it around tests; new limiter state must reset there too.

### Integration Points
- The reservation helper must be usable from the Basic-auth middleware in Phase 94 (RLIM-02) with a separate counter.

</code_context>

<deferred>
## Deferred Ideas

None. The discussion stayed within phase scope. (The Basic-auth limit stays in Phase 94 by design; see D-01..D-03.)

</deferred>

---

*Phase: 93-password-hashing-off-the-event-loop*
*Context gathered: 2026-11-30*
