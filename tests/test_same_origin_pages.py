"""Pages never point the browser at the scheme or host the app believes it has (Greptile 4764909827).

Behind an HTTPS proxy that is not in TRUSTED_PROXY_IPS, the app sees plain HTTP and the upstream host
name. Forms, links and htmx requests built from that would send the browser (with a reset token and a
new password, or a stored API key) to ``http://<upstream>``. Every in-app address on these pages must be
a path on the page's own origin, with the deployment sub-path kept. The signed-in pages are covered
in ``tests/test_web.py`` (``test_signed_in_pages_use_same_origin_paths``), which has the app state they need.
"""

from __future__ import annotations

import re

import httpx
import pytest

from tests.realserver import build_production_app
from tests.test_auth_routes import _configured_auth
from triggarr.models.config import AuthConfig

_UPSTREAM = "http://triggarr-upstream:9696"
_ADDRESS = re.compile(r'(?<![\w-])(?:action|href|src|hx-get|hx-post|hx-delete)="([^"]*)"')


def _client(app, root_path: str = "") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 123), root_path=root_path)
    return httpx.AsyncClient(transport=transport, base_url=_UPSTREAM)


def assert_same_origin(html: str, root_path: str) -> None:
    assert "triggarr-upstream" not in html, "a page address carries the upstream host"
    addresses = [a for a in _ADDRESS.findall(html) if a and not a.startswith(("#", "javascript:"))]
    assert addresses, "no addresses found; the pattern no longer matches the templates"
    for address in addresses:
        if address.startswith(("https://", "mailto:")) and "triggarr-upstream" not in address:
            continue  # external links (docs, project page) are not in-app addresses
        assert address.startswith("/") and not address.startswith("//"), address
        if root_path:
            assert address.startswith(root_path + "/"), address


@pytest.mark.parametrize("root_path", ["", "/triggarr"])
@pytest.mark.parametrize("path", ["/reset/request", "/reset/confirm", "/login"])
async def test_signed_out_pages_use_same_origin_paths(path, root_path):
    app = build_production_app(_configured_auth())
    async with _client(app, root_path) as client:
        resp = await client.get(root_path + path)
    assert resp.status_code == 200, resp.text[:200]
    assert_same_origin(resp.text, root_path)


@pytest.mark.parametrize("root_path", ["", "/triggarr"])
async def test_setup_page_uses_same_origin_paths(root_path):
    app = build_production_app(AuthConfig())
    async with _client(app, root_path) as client:
        resp = await client.get(root_path + "/setup")
    assert resp.status_code == 200, resp.text[:200]
    assert_same_origin(resp.text, root_path)
