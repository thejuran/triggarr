# Phase 94: Auth-Boundary Review, Reproduce Then Fix - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-01
**Phase:** 94-auth-boundary-review-reproduce-then-fix
**Areas discussed:** Large fix found, Browser evidence, Lockout visibility, Low-severity verdicts

Carried forward without re-asking: D-01..D-03 (milestone owner decisions), SA-01 (owner, 2026-12-01), the merge hold (93 D-01..D-03), and the requirement text of BNDRY-01..05, RLIM-02, RLIM-03.

---

## Large fix found

| Option | Description | Selected |
|--------|-------------|----------|
| Fix in 94 | The requirement already says a reproduced sub-path defect is fixed here; a longer phase means a longer merge hold | ✓ |
| Ask me at the verdict | Stop after the verdict table with a size estimate | |
| Split into 94.1 | Ship the protections and small fixes; the large sub-path fix becomes a decimal phase | |

**User's choice:** Fix in 94

## Browser evidence

| Option | Description | Selected |
|--------|-------------|----------|
| Chromium+Firefox+WebKit | Automated Playwright tests in all three engines against a real server, repeatable in CI | ✓ |
| Chromium only | Fastest; Safari and Firefox differences stay unproven | |
| Automated + my spot-check | All three engines plus a manual owner check | |

**User's choice:** Chromium+Firefox+WebKit

## Lockout visibility

| Option | Description | Selected |
|--------|-------------|----------|
| Rate-limited log warning | One warning naming the address and the protection, rate-limited; no UI change | ✓ |
| Log + dashboard feed | Also shown in the dashboard activity feed | |
| Nothing extra | Only the 429/403 response | |

**User's choice:** Rate-limited log warning

## Low-severity verdicts

| Option | Description | Selected |
|--------|-------------|----------|
| Fix if small, else ask | Fix small contained items; bring larger minor items to the owner; exploitable items always fixed | ✓ |
| Fix everything reproduced | Every reproduced item fixed regardless of size | |
| Always ask me | The owner triages every minor item | |

**User's choice:** Fix if small, else ask

---

## Claude's Discretion

- Response wording for 403/429; where the documentation goes; the real-uvicorn fixture and verdict-table structure; whether the reset-confirm limiter is aligned or its difference documented; how the warnings are rate-limited.

## Deferred Ideas

- FUT-15 equal username timing; dashboard visibility of lockouts; Phase 93 IN-01/IN-02.
