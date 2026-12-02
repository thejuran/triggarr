---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-02T20:58:12Z
depth: standard
head: 5da2afc04a582257ed4d115259c83e07c9d83888
diff_base: aa47940f1f215504193d6ffcea60e82607e58d16
files_reviewed: 1
files_reviewed_list:
  - tests/test_boundary_proxy.py
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 4)

**Reviewed:** 2026-12-02T20:58:12Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (Info only, no BLOCKER or WARNING)

## Summary

The only code change in `aa47940f..5da2afc0` is in `tests/test_boundary_proxy.py:185-187`. `test_hostile_header_does_not_change_response` now sends an `X-Forwarded-For` header with 900 entries instead of 3000. The header value is 12,598 bytes and the whole request is about 12.76 KB, which leaves about 3.6 KB of room under h11's 16,384-byte incomplete-request limit (uvicorn 0.54.0, h11 0.16.0, `h11_max_incomplete_event_size` left at its default of None).

Questions from the brief:

1. **Does the test still prove its claim?** Yes, for the response path it was written to check. The peer `127.0.0.1` is not among the entries, so `_warn_untrusted_forwarder` (`triggarr/web/middleware.py:240-256`) still does the full split and membership check across all 900 entries and reaches the warning branch. The function has no size-dependent branch, cap or truncation, so 900 entries goes through the same code path as 3000. The stress case of 10,000 entries (about 140 KB) is still covered at function level by `test_warning_function_never_raises_and_returns_nothing` (`_MANY`, line 171).
2. **Is it deterministic now?** Yes. I checked this empirically against `RealServer` by sending the request over a raw socket, both in one piece and split into 1000-, 4096- and 20000-byte writes with 10 ms pauses between them:
   - h11 with 900 and 1100 entries returned `200 OK` for every split.
   - h11 with 3000 entries returned 200 in one write. With 1000-byte writes the server refused the request with "Invalid HTTP request received" and closed the connection, so the next write failed with a broken pipe. This confirms the CI root cause (run 46811740892).
   - httptools returned 200 for every size and split.

   A request under 16 KiB can never trip the incomplete-event check, however TCP splits it. `uv run pytest tests/test_boundary_proxy.py -k hostile` passed for both parsers.
3. **Is any coverage lost?** Yes, a little (IN-01). The end-to-end check for a header over 16 KiB is gone for httptools as well as h11, and httptools is the parser production actually uses.
4. **Does any other test have the same >16 KiB header pattern?** No. I scanned every test file that uses `RealServer` or `raw_request`: `tests/browser_boundary/conftest.py`, `tests/test_basic_rate_limit.py`, `tests/test_boundary_paths.py`, `tests/test_boundary_proxy.py`, `tests/test_boundary_realserver.py` and `tests/test_boundary_verdicts.py`. The only large repeated values were `"a" * 32` (an API key, `test_basic_rate_limit.py:871`) and the in-process `_MANY` scope (no socket, so no h11 limit). No other test sends a header or request target that could exceed 16 KiB to an h11 `RealServer`.

## Narrative Findings (AI reviewer)

## Info

### IN-01: Production's parser (httptools) no longer gets an end-to-end check with a header over 16 KiB

**File:** `tests/test_boundary_proxy.py:181-188`
**Issue:** Production builds `uvicorn.Config` without `http=` (`triggarr/__main__.py:73-81`) and installs `uvicorn[standard]` (`pyproject.toml:18`). That means `auto` picks httptools, which accepted a 42 KB `X-Forwarded-For` header end to end in every split I tried. A client can therefore deliver headers well over 16 KiB to the production middleware. The fix lowered the size for both parsers, but only h11 needed it. The end-to-end "a large hostile header changes nothing" check now stops at about 12.6 KB, below the sizes the production parser actually accepts. Risk is low: the function-level test covers 10,000 entries, and the call at `middleware.py:279` is unconditional and wrapped in `try/except Exception`. Graded Info for that reason, not a regression in behavior.
**Fix:** Pick the size per parser so the production parser keeps the large case and h11 stays under its limit:
```python
_HOSTILE_ENTRIES = {"h11": 900, "httptools": 3000}  # h11 refuses >16 KiB split across TCP reads (400 before the app)
...
hostile = client.get("/health", headers={"X-Forwarded-For": ", ".join(["198.51.100.1"] * _HOSTILE_ENTRIES[http])})
```

### IN-02: The test never shows that the detection code ran on the hostile request, and it compares only status and body

**File:** `tests/test_boundary_proxy.py:183-188`
**Issue:** This gap existed before this change and was not introduced by it. The test asserts only `(status_code, text)` equality. It does not capture logs, so it does not prove the hostile request reached `_warn_untrusted_forwarder`. A refactor that skipped the check (for example by moving it behind the exempt-path return for `/health`) would still pass. Response headers are also not compared, unlike `test_forwarded_header_has_no_other_effect`, which normalizes and compares them. The new comment documents one way the server can answer before the app runs, but the assertion would also pass if both requests were refused the same way. For example, if a future parser limit refused the hostile request, `plain` would still be 200, so that case does fail. A shared refusal of both, though, would not be caught.
**Fix:** Wrap the hostile request in `_Captured()`, assert that `cap.warnings()` has exactly one entry, and assert `hostile.status_code == 200`. Optionally also compare headers other than `date`.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-02T20:58:12Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
