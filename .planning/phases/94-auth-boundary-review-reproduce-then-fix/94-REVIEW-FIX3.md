---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-02T03:25:49Z
depth: standard
files_reviewed: 4
files_reviewed_list:
  - triggarr/web/rate_limit.py
  - tests/test_basic_rate_limit.py
  - tests/test_docs_accuracy.py
  - SECURITY.md
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 3)

**Reviewed:** 2026-12-02T03:25:49Z
**Depth:** standard
**Files Reviewed:** 4
**Range:** `54c6ff691639ba842c53b049bcf9de8930bb9cff..5b6ff41d` (83abdbcb, 604d19b7, 2efbefe2; 5b6ff41d is planning/backlog only and not reviewed as source)
**Status:** issues_found (Info only; under the owner's stopping rule nothing here is fixed in-phase)

## Summary

There are no BLOCKER or WARNING findings. The eviction fix is correct, and the new SECURITY.md sentence is accurate. There is one Info item, which goes to the backlog.

`uv run pytest tests/test_basic_rate_limit.py tests/test_docs_accuracy.py -q`: 87 passed. `ruff check` on the changed files is clean.

## Narrative Findings (AI reviewer)

### Eviction (`triggarr/web/rate_limit.py:74-84`), checked one case at a time

Each case was confirmed with a scratch script using a patched `time.monotonic`.

- **Every record expired:** every record is pruned to empty and deleted. The size check then fails, so `min()` never runs on an empty dict, and only the new address remains. Confirmed result: `{'n': [500]}`.
- **Mix of expired and live attempts (Codex 54c6ff69 a1 F001):** each record is cut down to its live attempts before ranking. A record with 10 attempts of which 1 is live now ranks below a record with 6 live attempts. The new test `test_capacity_pressure_ranks_records_by_live_attempts_not_expired_ones` pins this. It would fail against the old rule, which ranked by the unpruned length (6 < 10) and dropped "v".
- **Every record equally loaded (OD-5):** exactly one record is dropped. The tie goes to the oldest live attempt, then to dict insertion order. Confirmed result: "a" dropped, `['b','c','n']` kept. This is the residual the owner accepted.
- **Tie-break correctness:** timestamps are only ever appended from `time.monotonic()`. Release removes a single value and pruning keeps the order, so every list stays sorted. `self.failures[k][0]` is therefore the oldest live attempt, as the docstring says. After pruning no list is empty, because empty records were deleted, so `[0]` cannot raise.
- **No self-eviction:** the eviction branch only runs when `ip not in self.failures`, so the new address can never be the record that gets dropped.

### Accounting for in-flight reservations

- Pruning replaces each record's list with a new list object (`self.failures[key] = live`). `release()` looks the list up again in `self.failures` and removes by value (`entries.remove(reservation.timestamp)`). It never holds on to the old list. No caller keeps a reference to a record's list: `middleware.py:364/427` and `routes.py:2049-2075` only hold the `AttemptReservation` tuple or the dict itself, and the dict is still mutated in place. The `_login_failures` alias stays valid.
- Pruning only removes timestamps where `now - t >= window`. The limit check (`_limited_at`) already treats those as gone, so pruning another address's record cannot change whether that address is limited, or its `Retry-After`. That value comes from `min(live)`, which pruning leaves unchanged.
- A reservation whose timestamp was pruned, or whose record was dropped, makes its later `release()` a silent no-op. That matches the documented contract ("Silent no-op when the address or the entry is already gone") and what `_limited_at` already did. The unit was already outside the window, or the record was dropped under OD-5. Confirmed: a record holding an in-flight live reservation that loses the OD-5 tie is dropped, and the later `release(r)` is a no-op, with no exception and no change to other records.

### Complexity

Still bounded, single pass. The cost is O(N x k) per new address, and only when the table is full (N <= `max_tracked_ips` = 10,000; k <= `max_attempts` live entries per record, because `reserve` refuses at the limit). It is followed by one O(N) `min`. Measured on a full table of 10,000 x 10 live records: about 5.7 ms per insertion, against about 2.3 ms for the previous rule. The constant factor is discussed under Set aside, because performance is outside v1 scope.

### SECURITY.md sentence (2efbefe2)

The sentence is accurate against `middleware.py:341-405`:

- A wrong username returns the challenge at line 391-392, before anything reads the body. A correct username reaches `await request.body()` at line 397-399. Under uvicorn, both the h11 and httptools protocols send the interim `100 Continue` lazily on the app's first `receive()`. So only a request with the correct username gets it.
- "Each such probe still spends one failed-attempt unit" holds: `reserve()` at line 364 runs before the username comparison. A wrong username and a wrong password both keep their unit. Only a fully correct sign-in releases its unit, and then the probe is no longer a probe.
- Requests that are locked out (429), that fail to decode or contain control characters, and chunked or oversized requests (413) all return before the body is read. That is consistent with the sentence's scope.
- The text matches the 94-OWNER-DECISIONS.md fix-round-2 entry ("accepted as part of D-02"). The paragraph test in `test_docs_accuracy.py:199-206` requires all five phrases in the same paragraph as the timing sentence, which is the correct paragraph.

### Convention pack

`verify conventions --check` reported "file-name-casing should be camel" for `rate_limit.py` and `SECURITY.md`. Neither is a JS/TS file, so no rule pack applies. A Python module in snake_case and a root-level `SECURITY.md` both follow this repository's conventions. These were discarded as false positives, not emitted.

## Info

### IN-01: The `Expect: 100-continue` username signal documented in SECURITY.md has no test of the actual behavior

**File:** `tests/test_docs_accuracy.py:199-206` (documentation), `triggarr/web/middleware.py:391-399` (behavior)
**Issue:** The new docs test only checks that the wording is present. No test shows that a correct-username Basic request with `Expect: 100-continue` gets an interim `100 Continue` and a wrong-username request does not. If the order in `_handle_basic_auth` changes later, for example the body is read before the username comparison (which would remove the signal), or the interim response is suppressed, SECURITY.md would become wrong and no test would catch it. The documented, owner-accepted behavior is pinned only by prose. This is a gap in test coverage, not a defect in the code.
**Fix:** Add one real-server case in `tests/test_boundary_realserver.py`. Over a raw socket, send `Expect: 100-continue` with a small `Content-Length`, once with the correct username and a wrong password and once with a wrong username. Assert that `HTTP/1.1 100 Continue` arrives only in the first case, and that both cases cost one unit. Backlog under the stopping rule.

## Set aside (needs ruling)

### SA-01: Full-table eviction rebuilds every record's list on each new address

**Where:** `triggarr/web/rate_limit.py:76-81`
**Why excluded:** Performance is outside v1 review scope, and the cost is bounded (O(N x k), at most 10,000 x 10). Pruning is required for correct ranking, so this is not a correctness defect.
**Effect if left as is:** The extra cost only appears when 10,000 distinct client addresses are tracked within 5 minutes. In that case each request from a new address blocks the event loop for about 5.7 ms instead of about 2.3 ms. Someone spraying many addresses could slow the UI somewhat faster than before, though it was already possible with the old rule. A normal home deployment never fills the table. An optional cheap mitigation: lists are sorted, so skip records whose first entry is still live (`if now - entries[0] < window: continue`). That avoids allocating a new list for every fully-live record and measured about 3.2 ms. Ranking is unchanged.
**Needs:** Owner ruling: accept as is, or backlog the fast-path skip.

---

_Reviewed: 2026-12-02T03:25:49Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
