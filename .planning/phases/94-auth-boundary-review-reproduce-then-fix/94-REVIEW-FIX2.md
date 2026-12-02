---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-01T21:10:00Z
depth: standard
round: review-after-fixes 2
diff_base: 8512a3c67e39dc4af63327152c58a5136570638f
head: 22e9f0ca8c09d1c5aabbd1655f99a93dc8ab2b57
files_reviewed: 10
files_reviewed_list:
  - triggarr/web/middleware.py
  - triggarr/web/routes.py
  - triggarr/web/rate_limit.py
  - tests/test_basic_rate_limit.py
  - tests/test_boundary_paths.py
  - tests/test_boundary_realserver.py
  - tests/test_docs_accuracy.py
  - tests/test_boundary_verdicts.py
  - README.md
  - SECURITY.md
findings:
  critical: 0
  warning: 0
  info: 2
  total: 2
status: issues_found
---

# Phase 94: Code Review Report (review-after-fixes, round 2)

**Reviewed:** 2026-12-01T21:10:00Z
**Depth:** standard
**Files Reviewed:** 10
**Status:** issues_found (Info only; under the owner's stopping rule nothing here is fixed in-phase, both items go to the backlog)

## Summary

Reviewed `git diff 8512a3c6..22e9f0ca` (fixes 5961e3b7, 945f9708..d8fab32d, e0f6b724..ec053579, ad732288..5c126080, plus docs). No BLOCKER and no WARNING.

**CR-01 (413 for unbounded Basic bodies): holds.** The 413 check sits right after the `Basic ` prefix check, before `basic_auth_limiter.reserve`, decoding, the username compare and the password check, so it spends no unit, refunds nothing, runs no password check and sets no cookie. The answer is the same for every credential, and the server's use of Basic is already visible from the 401 `WWW-Authenticate` challenge, so the 413 adds nothing an attacker could learn. Every Basic request that reaches the password check now runs `await request.body()` in full before the check and before the F001 re-check. Starlette 1.10 `_CachedRequest` replays the cached body to the handler, so the handler cannot read body bytes after the re-check. I checked this against a real uvicorn 0.54 server with both parsers (h11 and httptools) using raw sockets:

| Framing | h11 | httptools | Handler saw |
|---|---|---|---|
| `Expect: 100-continue`, CL 5 | 100 then 200 | 100 then 200 | exactly 5 bytes, buffered before the check |
| `Expect: 100-continue`, CL 70000 | 413, no 100 sent | 413, no 100 sent | nothing |
| HTTP/1.1, body bytes but no CL and no TE | 200 | 400 (trailing bytes parsed as the next request) | 0 bytes |
| HTTP/1.0, no CL | 200 | 200 | 0 bytes |
| CL 3, 5 bytes sent (mismatch) | 200 | 200 | exactly 3 bytes; the rest is framed as a new request |
| `Content-Length: 5, 5` / duplicate CL | 200 (h11 dedups to one value) | 400 | 5 bytes |
| `Transfer-Encoding: identity` + CL | 400 | 400 | nothing |

uvicorn speaks HTTP/1.1 only (`triggarr/__main__.py`), so HTTP/2 framing (a body with no length) cannot reach the app directly. A reverse proxy converts it to CL or chunked framing, which this check covers. A `Content-Length` that is not plain digits is rejected by both parsers before the app runs, so the `int()` leniency in `_basic_body_is_bounded` (it accepts `+5`, `1_000` and surrounding spaces) cannot be reached in production. Wherever it fails, it fails toward 413.

**WR-01 redirect fix (5961e3b7): complete within the documented raw/once/twice policy.** The query and fragment are split off only at a raw `?`/`#`. The `..` segment test then runs on the raw path and on its once- and twice-decoded forms, with `/?#` all treated as segment ends. Checked: `.%2e`, `%2E.`, `%252e%252e`, `%2e%2e%2f`, `%2e%2e%3f`, `..%23x`, `%23/%2e%2e/...`, `%3F/%2e%2e/...` and `%2523/...` all fall back. A raw tab or newline inside `..` passes the check, but `RedirectResponse` sends it as `%09`/`%0A` in `Location`, and browsers do not treat that as a dot segment. A triple-encoded `%25252e%25252e` is accepted. That matches the documented two-decode policy and does not escape the sub-path in a browser. Legitimate paths are not rejected: `/triggarr/settings?x=1`, `/triggarr/settings#section`, `/triggarr/a/...` and `/triggarr/logs?f=../x` all pass through. The only extra rejections are paths that put `..` next to an encoded `%2F`, `%3F` or `%23`. The app never builds such a path (the middleware builds `next` with `quote(root_path + path, safe="/")`), and a rejected path just falls back to the sub-path root.

**IN-01 (cookie after the handler): correct for the routes that exist.** `change_password` sets its own cookie, which is now kept as the only one. `logout`'s `delete_cookie` is recognized as a session Set-Cookie and is no longer overwritten. A settings save that keeps the credentials and the secret still gets the middleware's cookie. A handler that rotates only the secret gets no cookie, rather than a stale one. There is one narrow case where a cookie is withheld: see IN-01 below.

**IN-02 (log line): correct.** The text is fixed and only the peer address is logged, through its own `WarningThrottle()` with the same defaults as the lockout throttle, which matches the SECURITY.md wording. The throttle is cleared by `reset_boundary_state`. The test checks that the username, the encoded header, the password and both hashes never appear in the log.

All 273 tests in the five touched test modules pass, and `ruff check triggarr/ tests/` is clean. The convention rule packs return no findings (the changed files are Python, which has no rule pack).

## Narrative Findings (AI reviewer)

## Info

### IN-01: A Basic request that itself switches the auth method away from Basic gets no session cookie

**File:** `triggarr/web/middleware.py:432-434` (with `triggarr/web/routes.py:2295-2320`, `save_security`)
**Issue:** After `call_next`, `_same_basic_credentials(auth, latest)` returns False when `latest.method != "Basic"`. So a cookie-less Basic request to `POST /settings/security` that switches the method to `Forms` gets no session cookie, even though the username, password hash and session secret are unchanged and a cookie signed with `latest.session_secret` would be valid under Forms. Before IN-01 that client got a valid cookie. Now its next page load redirects to `/login` and the user has to sign in again with the same password. The impact is small. A browser normally already holds a cookie from the `GET /settings` page that rendered the form, so the POST goes through the cookie step (step 4) and never reaches this code. Only cookie-less Basic clients (cookies blocked, or a script) are affected.
**Fix (backlog):** Base the withhold decision on the username and password hash only, ignoring the method change, and keep the session-secret comparison:
```python
def _same_identity(verified: AuthConfig, current: AuthConfig) -> bool:
    return secrets.compare_digest(verified.username.encode(), current.username.encode()) and secrets.compare_digest(
        verified.password_hash.get_secret_value().encode(), current.password_hash.get_secret_value().encode()
    )
# after call_next:
if _response_sets_session_cookie(response) or latest.method not in ("Basic", "Forms") or not _same_identity(auth, latest):
    return response
```
Alternatively, accept the current behavior and record it as intended ("changing the method signs the Basic client out").

### IN-02: The unparsable or negative `Content-Length` branch of the 413 rule has no test

**File:** `triggarr/web/middleware.py:56-60`; `tests/test_basic_rate_limit.py` (no case)
**Issue:** The fix description says CR-01 covers "an unparsable Content-Length", but no test sends `content-length: abc` or `-1` through the middleware. The 413 tests cover only chunked bodies, bodies over the cap and the 65,536/65,537 boundary. In production both uvicorn parsers reject such headers before the app runs (verified above), so this is a coverage gap rather than a reachable defect. Still, a future edit that turns `except ValueError: return False` into `return True` would go unnoticed. The `int()` leniency (`+5`, `1_000`) is also untested.
**Fix (backlog):** Add one in-process case to the existing parametrized refusal test:
```python
@pytest.mark.parametrize("length", ["abc", "-1", "1e3"])
async def test_unparsable_content_length_is_refused_with_413(monkeypatch, length):
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    raw = await _post_raw(app, b"x", headers={"content-length": length}, content_length=None)
    _assert_refused_413(raw, calls, gate, spy)
```

## Set aside (needs ruling)

### SA-01: `Expect: 100-continue` (and body-read timing) tells a client whether the username is correct

**Where:** `triggarr/web/middleware.py:393-402`
**Why excluded:** This behavior predates this round. The old bounded-body branch read the body after the username check in the same way. It is also a consequence of the owner-accepted D-02 rule that a wrong username never reads the body or runs a password check, which already gives a timing difference. CR-01 did not introduce it and does not make it worse.
**Effect if left as is:** With a small body and `Expect: 100-continue`, a correct username receives `HTTP/1.1 100 Continue` before the 401/200, while a wrong username receives a 401 with no `100` (observed on both h11 and httptools). A guesser can confirm the username without spending password guesses beyond the normal per-attempt unit. The username is normally low-secrecy (often `admin`), and every probe still costs one attempt unit.
**Needs:** Ruling from the owner: accept it as part of D-02, or backlog it (one option is to read the bounded body before the username compare, so both paths look the same on the wire).

---

_Reviewed: 2026-12-01T21:10:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
