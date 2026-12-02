"""Origin/Referer versus Host comparison (rows R1, R7).

Header-less clients are allowed by design (R1). Legitimate proxied browsers that send a default
port or a differently cased host are currently rejected (R7). Look-alike hosts, userinfo and
`null` are rejected correctly.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_auth_middleware import (
    _API_KEY,
    _basic_auth_header,
    _configured_auth,
    _valid_session_cookie,
)
from triggarr.web.middleware import AuthMiddleware, OriginCheckMiddleware


def _origin_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware)

    @app.post("/test")
    async def post_endpoint():
        return {"status": "ok"}

    @app.put("/test")
    async def put_endpoint():
        return {"status": "ok"}

    @app.patch("/test")
    async def patch_endpoint():
        return {"status": "ok"}

    @app.delete("/test")
    async def delete_endpoint():
        return {"status": "ok"}

    @app.get("/test")
    async def get_endpoint():
        return {"status": "ok"}

    return app


_client = TestClient(_origin_app())


_ACCEPT = [
    ("origin", "https://example.com", "example.com:443", 200),
    ("origin", "https://example.com:443", "example.com", 200),
    ("origin", "http://example.com:80", "example.com", 200),
    ("origin", "http://Example.COM", "example.com", 200),
    ("origin", "http://example.com", "EXAMPLE.com", 200),
    ("referer", "https://example.com/settings?a=1", "example.com:443", 200),
    ("referer", "https://example.com:443/settings", "example.com", 200),
    ("referer", "http://example.com:80/settings", "example.com", 200),
    ("referer", "http://Example.COM/settings", "example.com", 200),
    ("referer", "http://example.com/settings", "EXAMPLE.com", 200),
    ("origin", "http://example.com:8484", "example.com:8484", 200),
    ("origin", "http://[::1]:8484", "[::1]:8484", 200),
    ("origin", "http://[::1]", "[::1]:80", 200),
    ("referer", "http://example.com:8484/settings", "example.com:8484", 200),
]

_REJECT = [
    ("origin", "null", "example.com", 403),
    ("origin", "https://user@example.com", "example.com", 403),
    ("origin", "http://example.com.evil.test", "example.com", 403),
    ("origin", "http://evilexample.com", "example.com", 403),
    ("origin", "http://example.com:9999", "example.com:8484", 403),
    ("referer", "http://evil.test/page", "example.com", 403),
    ("origin", "http://example.com:notaport", "example.com", 403),
    ("origin", "https://example.com:8443", "example.com", 403),
    ("origin", "http://example.com", "example.com:8080", 403),
    ("origin", "http://example.com", "", 403),
    ("origin", "http://example.com", "user@example.com", 403),
    ("origin", "http://example.com", "example.com/path", 403),
]


@pytest.mark.parametrize(("header", "value", "host", "expected"), _ACCEPT + _REJECT)
def test_origin_matrix_mutating_post(header, value, host, expected):
    response = _client.post("/test", headers={header: value, "Host": host})
    assert response.status_code == expected


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_no_origin_no_referer_is_allowed(method):
    """R1: header-less clients are allowed by design."""
    assert _client.request(method, "/test", headers={"Host": "example.com"}).status_code == 200


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_foreign_origin_rejected_on_every_mutating_method(method):
    response = _client.request(method, "/test", headers={"Origin": "http://evil.test", "Host": "example.com"})
    assert response.status_code == 403


def test_get_with_foreign_origin_passes():
    response = _client.get("/test", headers={"Origin": "http://evil.test", "Host": "example.com"})
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Client matrix behind the real AuthMiddleware (production order: Auth outermost)
# ---------------------------------------------------------------------------


def _auth_origin_app(method: str) -> FastAPI:
    from unittest.mock import MagicMock

    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    settings = MagicMock()
    settings.auth = _configured_auth(method=method)
    app.state.settings = settings

    @app.post("/settings")
    async def change():
        return {"ok": True}

    return app


def _credentials(kind: str) -> dict:
    if kind == "session":
        return {"cookies": {"triggarr_session": _valid_session_cookie()}}
    if kind == "api_key":
        return {"headers": {"X-Api-Key": _API_KEY}}
    return {"headers": {"Authorization": _basic_auth_header()}}


@pytest.mark.parametrize(
    ("kind", "auth_method"),
    [("session", "Forms"), ("api_key", "Forms"), ("basic", "Basic")],
)
@pytest.mark.parametrize(("origin", "expected"), [(None, 200), ("http://example.com", 200), ("http://evil.test", 403)])
def test_client_kinds_with_origin(kind, auth_method, origin, expected):
    client = TestClient(_auth_origin_app(auth_method))
    creds = _credentials(kind)
    headers = {"Host": "example.com", **creds.get("headers", {})}
    if origin:
        headers["Origin"] = origin
    response = client.post("/settings", headers=headers, cookies=creds.get("cookies"))
    assert response.status_code == expected


def test_http_origin_on_https_request_is_accepted_when_host_and_port_match():
    """OD-1 (94-OWNER-DECISIONS.md): the scheme is deliberately not compared, only host and port."""
    response = _client.post(
        "/test", headers={"Origin": "http://example.com:443", "Host": "example.com:443", "X-Forwarded-Proto": "https"}
    )
    assert response.status_code == 200


def test_https_origin_on_http_request_is_accepted_when_host_and_port_match():
    """OD-1 (94-OWNER-DECISIONS.md): the scheme is deliberately not compared, only host and port."""
    response = _client.post("/test", headers={"Origin": "https://example.com:80", "Host": "example.com:80"})
    assert response.status_code == 200
