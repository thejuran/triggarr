---
phase: 95-compatibility-verification
reviewed: 2026-12-08T01:48:58Z
depth: standard
review_kind: review-after-fixes (FIX6)
range: c8b94b4f~2..c8b94b4f -- tests (code change: b830918e)
files_reviewed: 1
files_reviewed_list:
  - tests/compat/test_matrix_nginx.py
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 95: Code Review Report (FIX6, review after fixes)

**Reviewed:** 2026-12-08T01:48:58Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (Info only)

## Summary

Commit b830918e changes only `test_nginx_host_rewrite_api_key_client_is_unaffected`. It adds two lines inside the
client block and one assert. It also rewrites the docstring.

**WR-01 is closed.** I compared the new body with the pre-83bb2654 body (`git show b4c6bb90`). The restored check
matches the original. It sends `flows.wrong_sign_in` through the Host-rewriting proxy with
`{"Origin": None, "Sec-Fetch-Site": None}`. `_browser_headers` drops `None` values, so the request carries neither
header. The test then asserts `flows.COUNTED` (200), not 403. The fix runs inside the window that starts when
`blocked_before` is read (line 196) and ends at the `blocked` delta (line 213). That is the ordering FIX5 asked
for. If this request were refused as cross-site, two checks would catch it: the 200 assertion and the zero-delta
assertion.

**Limiter allowance.** `SIGN_IN_LIMIT` is 10. The `nginx_host_rewrite` environment is module-scoped and used only
in this module. Before this test, the row's other sign-in attempts are refused with 403 by the Origin check (the
browser default-behavior test and the two forged-forwarded-host POSTs). `new_api_key` signs in correctly on the
application's own address. This wrong sign-in is the only counted wrong attempt in the row, which is the same
count the row had before 83bb2654. The only test after it, `..._slash_redirect_stays_on_the_public_address`, sends
GET requests only and never signs in. The row has no limiter test. Nothing depends on the full allowance.

**Shared client state.** The wrong sign-in reuses the `httpx.Client` that sent the API-key requests. I checked
whether a cookie from an earlier response could ride along. In `triggarr/web/middleware.py:457`, only the
Basic-auth path sets a session cookie. API-key requests in Forms mode never set one, so the client's cookie jar
is empty. A cookie would not change a wrong sign-in's outcome anyway.

The original body also checked `/health` and got 200. That check was not restored. This is acceptable:
`test_nginx_host_rewrite_login_page_loads` already proves the row is reachable through the proxy, and WR-01 was
about the no-Origin form POST, not about `/health`.

ruff reports no issues on the file. The conventions pack returned no findings. The owner reports that the nginx
host-rewrite row passed 5/5 against a locally built image. I did not re-run it.

The fix adds no new defect. The only finding is a wording leftover.

## Narrative Findings (AI reviewer)

## Info

### IN-01: Test name and the zero-delta assert message still describe only a key client

**File:** `tests/compat/test_matrix_nginx.py:184,214`
**Issue:** The test now also covers a client that sends no key at all (the no-Origin wrong sign-in). The
docstring was updated to say so. The function name (`..._api_key_client_is_unaffected`) and the failure message
on line 214 ("... for a key client") still describe only the API-key client. If the restored sign-in were refused
as cross-site, the line 212 assert would fail first, so the line 214 message would rarely be misleading in
practice. A reader of a JUnit report would still see a name that understates the test's scope.
**Fix:** Change only the message on line 214, for example `"... line(s) for clients that send no Origin"`. Do
not rename the test. Its node ID is recorded in `95-MATRIX-VERDICTS.md`, `95-05-PLAN.md` and the stored Codex
evidence, and renaming it would break that traceability.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-08T01:48:58Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-08)

- **IN-01:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule. The round has no blocker or warning, so this review loop ends here.
