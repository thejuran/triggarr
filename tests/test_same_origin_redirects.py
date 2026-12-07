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
    pattern = re.compile(r"url_for\s*\(|base_url|request\.url\b(?!\.(?:path|scheme)\b)")
    offenders = [
        f"{path.relative_to(_ROOT)}:{n}"
        for path in (_ROOT / "templates").rglob("*.html")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []
