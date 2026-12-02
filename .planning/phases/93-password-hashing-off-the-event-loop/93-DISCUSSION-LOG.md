# Phase 93: Password Hashing Off the Event Loop - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-11-30
**Phase:** 93-password-hashing-off-the-event-loop
**Areas discussed:** Basic-auth gap before 94, Message during a guess burst, How you see it working

---

## Basic-auth gap before 94

| Option | Description | Selected |
|--------|-------------|----------|
| Merge 93 normally | Ship when accepted; small gap, production direct-only, no release until both done | |
| Hold 93's merge until 94 | Accept 93's PR but merge only when 94 is ready, so `:main` never has the gap | ✓ |
| Keep Basic blocking in 93 | Offload all paths except Basic; Basic moves with its limit in 94 (changes HASH-01 for this phase) | |

**User's choice:** Hold 93's merge until 94 is ready.
**Notes:** Production follows `:main`, so withholding a version release does not prevent exposure to the interim behavior, and direct access alone does not establish that guessing is sufficiently restricted. Accept Phase 93, prepare Phase 94 against it, merge in order once both pass their checks, and deploy production after both are merged. This keeps Basic's responsiveness improvement paired with its failure limit.

---

## Message during a guess burst

| Option | Description | Selected |
|--------|-------------|----------|
| Count from arrival | Pending guesses count from arrival like failures; N = time until the oldest counted entry leaves the window | ✓ |
| Short wait | Always say "1 minute" since pending guesses might succeed | |

**User's choice:** Count from arrival; Retry-After from the earliest expiry among the attempts currently consuming allowance; round up both the displayed minutes and the header seconds.
**Notes:** The wait is conservative, not an exact prediction, because pending attempts may succeed and release their reservations sooner. The owner first proposed new wording ("Too many attempts. Try again in N minutes"). Claude pointed out that this conflicts with HASH-02 (two existing tests assert "Too many login attempts"). Follow-up:

| Option | Description | Selected |
|--------|-------------|----------|
| Keep today's wording | "Too many login attempts, try again in N minute(s)"; tests unchanged | ✓ |
| New wording everywhere | Update two test assertions; record a HASH-02 exception | |

**User's choice:** Keep today's wording. The earlier phrasing was not intended as a copy change.

---

## How you see it working

| Option | Description | Selected |
|--------|-------------|----------|
| Tests only | Responsiveness fail-then-pass, cap/disconnect, burst, unchanged auth suite; built image in Phase 95 | ✓ |
| Tests + recorded demo | Also a one-time built-image demo recorded in the phase folder | |

**User's choice:** Tests only. Required: the same responsiveness test failing on old code and passing on new; a two-operation cap including cancellation/disconnect with no leaked or early-released slots; a 25-30 request burst proving atomic reservations, success refunds and correct retry timing; auth compatibility and concurrent password-change/reset tests passing.
**Notes:** Accepting Phase 93 does not lift the merge hold; Phase 94 must be ready before the paired merges.

---

## Claude's Discretion

- Offload mechanics, limiter lifecycle, reservation tokens, fixtures, and log lines (within the research recommendations).
- How the fail-on-old-code demonstration is recorded.

## Deferred Ideas

None.
