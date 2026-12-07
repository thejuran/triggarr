---
phase: 94-auth-boundary-review-reproduce-then-fix
reviewed: 2026-12-07T01:50:00Z
depth: standard
review_range: 5fb1367f88493361ea5ce85d6734dcac04c335e4..852ceb0ba9ba498cb75933569446842faf1b9ac2
fix9_wr01_resolved: partial
files_reviewed: 1
files_reviewed_list:
  - tests/test_same_origin_redirects.py
findings:
  critical: 0
  warning: 2
  info: 3
  total: 5
status: issues_found
---

# Phase 94: Code Review Report (review after fixes, round 10)

**Reviewed:** 2026-12-07T01:50:00Z
**Depth:** standard
**Files Reviewed:** 1
**Range:** `5fb1367f88493361ea5ce85d6734dcac04c335e4..852ceb0ba9ba498cb75933569446842faf1b9ac2` (852ceb0b; `git diff 5fb1367f..HEAD~1 -- tests` touches only `tests/test_same_origin_redirects.py`)
**Status:** issues_found (two WARNINGs, three Info; no BLOCKER)

## Summary

852ceb0b makes two changes, both in `tests/test_same_origin_redirects.py`:
- It tightens the template regex. Templates may now read `request.url` only as `.path`. `.scheme`, `request.headers` and `request.scope` are refused.
- It adds `test_every_redirect_is_built_from_a_same_origin_helper`. This is an AST rule over `triggarr/web/*.py`. It finds every `RedirectResponse(...)` URL, every dict literal with an `HX-Redirect`/`Location` key, and every `x["HX-Redirect"] = ...` assignment. Each value must be one of:
  - a call to `app_path` or `_safe_next_url`;
  - such a value followed by `+ "<literal>"`;
  - an `if/else` whose two branches both pass;
  - `f"{root_path}/..."`;
  - a name whose every plain `=` assignment in the function passes.

  The test also asserts that the scan sees at least 15 redirects.

**FIX9 WR-01 is partly resolved.**
- The class of regression WR-01 described is now caught. I re-applied FIX9's seven mutations to a scratch copy of 852ceb0b, and each one fails `tests/test_same_origin_redirects.py` (m3 fails 4 tests, the rest fail 1 each). The unmutated copy passes all 8. This confirms the author's claim.
- The rule covers all 20 redirect sites that exist today (18 in `routes.py`, 2 in `middleware.py`; listed by running the rule's own `_redirect_targets` on the tree).
- WR-01's suggested fix (exact `Location` assertions under `root_path` `""` and `"/triggarr"`) was not taken. The static rule replaces it. That is a reasonable choice, because `tests/test_app_path.py` pins `app_path` itself under both root paths.
- The rule is easy to get past, though. A name rebound by anything other than a plain `=`, a parameter, a redirect written through a module alias, or a header set with `headers.append` all pass it. Two such edits applied to real handlers (b1, b4 below) also pass the owning behavioural test files. So the specific harm WR-01 named can still land unnoticed through an ordinary-looking edit. See WR-01 and WR-02. FIX9 IN-01's template part is resolved.

**Bypass probes.** Each row is one edit to a scratch copy of 852ceb0b. I checked that each copy imported its own `triggarr` package.

| Probe | Edit | `test_same_origin_redirects.py` | Owning tests |
|---|---|---|---|
| b1 | `remove_instance` (routes.py:1502): keeps `settings_url = app_path(...)` and adds `settings_url: str = f"{request.url.scheme}://{request.headers['host']}" + settings_url` | **passes (8/8)** | **passes**: `test_web`, `test_removed_instance_lifecycle` (251 passed) |
| b2 | `middleware.py:295`: `root_path = <scheme+Host> + request.scope.get("root_path", "")...` | **passes (8/8)** | caught by `test_auth_middleware.py::test_needs_setup_browser_redirects_to_setup` (`'http://testserver/setup' == '/setup'`) |
| b3 | `save_security` (routes.py:2334): `from fastapi import responses as _r; return _r.RedirectResponse(url=<scheme+Host> + app_path(...))` | **passes (8/8)**; the scan sees 19, which is still ≥ 15 | **passes**: `test_auth_routes`, `test_web` (306 passed) |
| b4 | `remove_instance` (routes.py:1267): `response.headers.append("HX-Redirect", <scheme+Host> + app_path(...))` | **passes (8/8)** | **passes**: `test_web`, `test_removed_instance_lifecycle` (251 passed) |

I also ran a direct probe of `_same_origin`/`_redirect_targets` on snippets:
- **Pass the rule:** a parameter with a safe fallback assignment; `AnnAssign`, `AugAssign`, walrus, a `for` target or tuple unpacking that rebinds a name already assigned safely; a parameter that a nested function shadows with a safe assignment; a module-level `def app_path` or `import … as app_path`; `f"{root_path}/…"` where `root_path` is a parameter or comes from the Host header; `_safe_next_url(x, request.headers["host"])`; `app_path(...) + "/evil.example"`.
- **Not seen at all:** `headers.update([...])` with a list, `headers.append`, `headers.setdefault`, a header name held in a constant, `responses.RedirectResponse`, `RedirectResponse as Redirect`, `Response(headers=dict(location=…))`, a module-level `RedirectResponse`, and redirects built in helpers outside `triggarr/web/*.py` (non-recursive `glob`).
- **Caught:** unsafe left-hand side of `+`, `headers.update({...})` with a dict literal, and the case from the brief where a name is assigned safely in the outer function and unsafely in a nested one. `_assignments` walks nested functions too, so that last case is flagged (conservative).

**Template regex.** No false positives on current templates. The only `request.` read in `triggarr/templates/**/*.html` other than `app_path(request, …)` is `base.html:18` (`{% set current_path = request.url.path %}`), used only in `==` comparisons for the nav highlight, and the regex allows it. Remaining gaps are in IN-03.

**`seen >= 15`.** Today the scan sees 20. The floor catches a scan that goes completely blind, but it lets up to five redirects drop out of the scan silently (b3 shows one). See IN-01.

**Other effects.** The change only touches tests. The new module-level helpers start with `_`, so pytest does not collect them. The module docstring still says "pins that no handler or template builds an absolute in-app address at all". That remains broader than what the scans check (FIX9 IN-01, backlogged). No secrets and no new log calls.

Commands run:
- `.venv/bin/ruff check --no-cache tests/test_same_origin_redirects.py`: all checks passed.
- `.venv/bin/python -m pytest -p no:cacheprovider tests/test_same_origin_redirects.py -q` in the repo: 8 passed.
- Mutant and probe runs in `/private/tmp/claude-501/s/365406397657/scratchpad/fix10/` (`mutate.py`, `probe.py`, `count.py`; a `git archive` of 852ceb0b in `base/`). I did not use `uv run`. No repository file was changed apart from this report. The pre-existing `.planning/config.json` modification was left untouched.

Convention checks: no JS/TS files are in scope, so the rule packs do not apply.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: The rule follows a name only through plain `=` assignments, so a parameter or any other rebinding passes

**File:** `tests/test_same_origin_redirects.py:91-96, 119-121`
**Issue:** `_assignments` collects only `ast.Assign` nodes whose target is a bare `Name`. A name counts as safe when at least one such assignment exists and all of them pass. Other ways to bind the same name are ignored:
- function parameters;
- `x: str = …` (`AnnAssign`) and `x += …` (`AugAssign`);
- `(x := …)`, `for x in …`, `with … as x`, and `x, y = …`.

The most realistic open-redirect shape passes the rule:

```python
async def h(request, next: str = ""):
    if not next:
        next = app_path(request, "dashboard")
    return RedirectResponse(url=next, status_code=303)
```

Here a user-supplied `next` is sent as the redirect whenever it is non-empty. Probe b1 (an `AnnAssign` added in `remove_instance`) passes this file and the owning behavioural tests. A user behind an unlisted HTTPS proxy who removes an instance would be sent to `http://<upstream>/settings`.

There is a related false pass: `_assignments` also collects assignments from nested functions. A safe assignment inside an inner function therefore "proves" a parameter of the same name in the outer function safe.
**Fix:** Collect every binding of the name in the function's own scope. Stop at nested `FunctionDef`/`Lambda`, and treat names declared `nonlocal`/`global` as unsafe. Count any binding that is not a plain `=` or a valued `AnnAssign` as unsafe:

```python
def _bindings(func, name):
    if name in {a.arg for a in (*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs)}:
        return None  # a parameter: never trusted
    values = []
    for node in _own_scope_walk(func):          # ast.walk that does not descend into nested defs/lambdas
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == name:
            parent = node.parent                 # set parents once per tree
            if isinstance(parent, ast.Assign) and node in parent.targets:
                values.append(parent.value)
            elif isinstance(parent, ast.AnnAssign) and parent.value is not None:
                values.append(parent.value)
            else:
                return None                      # AugAssign, walrus, for, with, tuple unpacking...
    return values
```

### WR-02: Common ways to write a redirect are invisible to the scan, so they are never checked

**File:** `tests/test_same_origin_redirects.py:125-145, 152`
**Issue:** `_redirect_targets` only recognises three forms:
- a call whose function is the bare name `RedirectResponse`;
- a dict literal with a constant `HX-Redirect`/`Location` key;
- a subscript assignment with that constant.

It only reads `triggarr/web/*.py` (`glob`, not `rglob`), and only inside function bodies. The following are never seen:
- `responses.RedirectResponse(...)` or `RedirectResponse as Redirect`;
- `headers.append(...)`, `headers.setdefault(...)`, or `headers.update([...])` with a list;
- a header name held in a constant;
- `Response(status_code=303, headers=dict(location=...))`;
- a redirect built in a helper outside `triggarr/web/` (for example `triggarr/auth/`) or in a `triggarr/web/` subpackage;
- a module-level response.

Probes b3 and b4 rewrite real handlers to emit `http://<upstream>/settings` and pass every test. FIX9 WR-01's harm returns through a one-line refactor that looks harmless.
**Fix:**
1. Walk `_ROOT.rglob("*.py")` for redirect producers.
2. Treat any `Name` or `Attribute` whose name is `RedirectResponse` (and any import alias of it) as a producer.
3. Flag every call to `.append`, `.setdefault`, `.update` or `.__setitem__` on a `.headers` attribute, and every `headers=` keyword, whose arguments contain a constant `hx-redirect`/`location`, unless the value passes `_same_origin`.
4. Fail when a `headers=` value or a header key is not a literal the scan can read.

## Info

### IN-01: The `seen >= 15` floor leaves five redirects of slack

**File:** `tests/test_same_origin_redirects.py:157`
**Issue:** The scan sees 20 sites today (18 in `routes.py`, 2 in `middleware.py`). The floor is high enough to catch a scan that goes blind (for example a rename of `RedirectResponse`). But up to five sites can move into an unseen form (WR-02, b3) with no signal.
**Fix:** Pin the exact set of `(file, function)` pairs, or at least `seen >= 20`. Add a comment that adding or removing a redirect requires updating the number. The churn is one line per new redirect, and that is the moment a reviewer should look anyway.

### IN-02: Safe helpers are trusted by name, not by value

**File:** `tests/test_same_origin_redirects.py:101-118`
**Issue:**
- **Calls:** `ast.Call` passes on the bare name `app_path`/`_safe_next_url`. A module-level `def app_path` or `from x import y as app_path` passes, and so does `_safe_next_url(n, request.headers["host"])`. With an empty `next`, `_safe_next_url(None, "http://evil")` returns `"http://evil/"`.
- **f-strings:** the `JoinedStr` branch trusts any variable named `root_path` without tracing where it came from (b2 passes the rule; only a middleware behavioural test catches it).
- **`+` with a literal:** the `BinOp` branch accepts any string literal on the right. With root path `""`, `app_path(request, "dashboard") + "/evil.example"` yields `//evil.example`, a protocol-relative address on another host.

All of these need a developer to write them; none takes user input directly.
**Fix:**
- Accept `app_path` only when the module imports it from `triggarr.web.urls` and does not rebind it.
- Require the second argument of `_safe_next_url` to be `request.scope.get("root_path", …)`.
- Trace `root_path` with the same binding check as WR-01, allowing `request.scope.get("root_path", …)` (with `.rstrip("/")`).
- Require a right-hand literal to start with `?` or `#`.

### IN-03: The template regex can be sidestepped by aliasing `request`, and `base_url` is unanchored

**File:** `tests/test_same_origin_redirects.py:78`
**Issue:** There are no false positives today. The regex is textual, though:
- `{% set r = request %}{{ r.headers.host }}`, `request|attr("headers")` and `request["headers"]` are not matched.
- `base_url` and `url_for\s*\(` have no word boundary, so an identifier such as `database_url` or `some_url_for(` in inline template JS would be a false positive. This predates the range.

`login.html` is also rendered by `test_same_origin_pages`, but templates that no test renders rely on this regex alone (FIX8 IN-02).
**Fix:** Add `\b` anchors (`\bbase_url\b`, `\burl_for\s*\(`). Optionally refuse `{% set … = request %}` and `request\s*\[` / `request\|attr`.

## Set aside (needs ruling)

### SA-01: The trailing-slash redirect still builds an absolute `http://` address behind an unlisted HTTPS proxy (carried from FIX8/FIX9 SA-01)

**Where:** Starlette `redirect_slashes` (pinned by `tests/test_boundary_realserver.py`, `test_slash_redirect_location_is_absolute_from_host`)
**Why excluded:** Unchanged in this range. Per the FIX9 disposition it stays in Phase 95 and is presented to the owner with the #75 acceptance request.
**Effect if left as is:** A user who opens a trailing-slash URL behind an unlisted HTTPS proxy is sent to `http://<upstream>/...`. No app-generated request carries a token or password there.
**Needs:** The owner's confirmation, already requested, that it stays deferred to Phase 95.

---

_Reviewed: 2026-12-07T01:50:00Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **WR-01, WR-02:** owner decision 2026-12-06: stop the hardening loop and backlog both. This is an exception to the Phase 94 stopping rule for this round only. The product code is correct (no finding against it). The rule catches every realistic regression tried (FIX9 m1-m7), and the page and redirect tests stay in place. The four FIX10 bypasses (b1-b4) need deliberately unusual code and are recorded in the backlog.
- **IN-01 to IN-03:** backlogged under the stopping rule.
- **SA-01 (trailing-slash redirect, 95-16):** owner decision 2026-12-06: it stays in Phase 95.
