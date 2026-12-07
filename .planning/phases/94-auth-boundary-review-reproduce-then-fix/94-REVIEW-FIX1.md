---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-02T01:33:38Z
depth: standard
diff_base: 40fe293661b8282c662241f7a92132f43ddc6a2d
head: a63fcab3
files_reviewed: 13
files_reviewed_list:
  - triggarr/web/middleware.py
  - triggarr/web/routes.py
  - tests/test_basic_rate_limit.py
  - tests/test_boundary_paths.py
  - tests/test_boundary_proxy.py
  - tests/test_docs_accuracy.py
  - tests/test_github_workflows.py
  - tests/test_required_jobs_no_skip.py
  - .github/workflows/ci.yml
  - .github/scripts/ci-job-consistency.cjs
  - .github/scripts/ci-job-consistency.test.cjs
  - README.md
  - SECURITY.md
findings:
  critical: 1
  warning: 1
  info: 2
  total: 4
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 1)

**Reviewed:** 2026-12-02T01:33:38Z
**Depth:** standard
**Files Reviewed:** 13
**Status:** issues_found

## Summary

This review covers the fixes from `40fe2936..a63fcab3`: F001 (90eac15b is WR-01; c3d617ed and 9946640e are F001), WR-02, IN-01 and IN-02. The two commits that change only planning and backlog files were skipped.

Checks run at this head: the six changed pytest modules (326 passed), `ruff check triggarr/ tests/` (clean) and `node --test .github/scripts/ci-job-consistency.test.cjs` (88 passed). The JS convention check found nothing. Two temporary probes were run and then deleted, so the working tree is unchanged.

Results by fix:

- **F001: incomplete (CR-01).** The new re-check covers the wait for a small body and the wait for the password check. It does not cover a large or chunked body. On that path the handler reads the body after the re-check, so the upload can take as long as the client wants. A probe confirmed it: the password was rotated while a chunked Basic body was still arriving, and the protected handler ran, the response was 200, and the attempt unit was given back. Two things the reviewer was asked to check do hold. Nothing awaits between the re-check and the start of the handler. A settings save that keeps the same credentials still lets the request in, and a test covers this. Nothing new is logged, so no secret can leak; see IN-02 about the missing log line.
- **WR-01: regression (WR-01 below).** The fix now cuts the *decoded* values at `#`. A percent-encoded `#` is therefore treated as the end of the path, but a browser treats it as an ordinary path character. The old code rejected a `%23` traversal; this code lets it through. The `%3F` form already got through before this fix. Legitimate same-app paths, including ones with `#fragment` or `?query`, are still accepted.
- **WR-02: fixed.** The log message and the README no longer invite operators to trust any address that sends forwarded headers. The message contains only the peer address.
- **IN-01: fixed. The allowlist entry is as narrow as the existing ones.** `'browser-boundary::Upload boundary evidence': 'always()'` matches the existing `test::Upload test evidence` entry exactly. Both detectors still require the step to be the only step with that name in its job, to use `actions/upload-artifact@` and to have no `run:`. Any other condition is rejected, and tests in both languages pin this. An `always()` condition makes the step run in more cases, never fewer, so this entry cannot be used to skip required work. The upload covers one junit file with `if-no-files-found: warn`, and the browser tests only use test fixture credentials.
- **IN-02: fixed.** SECURITY.md now states the cap of 20 warnings per five minutes, and a test ties that wording to the values in `WarningThrottle`.

## Narrative Findings (AI reviewer)

## Critical Issues

### CR-01: F001 re-check misses the large/chunked-body path: the body arrives after the re-check, for as long as the client chooses

**File:** `triggarr/web/middleware.py:388-407` (re-check at 402-404, then `release` and `call_next` at 406-407)
**Issue:** The re-check runs once, before `call_next`. Large or chunked bodies (over 64 KiB, or sent with `Transfer-Encoding`) are not buffered by the middleware. The handler reads them inside `call_next`, after the re-check has already passed and after `basic_auth_limiter.release(reservation)` has given the unit back. Uvicorn has no time limit on reading a request body, so the client decides how long this takes.

Probe (temporary test, deleted afterwards). Use the existing `_RawRequest`, `hold_body` and `_rotate_credentials("password")` helpers. Send a chunked POST to `/echo` with the correct Basic credentials. Hold the body until the handler asks for it, then rotate the password and release the body. Result: `status 200`, the handler ran (`calls.echo` has one entry), a session cookie was set, and the limiter has 0 entries, so the unit was refunded.

Effect: suppose someone holds the old password, and the owner rotates it because they suspect a compromise. That person can open chunked POSTs ahead of time, trickle the bodies, and finish them after the rotation. Each one runs a state-changing handler as an authenticated user. Two examples are `/settings/api-key/regenerate`, whose response contains the new API key and gives lasting access through the API key, and `/settings/security`, which can switch the method to External. Because the body upload is unbounded, this window is longer than the password-check wait that F001 was about.

The session cookie in this case is signed with the pre-rotation secret, so it is useless. The handler's side effects are the harm. The new chunked test (`test_credentials_replaced_during_password_check_refuse_the_old_password[chunked-*]`) only rotates during the password check, so it does not exercise this path.
**Fix:** On the path that skips buffering, re-check the credentials when the last body message arrives, before the handler can act on it. If they changed, hand the handler a disconnect instead of the final chunk. The handler's `request.body()` or `request.form()` then raises `ClientDisconnect` and no work runs. Also move the refund so it only happens after a request that was re-checked:
```python
# unbounded-body branch, after credentials_ok and before call_next
def _recheck_on_last_chunk(receive):
    async def wrapped():
        message = await receive()
        if message["type"] == "http.request" and not message.get("more_body", False):
            if not _same_basic_credentials(auth, request.app.state.settings.auth):
                return {"type": "http.disconnect"}
        return message
    return wrapped
# install `wrapped` as the receive that call_next hands downstream (pure-ASGI wrapper or
# request._receive replacement), and release the reservation only for requests that never
# hit the refusal.
```
Add a regression with `hold_body` on a chunked request that rotates after `body_requested`, and assert the handler did not run, there is no cookie and no refund. Rejecting Basic requests with unbuffered bodies (413) is a simpler alternative, but it changes product behavior and needs an owner ruling.

## Warnings

### WR-01: `..` check now cuts the decoded forms at an encoded `#`, which reopens a sub-path escape that the old code blocked (`%3F` form still open)

**File:** `triggarr/web/routes.py:273-276`
**Issue:** `re.split(r"[?#]", value, maxsplit=1)[0]` runs on all three forms of the value: raw, once-decoded and twice-decoded. In the decoded forms, `#` and `?` come from `%23` and `%3F`. In the redirect target those are ordinary path characters, but the check treats them as the end of the path and ignores any `..` after them. Verified at this head:

| `next` value (root_path `/triggarr`) | `_safe_next_url` result | Browser resolves (WHATWG URL) |
|---|---|---|
| `/triggarr/%23/%2e%2e/%2e%2e/admin` | returned unchanged | `/admin` |
| `/triggarr/%3F/%2e%2e/%2e%2e/admin` | returned unchanged | `/admin` |

The `%23` row is a regression from 90eac15b: the old `split("?")` did not cut at `#`, so it rejected that value. The `%3F` row was already open before this fix. So WR-01, a post-login redirect that leaves the app's sub-path, is still open, now through an extra encoding. This affects the four callers at `routes.py:2015, 2105, 2148, 2172`. The new tests only cover a literal `#` and `?`.
**Fix:** Find the query or fragment only in the raw value, which is how the browser parses it. Then decode only the path part:
```python
raw_path = re.split(r"[?#]", next_param, maxsplit=1)[0]
once = unquote(raw_path)
for value in (raw_path, once, unquote(once)):
    if ".." in value.split("/"):
        return fallback
```
Add `/triggarr/%23/%2e%2e/%2e%2e/admin` and `/triggarr/%3F/%2e%2e/%2e%2e/admin` to the `test_boundary_paths.py` table, both expecting `/triggarr/`. Keep the `settings#section` and `?x=1` cases.

## Info

### IN-01: Session cookie is signed with a secret captured before the handler runs, so a Basic password change gets a stale cookie on top of the handler's fresh one

**File:** `triggarr/web/middleware.py:402, 407-416`
**Issue:** `current` is read before `call_next`. If the handler itself rotates the session secret (`/settings/password` or the reset flow), the handler sets a valid cookie. The middleware then adds a second `triggarr_session` Set-Cookie signed with the old secret, and browsers keep the last one. The old code (`auth.session_secret`) behaved the same way, so this is not a regression. The commit message says the cookie is now signed with "the current session secret", but that is only true as of the re-check.
**Fix:** After `call_next`, do not overwrite a `triggarr_session` cookie that the handler already set. Otherwise, re-read `request.app.state.settings.auth`, run `_same_basic_credentials(auth, latest)` again, and sign with `latest` only if that passes. Do not sign with a newer secret after a stale handler run (see CR-01).

### IN-02: Refusal after credentials were replaced is not logged

**File:** `triggarr/web/middleware.py:403-404`
**Issue:** The decode and control-character rejections log `basic_auth_rejected reason=...`, but the new refusal returns the challenge without logging anything. This refusal happens exactly when an operator would want a trace: someone using a password that was just rotated.
**Fix:** `logger.warning("basic_auth_rejected reason={reason} client_ip={ip}", reason="credentials_changed", ip=client_ip)`. This logs no username or hash, which keeps the redaction rules.

## Set aside (needs ruling)

### SA-01: Every auth method authorizes once, when the request starts

**Where:** `triggarr/web/middleware.py:298-308` (cookie and API key), and handlers that wait on `search_lock` (for example `routes.py:2316-2330`)
**Why excluded:** F001 and this round are scoped to Basic. A cookie or API-key request that is already in flight also keeps its authority if it uploads a slow body or queues on `search_lock` across a password or secret rotation. This is the same class as CR-01, but it comes from a pre-existing design that this diff did not change.
**Effect if left as is:** Someone holding a stolen session cookie or API key can still finish requests that were already open after the owner rotates the credentials, including regenerating the API key and reading the new one.
**Needs:** A ruling from the owner: in scope for 94 (a shared post-body re-check or a body-read deadline), defer to the backlog, or accept.

---

_Reviewed: 2026-12-02T01:33:38Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
