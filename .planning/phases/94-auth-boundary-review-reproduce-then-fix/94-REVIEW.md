---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-01T00:00:00Z
depth: standard
files_reviewed: 38
files_reviewed_list:
  - triggarr/web/middleware.py
  - triggarr/web/rate_limit.py
  - triggarr/web/routes.py
  - triggarr/auth.py
  - triggarr/__main__.py
  - triggarr/templates/reset.html
  - triggarr/templates/settings.html
  - .github/workflows/ci.yml
  - .github/scripts/release-policy.cjs
  - .github/scripts/ci-job-consistency.test.cjs
  - README.md
  - SECURITY.md
  - tests/realserver.py
  - tests/conftest.py
  - tests/browser_boundary/__init__.py
  - tests/browser_boundary/conftest.py
  - tests/browser_boundary/engines.py
  - tests/browser_boundary/run_engines.py
  - tests/browser_boundary/test_browser_boundary.py
  - tests/test_auth_hashing_async.py
  - tests/test_basic_rate_limit.py
  - tests/test_boundary_basic.py
  - tests/test_boundary_cookies.py
  - tests/test_boundary_eviction.py
  - tests/test_boundary_headers.py
  - tests/test_boundary_login.py
  - tests/test_boundary_origin.py
  - tests/test_boundary_paths.py
  - tests/test_boundary_proxy.py
  - tests/test_boundary_realserver.py
  - tests/test_boundary_sec_fetch.py
  - tests/test_boundary_verdicts.py
  - tests/test_browser_boundary_runner.py
  - tests/test_ci_gate.py
  - tests/test_docs_accuracy.py
  - tests/test_github_workflows.py
  - tests/test_required_jobs_no_skip.py
  - tests/test_root_path.py
findings:
  critical: 0
  warning: 2
  info: 2
  total: 4
status: issues_found
---

# Phase 94: Code Review Report

**Reviewed:** 2026-12-01
**Depth:** standard
**Files Reviewed:** 38
**Status:** issues_found
**Range:** `081fb8ac..3f13f3f3`

## Summary

Reviewed the auth-boundary changes: the Basic-auth limiter with reservation, the login abort for clients that leave while waiting for a hash slot, the Sec-Fetch-Site and Origin checks, exact exempt-path matching with ROOT_PATH, the post-login `next` redirect rule, security headers on every response including the 500 handler, the untrusted-proxy warning, and the new `browser-boundary` CI job. Owner decisions OD-1 to OD-5 were treated as accepted behavior.

What was checked and holds up:
- **Limiter accounting.** The Basic reservation is taken on arrival and given back only on a verified success with the client still connected. Decode failures, control characters, wrong usernames, wrong passwords, disconnects and cancellations all keep the unit. `_run_bounded` gives back the hash slot on both the abort path and an `abort_if` exception, and there is no `await` between acquiring the slot and the abort check, so cancellation cannot leak a slot.
- **Exempt paths.** `is_exempt_path` and Starlette's router both use `get_route_path`, so they agree. Look-alikes (`/loginx`, `/healthz`), `/..` paths and doubled slashes are not exempt, and no route under an exempt prefix reaches protected handlers.
- **Cross-site check.** `_same_origin` rejects `null`, userinfo, a bad port and Host values with extra text. Header-less clients are allowed, as documented.
- **500 handler.** Starlette's `ServerErrorMiddleware` sends the response from the handler and then re-raises, so the error is still logged server-side and no error text reaches the client.
- **Hard-coded paths.** No root-absolute template attributes or redirects are left.
- Full test suite: 4625 passed, 1 skipped. `ruff` is clean. The convention packs for the two `.cjs` files returned no findings; there is no pack for Python.

There are two real defects. First, the new rule that keeps the post-login redirect inside the sub-path can be bypassed with a `#` fragment. Second, the untrusted-proxy warning can be set off by any client, and the README tells operators to consider trusting the address it names.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: The sub-path rule for the post-login redirect can be bypassed with a fragment (`/<root>/..#`)

**File:** `triggarr/web/routes.py:274`
**Issue:** When a ROOT_PATH is set, `_safe_next_url` is meant to reject any `next` value that has a `..` path segment, so that sign-in cannot redirect outside the sub-path (documented in its own docstring). The check removes only the query (`value.split("?")[0]`), not the fragment. So with `next=/triggarr/..#` the last segment is `..#`, which is not equal to `..`, and the value is returned unchanged. Starlette's `RedirectResponse` keeps `#` and `.` as they are, so the browser receives `Location: /triggarr/..#`, resolves the dot segment and lands on `/` of the host. The same happens with `/triggarr/.%2e#`: browsers treat `%2e` as a dot in dot segments. This was confirmed with a probe: `_safe_next_url("/triggarr/..#", "/triggarr")` returns `/triggarr/..#`, which resolves to `https://h/`. This is a same-origin redirect, not a cross-origin one. On a shared reverse-proxy host, though, it sends a user who has just signed in to another application's path (for example `/` or `/../sonarr`) through a link an attacker crafted, which is exactly what the sub-path rule exists to stop.
**Fix:** Strip both the query and the fragment before splitting into segments, and treat a segment that is a dot once decoded as a dot segment:
```python
from urllib.parse import urlsplit
...
for value in (next_param, decoded, fully_decoded):
    path_part = urlsplit(value).path  # drops ?query and #fragment
    if any(seg in ("..", ".") or unquote(seg) in ("..", ".") for seg in path_part.split("/")[1:]):
        return fallback
```
(Or reject any `#` in `next` outright, since no redirect the app generates contains one.) Add regression cases for `/<root>/..#`, `/<root>/..#x` and `/<root>/.%2e#`.

### WR-02: Any client can set off the untrusted-proxy warning, and the docs tell operators to consider trusting the address it names

**File:** `triggarr/web/middleware.py:200-229`, `README.md:309`
**Issue:** `_warn_untrusted_forwarder` fires whenever a request carries `X-Forwarded-For` and the peer address is not among its entries. A client connecting directly, with no proxy at all, sets it off just by adding the header (curl, a browser privacy extension, or an attacker on the LAN). The log line says "forwarded headers from this address are ignored because it is not in TRUSTED_PROXY_IPS; all clients behind it share one sign-in limit". README line 309 then tells the operator "that line names the address to consider adding". An operator who follows that advice for an attacker's address gives that host the ability to forge its client address. That is the same rate-limit evasion the docs warn about for `TRUSTED_PROXY_IPS=*`, limited to one host. OD-2 approved detection only. This is not a trust decision in code, but the operator guidance turns detection into a trust recommendation that an attacker can trigger. The code docstring records one blind spot (a proxy that lists itself) but not this false-positive case.
**Fix:** Word the log message and the README as a conditional, and say how to tell the two cases apart:
```python
logger.warning(
    "untrusted_proxy_forwarded_headers peer={ip} -- a request from this address carried X-Forwarded-For, "
    "which is ignored because the address is not in TRUSTED_PROXY_IPS. If this is your reverse proxy, add it; "
    "if it is not, do NOT add it (any client can send this header)",
    ip=client_ip,
)
```
README: replace "that line names the address to consider adding" with "if the address it names is your reverse proxy, add it to `TRUSTED_PROXY_IPS`; never add an address you do not recognise, because any client can send this header." Add a test that pins the conditional wording.

## Info

### IN-01: The `browser-boundary` job keeps no evidence artifact

**File:** `.github/workflows/ci.yml:388-405`
**Issue:** The job is called the "three-engine boundary evidence" and writes `browser-boundary.xml`, but it never uploads it. `browser-e2e` and `test` both upload their results with `actions/upload-artifact`. Under the D-06 rules the per-engine pass counts are the evidence behind verdict rows R1, R5 and R6a. Once the run log expires they exist only in the step summary.
**Fix:** Add an `actions/upload-artifact` step (the same pinned SHA as the other jobs) with `if: always()`, `path: browser-boundary.xml`, `retention-days: 14`.

### IN-02: SECURITY.md describes the lockout-warning throttle only per address

**File:** `SECURITY.md:30` (same wording for the proxy warning at `README.md:309`)
**Issue:** The docs say `basic_auth_locked_out` is logged "at most once per address every five minutes". `WarningThrottle` also caps all addresses together at 20 warnings per 5 minutes (`rate_limit.py`, `max_per_interval=20`). After 20 locked-out addresses in a window, a lockout from a new address is not logged at all. That is a sensible bound, but an operator reading the docs would expect one line for every locked-out address.
**Fix:** Add "and at most 20 such lines in total every five minutes" to both sentences.

## Set aside (needs ruling)

### SA-01: Auth runs before the cross-site check, so cross-site Basic requests still run a password check and set a session cookie

**Where:** `triggarr/web/middleware.py` `install_security_middleware` (order: headers, then auth, then cross-site check)
**Why excluded:** This order is a documented design choice in the phase ("auth still runs before the cross-site check"), not a defect introduced here.
**Effect if left as is:** In Basic mode, a cross-site page can make a victim's browser, which has cached Basic credentials, send state-changing requests. Each one takes a hash slot and runs bcrypt, then gets a 403 that also carries a fresh `Set-Cookie` session. No state changes and the unit is given back, so the effect is wasted CPU and a pointless cookie, not a bypass.
**Needs:** A ruling: accept, or move the `Sec-Fetch-Site: cross-site` refusal ahead of the Basic handler in a later phase.

### SA-02: Tracebacks of unhandled errors skip the redacting log sink

**Where:** `triggarr/web/middleware.py` `_internal_error_response`; `triggarr/__main__.py` (no stdlib-to-loguru intercept)
**Why excluded:** This predates the phase. The new handler keeps Starlette's existing re-raise, and uvicorn then logs the traceback through the stdlib `logging` module, not loguru.
**Effect if left as is:** The client sees no error text (correct). The server-side traceback, however, bypasses the project's redacting sink. An exception message that happened to contain credential material would be written unredacted. No current path that does this was found.
**Needs:** A ruling: defer to a hardening backlog item (an intercept handler that routes `uvicorn.error` through the redacting sink), or accept.

---

_Reviewed: 2026-12-01_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
