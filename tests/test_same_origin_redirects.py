"""Handler redirects are same-origin paths that keep the sub-path (94 FIX8 WR-02, Greptile 4764909827).

Behind an HTTPS proxy that is not in TRUSTED_PROXY_IPS the app sees http and the upstream host. A
redirect built from them (``request.url_for``) sends the browser to ``http://<upstream>``; after a
password reset or sign-in that response also carries a fresh session cookie. The behavioural tests pin
the redirects that issue a session; the source scan pins that no handler or template builds an
absolute in-app address at all, so a later edit cannot reintroduce one silently.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests.test_boundary_cookies import _login, _reset_confirm

_UPSTREAM = "http://triggarr-upstream:9696"
_ROOT = Path(__file__).resolve().parent.parent / "triggarr"


def _assert_path(location: str, expected: str) -> None:
    assert location.split("?")[0] == expected, location
    assert "triggarr-upstream" not in location


@pytest.mark.parametrize("root_path", ["", "/triggarr"])
def test_login_redirect_is_a_same_origin_path(root_path):
    _, response = _login(_UPSTREAM, root_path=root_path)
    assert response.status_code == 303
    _assert_path(response.headers["location"], f"{root_path}/")


@pytest.mark.parametrize("root_path", ["", "/triggarr"])
def test_logout_redirect_is_a_same_origin_path(root_path):
    client, _ = _login(_UPSTREAM, root_path=root_path)
    response = client.post("/logout")
    assert response.status_code == 303
    _assert_path(response.headers["location"], f"{root_path}/login")


def test_reset_confirm_redirect_is_a_same_origin_path(tmp_path):
    response = _reset_confirm(tmp_path, _UPSTREAM)
    assert response.status_code == 303
    _assert_path(response.headers["location"], "/")


def test_no_handler_builds_an_absolute_in_app_address():
    """Only ``triggarr/web/urls.py`` may name ``url_for``; request.url may be read only for its scheme or path."""
    offenders = []
    for path in _ROOT.rglob("*.py"):
        if path == _ROOT / "web" / "urls.py":
            continue
        tree = ast.parse(path.read_text())
        # Reading only the scheme (cookie Secure flag) or the path of request.url builds no address.
        component_reads = {
            id(node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr in {"scheme", "path"}
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in {"url_for", "base_url"}:
                offenders.append(f"{path.relative_to(_ROOT)}:{node.lineno} .{node.attr}")
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "url"
                and getattr(node.value, "id", "") == "request"
                and id(node) not in component_reads
            ):
                offenders.append(f"{path.relative_to(_ROOT)}:{node.lineno} request.url")
    assert offenders == []


def test_no_template_builds_an_absolute_in_app_address():
    # Templates read request.url only for the current path (nav highlight); never headers, scope or scheme.
    pattern = re.compile(r"url_for\s*\(|base_url|request\.url\b(?!\.path\b)|request\.headers|request\.scope")
    offenders = [
        f"{path.relative_to(_ROOT)}:{n}"
        for path in (_ROOT / "templates").rglob("*.html")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []


# _slash_redirect_target (triggarr/web/urls.py, 95-16) builds the trailing-slash redirect from the root path
# and the route path only and refuses a "//" result; its behaviour is tested in tests/test_app_path.py and
# tests/test_compat_regressions.py.
_SAFE_CALLS = {"app_path", "_safe_next_url", "_slash_redirect_target"}


def _assignments(func: ast.AST, name: str) -> list[ast.expr]:
    return [
        node.value
        for node in ast.walk(func)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
    ]


def _same_origin(expr: ast.expr | None, func: ast.AST) -> bool:
    """True when ``expr`` can only be a same-origin path: built by app_path/_safe_next_url, or the root path."""
    if isinstance(expr, ast.Call):
        return isinstance(expr.func, ast.Name) and expr.func.id in _SAFE_CALLS
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        right = expr.right
        return _same_origin(expr.left, func) and isinstance(right, ast.Constant) and isinstance(right.value, str)
    if isinstance(expr, ast.IfExp):
        return _same_origin(expr.body, func) and _same_origin(expr.orelse, func)
    if isinstance(expr, ast.JoinedStr):
        # The middleware's f"{root_path}/login?..." form: the root path first, then a literal "/...".
        values = expr.values
        return (
            len(values) >= 2
            and isinstance(values[0], ast.FormattedValue)
            and isinstance(values[0].value, ast.Name)
            and values[0].value.id == "root_path"
            and isinstance(values[1], ast.Constant)
            and str(values[1].value).startswith("/")
        )
    if isinstance(expr, ast.Name):
        values = _assignments(func, expr.id)
        return bool(values) and all(_same_origin(v, func) for v in values)
    return False


def _redirect_targets(tree: ast.AST):
    """(function, expression) for every redirect URL and HX-Redirect/Location header value."""
    for func in ast.walk(tree):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(func):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "RedirectResponse":
                url = next((k.value for k in node.keywords if k.arg == "url"), node.args[0] if node.args else None)
                yield func, node, url
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values, strict=True):
                    if isinstance(key, ast.Constant) and str(key.value).lower() in {"hx-redirect", "location"}:
                        yield func, node, value
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and str(target.slice.value).lower() in {"hx-redirect", "location"}
                    ):
                        yield func, node, node.value


def test_every_redirect_is_built_from_a_same_origin_helper():
    """94 FIX9 WR-01: each redirect, HX-Redirect and Location value comes from app_path, _safe_next_url,
    _slash_redirect_target or the root path, so none can be rebuilt from the scheme, Host header, scope or
    url_path_for."""
    offenders, seen = [], 0
    for path in sorted((_ROOT / "web").glob("*.py")):
        for func, node, expr in _redirect_targets(ast.parse(path.read_text())):
            seen += 1
            if not _same_origin(expr, func):
                offenders.append(f"{path.relative_to(_ROOT)}:{node.lineno} in {func.name}")
    assert seen >= 15, f"only {seen} redirects found; the scan no longer sees them"
    assert offenders == []
