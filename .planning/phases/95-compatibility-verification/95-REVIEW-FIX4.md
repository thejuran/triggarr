---
phase: 95-compatibility-verification
reviewed: 2026-12-07T17:44:04Z
depth: standard
review_range: 9e16a85339b58be79ac65789b1ced5dcd8b075cf..5e2ce9e5569eec9f6ea06cccf40bee55c60eae53
vibe_check_pass3_private_import_resolved: true
files_reviewed: 1
files_reviewed_list:
  - triggarr/web/urls.py
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Phase 95: Code Review Report (FIX4, review after the vibe-check pass 3 private-import fix)

**Reviewed:** 2026-12-07T17:44:04Z
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (Info only)

Scope: `git diff 9e16a853..5e2ce9e5 -- triggarr tests docs .github`. The only change in that range is `eb350fdb` (`fix(review-pass-3)`), a one-line import change in `triggarr/web/urls.py`. `5e2ce9e5` changes only `.planning/` (the backlog, the FIX3 dispositions and Codex evidence). I read its FIX3 additions only to check what they claim about the fix.

## Summary

**The vibe-check pass 3 private-import warning (95-REVIEW IN-02) is resolved.**

- **Same function.** In the installed Starlette (`.venv`, 1.10.0, matching `uv.lock`), `starlette.routing.get_route_path is starlette._utils.get_route_path` returns `True`. `starlette/routing.py:17` imports the name from `starlette._utils`, and the router itself calls it at lines 254, 339, 407 and 719. The object `urls.py` binds is therefore the one it bound before, and the call sites are unchanged.
- **No private Starlette imports remain.** `grep -rn "starlette\._" triggarr/` finds nothing. The only other user, `triggarr/web/middleware.py:15`, already used `from starlette.routing import get_route_path`, so the two modules now agree.
- **Import order.** The name is merged into the existing `from starlette.routing import Match, Router, get_route_path` line. isort ordering (classes then functions, case-sensitive) is satisfied, and `uv run ruff check triggarr/ tests/` reports `All checks passed!`.
- **Behaviour is unchanged.** Apart from the import, the file is byte-identical. `_slash_redirect_target` still calls `get_route_path(scope)` and `get_route_path(other_scope)` on the same arguments, so the root-path stripping, the `//` guard, the `?`/`#`/`\` re-escaping and the byte-for-byte query encoding (95 FIX1 WR-01) are untouched. `app_path` and `install_same_origin_slash_redirect` do not use the import.
- **Tests.** `uv run pytest tests/test_compat_regressions.py tests/test_app_path.py tests/test_same_origin_redirects.py -q` gave 217 passed. The only warning is Starlette's `httpx` test-client deprecation, which predates this range.
- **The `5e2ce9e5` claims are accurate** for the fix itself (public-path import, ruff clean). Its full-suite figure (5135 passed, 1 skipped) was not re-run here; only the three targeted modules above were.

## Narrative Findings (AI reviewer)

## Info

### IN-01: `starlette.routing.get_route_path` is a re-export, not a documented API

**File:** `triggarr/web/urls.py:15` (also `triggarr/web/middleware.py:15`)

**Issue:** The commit message and the FIX3 note call the new import "public". It avoids the underscore module, which is the improvement the reviewers asked for. But `starlette/routing.py` defines no `__all__`, and `get_route_path` reaches it only through `routing.py:17`'s own `from starlette._utils import get_route_path`. Starlette does not document the helper. A future Starlette release could move or rename it in `_utils` and drop the incidental re-export, and both `urls.py` and `middleware.py` would then fail at import time. The failure would be loud (the app would not start, and CI would fail on the upgrade), not silent misrouting, so this is advisory. Nothing in the range is wrong.

**Fix:** No change is required for this phase. If it is wanted later, pin the assumption with a one-line test so a Starlette bump fails with a clear message instead of an `ImportError` at collection:

```python
def test_get_route_path_reexport_is_starlettes_helper():
    import starlette._utils
    import starlette.routing
    assert starlette.routing.get_route_path is starlette._utils.get_route_path
```

Alternatively, keep a single local wrapper in `urls.py` that both modules import, so a future move touches one line.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-07T17:44:04Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-07)

- **IN-01:** backlogged in `.planning/backlog/MAINTENANCE.md` under the stopping rule. The round has no blocker or warning.

## Paired Codex pass on b4c6bb90: INCOMPLETE; the owner approved vibe-check as fallback for this head

- **Attempt a1** (`codex/b4c6bb903185-pre-merge-a1.*`): INCOMPLETE. The review declared itself incomplete because many changed plans were not read. One finding, `codex:b4c6bb903185:a1:F001` (low): the expected status for a failed form sign-in in `95-03-PLAN.md` Task 3 is wrong. The tests expect the real behavior. Backlogged.
- **Attempt a2** (`codex/b4c6bb903185-pre-merge-a2.*`): INCOMPLETE. It declared itself incomplete because plans and part of the tests were not fully read, and it reported no findings. It inspected all production-code changes and ran 146 focused tests, which passed.
- **Narrower review refused:** a run limited to the change since `9e16a853` was refused before Codex started (`base is not on origin/main`). That rule is a safeguard and was left as is. No evidence was produced.
- **Owner decision (2026-12-07), for this exact head `b4c6bb9031856e9dec16f8af89d85742338157db` only:** vibe-check pass 4 is the recorded independent-review fallback. Context: Codex completed the full-scope review of `9e16a853` (pre-merge a1, one low finding, backlogged). The only code change since then is the one-line import in `eb350fdb`, which FIX4 reviewed. This approval does not carry over to any later head.
- **Fallback reviewer result: vibe-check pass 4 (deep) on `b4c6bb90`, 2026-12-07.** It reviewed `9e16a853..b4c6bb90` with 7 lanes (bugs, security, architecture, impact, compliance, language-python, framework-fastapi). The pass-3 Warning was closed by independent re-checks from architecture, impact and bugs. Nothing new reached the threshold. The only listed row is the Medium the owner deferred on pass 3. It was closed out (`.turingmind/REVIEW.md`, APPROVED, state format 53; state archived `95-compatibility-verification.json.archived-2026-12-07`). The lanes' sub-threshold notes all restate FIX4 IN-01 (the undeclared re-export), which is already backlogged.
