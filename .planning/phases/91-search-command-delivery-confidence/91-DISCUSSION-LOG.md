# Phase 91: Search-Command Delivery Confidence - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-11-29
**Phase:** 91-search-command-delivery-confidence
**Areas discussed:** Grab tracking, Error replies, Card & History wording, Side effects

Pre-answered (not asked): grading and failure counter (DELIV-04, owner 2026-11-15); confirm step deferred (FUT-14); queue ordering already marks on attempt (DELIV-06).

---

## Grab tracking

| Option | Description | Selected |
|--------|-------------|----------|
| Watch it | Keep watching for a download; grabbed if one arrives, else ends 'unconfirmed' (not 'unresolved') | ✓ |
| Close it at once | Terminal 'unconfirmed', never checked | |
| Watch, always unconfirmed | Watch, but badge stays 'unconfirmed'; download only noted in detail | |

**User's choice:** Watch it. "That preserves useful results without treating an uncertain command as a confirmed search that found nothing."

| Option | Description | Selected |
|--------|-------------|----------|
| Only if grabbed | Grabbed counts in numerator and denominator; otherwise excluded from both | ✓ |
| Leave them all out | Never in stats | |
| Count like accepted | Counted like any accepted search | |

**User's choice:** Only if grabbed — a confirmed grab counts in both numerator and denominator; otherwise excluded from both.

---

## Error replies

| Option | Description | Selected |
|--------|-------------|----------|
| Split by kind | 4xx fail no retry; 502/504 unconfirmed no retry; other 5xx keep single retry | ✓ |
| Cautious: no retries | 4xx fail; every 5xx unconfirmed | |
| Keep today's retry | All error replies retried once | |

**User's choice:** Split by kind.

---

## Card & History wording

| Option | Description | Selected |
|--------|-------------|----------|
| Append when >0 | "…, 2 unconfirmed" only when nonzero | ✓ |
| Always show the count | Always "…, 0 unconfirmed" | |
| Separate warning line | Amber line under the main line | |

**User's choice:** Append when >0.

| Option | Description | Selected |
|--------|-------------|----------|
| Amber 'unconfirmed' | Amber badge, tooltips, filter option, green 'grabbed' if download arrives | ✓ (tooltips tightened) |
| Gray 'unconfirmed' | Same but muted gray | |
| Keep 'searched' while watching | Switch to 'unconfirmed' only on expiry | |

**User's choice:** Amber, with tooltips tightened so they don't imply the command never reached the app: while watching "Triggarr couldn't confirm this search was accepted; still watching for a download."; after expiry "Triggarr couldn't confirm this search was accepted. No download was detected during the watch period. It may or may not have run."

---

## Side effects

| Option | Description | Selected |
|--------|-------------|----------|
| No, confirmed only | last_successful_search moves only on a confirmed accept | ✓ |
| Yes, update it | Unconfirmed counts for the timestamp | |

**User's choice:** No, confirmed only — preserves the distinction between an attempted search and confirmed success.

| Option | Description | Selected |
|--------|-------------|----------|
| No escalation | Card count + one warning log per cycle; no connection change | ✓ |
| Warn after a streak | New streak counter and card warning | |

**User's choice:** No escalation; add streak tracking later if repeated uncertainty proves too easy to miss.

---

## Claude's Discretion

- Outcome-value mechanism (via Phase 90 shared pending predicate), pending-cap treatment, POST retry-split implementation and PoolTimeout classification, tally/record field shape and back-compat, log wording, README placement, test structure.

## Deferred Ideas

- Streak warning for repeated unconfirmed cycles (backlog candidate).
- FUT-14 confirm step (already deferred).
