"""Security headers on normal, middleware-generated and 500 responses (rows R6a, R6b, R6c)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_auth_hashing_async import _production_stack_app
from tests.test_auth_routes import _TEST_API_KEY, _configured_auth


def assert_security_headers(response) -> None:
    headers = response.headers
    assert headers.get("x-frame-options") == "DENY"
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("referrer-policy") == "same-origin"
    csp = headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def _app():
    app = _production_stack_app()

    @app.get("/boom")
    async def boom():
        raise RuntimeError("boundary-test")

    return app


def _client(app=None) -> TestClient:
    return TestClient(app or _app(), raise_server_exceptions=False, follow_redirects=False)


_KEY = {"X-Api-Key": _TEST_API_KEY}


@pytest.mark.parametrize(
    ("path", "headers", "status"),
    [
        ("/login", {}, 200),
        ("/health", {}, 200),
        ("/static/css/output.css", {}, 200),
        ("/no-such-page", _KEY, 404),
    ],
)
def test_headers_on_normal_responses(path, headers, status):
    """R6a: responses produced inside the headers layer carry the headers."""
    response = _client().get(path, headers=headers)
    assert response.status_code == status
    assert_security_headers(response)


def test_headers_on_login_redirect():
    response = _client().get("/settings", headers={"Accept": "text/html"})
    assert response.status_code == 302
    assert_security_headers(response)


def test_headers_on_401_json():
    response = _client().get("/settings")
    assert response.status_code == 401
    assert_security_headers(response)


def test_headers_on_origin_403():
    response = _client().post("/login", headers={"Origin": "http://evil.test"})
    assert response.status_code == 403
    assert_security_headers(response)


def test_headers_on_basic_challenge_401():
    app = _app()
    app.state.settings.auth = _configured_auth(method="Basic")
    response = _client(app).get("/settings")
    assert response.status_code == 401
    assert "www-authenticate" in response.headers
    assert_security_headers(response)


def test_headers_on_500():
    response = _client().get("/boom", headers=_KEY)
    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["content-type"].startswith("text/plain")
    assert_security_headers(response)


def test_500_body_does_not_expose_error_details():
    response = _client().get("/boom", headers=_KEY)
    assert response.status_code == 500
    assert "boundary-test" not in response.text
    assert "Traceback" not in response.text


def test_headers_on_basic_429():
    """The Basic lockout response carries the headers too."""
    app = _app()
    app.state.settings.auth = _configured_auth(method="Basic")
    client = _client(app)
    import base64

    token = base64.b64encode(b"nobody:x").decode()
    last = None
    for _ in range(11):
        last = client.get("/settings", headers={"Authorization": f"Basic {token}"})
    assert last is not None
    assert last.status_code == 429
    assert_security_headers(last)


def test_install_security_middleware_order():
    """One installer defines the order: headers outermost, then auth, then the cross-site check."""
    from fastapi import FastAPI

    from triggarr.web.middleware import (
        AuthMiddleware,
        OriginCheckMiddleware,
        SecurityHeadersMiddleware,
        install_security_middleware,
    )

    app = FastAPI()
    install_security_middleware(app)
    assert [m.cls for m in app.user_middleware] == [SecurityHeadersMiddleware, AuthMiddleware, OriginCheckMiddleware]


def test_main_uses_the_installer_only():
    # __main__ builds the app with triggarr.web.app.build_app (tests/test_app_assembly.py), which is
    # where the middleware is installed; neither file adds middleware by hand.
    root = Path(__file__).resolve().parent.parent / "triggarr"
    main_lines = [ln for ln in (root / "__main__.py").read_text().splitlines() if not ln.strip().startswith("#")]
    app_lines = [ln for ln in (root / "web" / "app.py").read_text().splitlines() if not ln.strip().startswith("#")]
    assert sum("install_security_middleware(app)" in line for line in app_lines) == 1
    assert not any("add_middleware(" in line for line in main_lines + app_lines)
    assert any("build_app(" in line for line in main_lines)


def test_csp_nonce_matches_rendered_script_tag():
    response = _client().get("/settings", headers=_KEY)
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    match = re.search(r"'nonce-([^']+)'", csp)
    assert match, csp
    assert f'nonce="{match.group(1)}"' in response.text
