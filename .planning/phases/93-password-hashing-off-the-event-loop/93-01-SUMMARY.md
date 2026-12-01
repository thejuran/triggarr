---
phase: 93-password-hashing-off-the-event-loop
plan: 01
subsystem: auth
tags: [bcrypt, anyio, asyncio, capacity-limiter, cancellation]
requires: []
provides:
  - hash_password_async / verify_password_async in triggarr/auth.py
  - per-event-loop 2-slot limiter (_get_hash_limiter, _reset_hash_limiters, _hash_concurrency)
affects: [93-02, 93-03]
tech-stack:
  added: []
  patterns: [slot held by a shielded inner task and released in its done-callback]
key-files:
  created: [tests/test_auth_hashing_async.py]
  modified: [triggarr/auth.py, pyproject.toml, uv.lock]
key-decisions:
  - "No 72-byte early return in verify_password_async; sync core stays the only source of results"
  - "anyio>=4.15 floor; lock stays at 4.15.1"
requirements-completed: [HASH-03, HASH-02]
duration: ~35 min
completed: 2026-11-30
---

# Phase 93 Plan 01: Async bcrypt wrappers Summary

Bounded (min(2, cores)) bcrypt offload through anyio worker threads, where a cancelled request keeps its slot until its hash really finishes.

## Commits
- 11607ffa test(93-01): cap, queue and parity tests
- 7694ca74 feat(93-01): wrappers with a two-slot cap
- 92ded700 test(93-01): cancellation tests (RED)
- 92ded700 is the RED test commit; c15e2956 feat(93-01): keep the hash slot until the hash finishes on cancellation

## Test classes (before -> after)
Task 1 (all 10 tests, 13 cases): RED before (AttributeError) -> pass after.

Task 2 against Task 1's direct `run_sync(limiter=...)` form:
- test_cancel_running_hash_keeps_slot_until_hash_finishes: RED (`borrowed_tokens` was 1, expected 2) -> pass
- test_cancel_burst_never_exceeds_cap: RED (`max_in_flight` 4, expected 2) -> pass
- test_cancel_capacity_restored_after_burst_with_disconnects: RED (`max_in_flight` 4, expected 2) -> pass
- test_cancel_then_worker_error_is_reported_without_sensitive_details: RED (no record logged) -> pass (exactly one record)
- test_cancel_waiting_hash_holds_no_slot: PASS pin, passed both times
- Guards: test_cancel_then_worker_error_is_retrieved_and_slot_released and test_worker_error_propagates_to_waiting_caller passed before and after.

Final gate: `uv run pytest tests/ -x -q` = 4109 passed, 1 skipped; `uv run ruff check triggarr/ tests/` clean. Acceptance greps all matched (shield 1, acquire 1, release 2, `limiter=` 0, `logger.` 1, forbidden names 0, no removed lines in auth.py, only the new test file changed under tests/).

## Deviations from Plan

**1. [Rule 1 - Test defect] Capacity-restored test was not RED as first written**
- Found during: Task 2 RED run. It passed against the direct form because it released the gate immediately after cancelling.
- Fix: added a 100 ms settle, `borrowed_tokens == 2` and `max_in_flight == 2` assertions before release; it then failed as planned.
- Cost if wrong: a test that cannot detect early release; low, now verified red.

**2. [Rule 3 - Tooling] uv lock rewrote `revision = 5` to `3`**
- Local uv version difference; reverted that line so the lock diff is only the two anyio entries in the triggarr block (anyio 4.15.1 untouched).
- Cost if wrong: lock churn; low.

## Known Stubs
None.

## Threat Flags
None. The one new log call passes only the exception type name.

## Self-Check: PASSED
Files and commits above exist; STATE.md and ROADMAP.md untouched.
