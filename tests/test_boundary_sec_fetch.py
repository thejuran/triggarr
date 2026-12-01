"""Cross-site request with no Origin or Referer, in every auth mode (row R1b)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_auth_middleware import _basic_auth_header, _configured_auth, _valid_session_cookie
from triggarr.web.middleware import AuthMiddleware, OriginCheckMiddleware

_MODES = ["Forms", "Basic", "External", "Disabled"]


def _app_and_headers(mode: str) -> tuple[FastAPI, dict[str, str], dict[str, str]]:
    """Return an app with production-order middleware, plus request headers and cookies for the mode."""
    from unittest.mock import MagicMock

    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    settings = MagicMock()
    settings.auth = _configured_auth(method=mode)
    app.state.settings = settings

    @app.post("/act")
    async def act():
        return {"ok": True}

    @app.get("/act")
    async def act_get():
        return {"ok": True}

    headers: dict[str, str] = {}
    cookies: dict[str, str] = {}
    if mode == "Forms":
        cookies["triggarr_session"] = _valid_session_cookie()
    elif mode == "Basic":
        headers["Authorization"] = _basic_auth_header()
    return app, headers, cookies


def _client(mode: str) -> tuple[TestClient, dict[str, str]]:
    app, headers, cookies = _app_and_headers(mode)
    client = TestClient(app, follow_redirects=False)
    client.cookies.update(cookies)
    return client, headers


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.xfail(strict=True, reason="REPRODUCED R1b: cross-site request with no Origin or Referer is accepted")
def test_cross_site_post_without_origin_or_referer_is_rejected(mode):
    client, headers = _client(mode)
    response = client.post("/act", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


@pytest.mark.parametrize("mode", _MODES)
def test_post_without_fetch_metadata_or_origin_is_accepted(mode):
    client, headers = _client(mode)
    assert client.post("/act", headers=headers).status_code == 200


@pytest.mark.parametrize("mode", _MODES)
def test_same_origin_post_with_matching_origin_is_accepted(mode):
    client, headers = _client(mode)
    response = client.post(
        "/act", headers={**headers, "Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"}
    )
    assert response.status_code == 200


@pytest.mark.parametrize("mode", _MODES)
def test_cross_site_get_is_accepted(mode):
    client, headers = _client(mode)
    response = client.get("/act", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200
