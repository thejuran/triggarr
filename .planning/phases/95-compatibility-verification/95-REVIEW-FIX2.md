---
phase: 95-compatibility-verification
reviewed: 2026-12-07T02:50:19Z
depth: standard
review_range: ae26353f7fcecd9d7e657540c2953c57037ebf2f..c5f994ce0b1b28f0e8c5b8d9fe5ae71aa52ba47a
fix1_wr01_resolved: true
files_reviewed: 2
files_reviewed_list:
  - triggarr/web/urls.py
  - tests/test_compat_regressions.py
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 95: Code Review Report (FIX2, review after the FIX1 fixes)

**Reviewed:** 2026-12-07T02:50:19Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (Info only)

Scope: `git diff ae26353f..c5f994ce -- triggarr tests`. That is the single commit `c5f994ce`, which fixes 95-REVIEW-FIX1 WR-01 in `_slash_redirect_target` (`triggarr/web/urls.py:55-59`) and adds tests to `tests/test_compat_regressions.py:364-387`. The docs commit `c37fcee4` (FIX1 dispositions, 95-REVIEW correction) is outside this range. I read it only to confirm that the 95-REVIEW WR-01 disposition (line 226) now records the query half as fixed in the FIX1 round.

## Summary

**FIX1 WR-01 is resolved.** The helper no longer decodes the query as latin-1. It now passes each byte through:

- bytes 0x21-0x7E, except `#`, are kept as they are;
- every other byte is written as `%XX`.

`RedirectResponse` quotes with `safe=":/%#?=@[]!$&'()*+,;"` (Starlette 1.10.0, checked in the installed source). It keeps `%` as it is, so each byte arrives encoded exactly once: raw `q=\xc3\xa9` becomes `q=%C3%A9`, and `\xff` becomes `%FF`. Unlike `.decode()`, this cannot raise on invalid UTF-8.

**The author's uvicorn claim is confirmed.** I sent raw requests to a real uvicorn 0.54.0 server, using `RealServer` with `http="h11"` (h11 0.16.0) and with `http="httptools"` (httptools 0.9.0), with and without `/triggarr`:

- `GET /login/?q=\xc3\xa9` and `GET /login/?\xff` both get `400 Bad Request` before the app runs, on both parsers.
- `\t` and `\x7f` in the query also get 400 on both.
- Production uses `uvicorn[standard]` with `http` left at `auto`, so it runs on httptools.

So the double-encoding was not reachable over HTTP in this product. The fix is still correct for any ASGI server that passes raw bytes on.

**An already-valid query is never changed.** I compared the old and new helper end to end (helper output passed through the same `quote(..., safe=...)` that `RedirectResponse` applies) for all 256 single-byte queries:

- They differ only for 0x80-0xFF (the fix itself) and for `#` (0x23).
- No other ASCII byte changes.
- `%`, `+`, `&`, `=` and `;` pass through unchanged. For example, `a=%2B+b&c=d;e` stays `a=%2B+b&c=d;e` and `next=%2Fsettings` stays as it is.
- A lone `%` and an invalid escape like `%zz` are left alone by both versions. They are not re-encoded to `%25`, which matches the old behaviour.
- Space (0x20) is excluded from the pass-through range, so it is now encoded by the helper as `%20`. Before, `quote` encoded the decoded space as `%20`. The output is identical, and a raw space cannot reach the app anyway, because it ends the request line.
- Characters such as `"<>`{|}^\` still pass the helper and are then encoded by `quote` (`%22%3C...`), as before. A real h11 server confirmed this.

**The `#` change is deliberate and safe.** A raw `#` in a request target is invalid under RFC 9112, and browsers never send one:

- httptools strips the fragment before the app sees it, so production is unaffected. With httptools, `/login/?a=1#x` still gives `Location: /login?a=1`.
- h11 passes `#` into `query_string`. Before the fix, that gave `Location: /login?a=1#x`, which turns the tail into a fragment. It now gives `/login?a=1%23x`, which keeps the bytes the server received.

**The result stays on the same origin, and the Location header cannot break.** The path half (`target`) is untouched by this commit. The query is appended after `?`, so it cannot change the authority. I checked every one of the 65,536 two-byte queries: each resulting Location is printable ASCII only (0x21-0x7E, so no CR/LF/space and no header injection), parses with an empty netloc, has path `/login` and has no fragment. Real-server probes of `?//evil.com` and `?@evil.com` returned `/login?//evil.com` and `/login?@evil.com` (and the `/triggarr` equivalents). Both are relative paths with a query.

**The tests do what FIX1 says.** I ran them in a scratch copy of `c5f994ce`, once as committed and once with `urls.py` restored from `ae26353f`:

- **Without the fix:** `test_slash_redirect_target_keeps_the_query_bytes[utf8]`, `[invalid-utf8]` and `[hash]` fail. `[already-encoded]` and the new real-server test pass, as FIX1's disposition states. They guard against the regression and do not demonstrate the bug.
- **With the fix:** 531 tests pass across `test_compat_regressions.py`, `test_same_origin_redirects.py`, `test_app_assembly.py`, `test_app_path.py`, `test_web.py` and `test_auth_routes.py`. `ruff check triggarr tests` is clean.
- The helper test asserts the helper's string, not the final Location header. The real-server test covers the remaining step, because it pins that `%C3%A9` survives `RedirectResponse` unchanged.

**No other effects.** `query_string` is bytes per the ASGI spec, and the old `.decode` had the same requirement. An empty query still adds no `?`. Nothing else calls `_slash_redirect_target` besides `_same_origin_not_found` and the test, and nothing else in `triggarr/` changed in this range. No secrets, no logging, no new imports.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The comment says "printable ASCII as is", but space is encoded

**File:** `triggarr/web/urls.py:55-58`

**Issue:** The comment says printable ASCII passes through as is. The condition `0x20 < b < 0x7F` excludes space (0x20), which is printable, so space becomes `%20`. Behaviour is correct and identical to before. The comment simply does not match the code, and a later reader might "fix" the bound to `>=` to match it. That would also be harmless, since `quote` encodes a space anyway.

**Fix:** Reword the comment, for example: "visible ASCII (0x21-0x7E) as is; space, controls, non-ASCII bytes and `#` (which would start a fragment) percent-encoded."

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-07T02:50:19Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **IN-01:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule. The round has no blocker or warning, so the review loop for this fix ends here.

## Paired Codex pass on 0aa4181a (contract run, pre-merge a1)

- **Status:** complete on `0aa4181a70f4477880b2d89a268b993fa87dbf2b` (base `6212e471`), trusted mode. Evidence: `codex/0aa4181a70f4-pre-merge-a1.*`; the transcript is withheld.
- **Codex `0aa4181a70f4:a1:F001` (medium): the nginx sub-path example's bare-prefix redirect drops the published port.** Fixed in `477844d7` (`absolute_redirect off`, plus a new matrix check across all three sub-path rows) and `f529b995` (pinned minimum 84). The new check was run against the locally built image: it fails without the fix (`https://127.0.0.1/triggarr/`), and the full 84-test matrix passes with it.
