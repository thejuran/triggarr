"""Session cookie flags at every place the cookie is set or cleared (row R5).

Sites: setup, login, password change, password reset, Basic sign-in, logout.
"""

from __future__ import annotations

import base64
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_auth_middleware import _configured_auth as _basic_configured_auth
from tests.test_auth_middleware import _make_auth_app
from tests.test_auth_routes import (
    _TEST_PASSWORD,
    _TEST_SESSION_SECRET,
    _configured_auth,
    _make_route_app,
)
from tests.test_reset import _configured_reset_auth, _init_toml, _make_reset_app
from triggarr.auth import COOKIE_MAX_AGE, sign_session

_COOKIE = "triggarr_session"
_HTTPS = "https://testserver"
_HTTP = "http://testserver"


def _cookie_attrs(response) -> dict[str, str]:
    """Return the attributes of the session Set-Cookie header, lower-cased.

    The cookie value is stored under "value"; flag-only attributes map to "".
    """
    headers = [h for h in response.headers.get_list("set-cookie") if h.startswith(f"{_COOKIE}=")]
    assert len(headers) == 1, f"expected exactly one {_COOKIE} Set-Cookie, got {headers}"
    parts = [p.strip() for p in headers[0].split(";")]
    attrs: dict[str, str] = {"value": parts[0].split("=", 1)[1]}
    for part in parts[1:]:
        key, _, val = part.partition("=")
        attrs[key.lower()] = val
    return attrs


def _assert_session_flags(response, *, https: bool) -> None:
    attrs = _cookie_attrs(response)
    assert attrs["value"] != ""
    assert "httponly" in attrs
    assert attrs["samesite"].lower() == "lax"
    assert attrs["path"] == "/"
    assert attrs["max-age"] == str(COOKIE_MAX_AGE)
    assert ("secure" in attrs) is https


def _setup(tmp_path: Path, base_url: str):
    config_file = tmp_path / "triggarr.toml"
    config_file.write_text('[general]\nlog_level = "info"\n')
    app = _make_route_app(config_path=config_file)
    client = TestClient(app, base_url=base_url, follow_redirects=False)
    return client.post(
        "/setup",
        data={"username": "admin", "password": "test123", "confirm_password": "test123"},
    )


def _login(base_url: str, **client_kwargs):
    app = _make_route_app(auth_config=_configured_auth())
    client = TestClient(app, base_url=base_url, follow_redirects=False, **client_kwargs)
    return client, client.post("/login", data={"username": "admin", "password": _TEST_PASSWORD})


def _change_password(tmp_path: Path, base_url: str):
    config_file = tmp_path / "triggarr.toml"
    config_file.write_text('[general]\nlog_level = "info"\n')
    app = _make_route_app(auth_config=_configured_auth(), config_path=config_file)
    client = TestClient(app, base_url=base_url, follow_redirects=False)
    return client.post(
        "/settings/password",
        data={
            "current_password": _TEST_PASSWORD,
            "new_password": "newpass456",
            "confirm_password": "newpass456",
        },
        cookies={_COOKIE: sign_session("admin", _TEST_SESSION_SECRET)},
    )


def _reset_confirm(tmp_path: Path, base_url: str):
    config_path = tmp_path / "triggarr.toml"
    _init_toml(config_path)
    app = _make_reset_app(auth_config=_configured_reset_auth(), config_path=config_path)
    token = "boundarytoken_abc"
    app.state.reset_token = (token, time.monotonic() + 900)
    client = TestClient(app, base_url=base_url, follow_redirects=False)
    return client.post(
        "/reset/confirm",
        data={"token": token, "new_password": "newpass789!", "confirm_password": "newpass789!"},
    )


def _basic_signin(base_url: str, **client_kwargs):
    app = _make_auth_app(_basic_configured_auth(method="Basic"))
    client = TestClient(app, base_url=base_url, follow_redirects=False, **client_kwargs)
    token = base64.b64encode(b"admin:test-password-123").decode()
    return client.get("/", headers={"Authorization": f"Basic {token}"})


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_setup_cookie_flags(tmp_path, base_url, https):
    response = _setup(tmp_path, base_url)
    assert response.status_code == 200
    _assert_session_flags(response, https=https)


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_login_cookie_flags(base_url, https):
    _, response = _login(base_url)
    assert response.status_code == 303
    _assert_session_flags(response, https=https)


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_password_change_cookie_flags(tmp_path, base_url, https):
    response = _change_password(tmp_path, base_url)
    assert response.status_code == 200
    _assert_session_flags(response, https=https)


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_reset_confirm_cookie_flags(tmp_path, base_url, https):
    response = _reset_confirm(tmp_path, base_url)
    assert response.status_code == 303
    _assert_session_flags(response, https=https)


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_basic_signin_cookie_flags(base_url, https):
    response = _basic_signin(base_url)
    assert response.status_code == 200
    _assert_session_flags(response, https=https)


def test_basic_signin_ignores_spoofed_forwarded_proto():
    """A client-supplied X-Forwarded-Proto does not add Secure over plain HTTP (no trusted proxy)."""
    app = _make_auth_app(_basic_configured_auth(method="Basic"))
    client = TestClient(app, base_url=_HTTP, follow_redirects=False)
    token = base64.b64encode(b"admin:test-password-123").decode()
    response = client.get("/", headers={"Authorization": f"Basic {token}", "X-Forwarded-Proto": "https"})
    assert response.status_code == 200
    _assert_session_flags(response, https=False)


@pytest.mark.parametrize(("base_url", "https"), [(_HTTP, False), (_HTTPS, True)])
def test_logout_clears_cookie(base_url, https):
    client, login = _login(base_url)
    assert client.cookies.get(_COOKIE)
    response = client.post("/logout")
    assert response.status_code == 303
    attrs = _cookie_attrs(response)
    assert attrs["value"] in ("", '""')
    assert attrs["max-age"] == "0" or "expires" in attrs
    assert attrs["path"] == "/"
    assert "httponly" in attrs
    assert attrs["samesite"].lower() == "lax"
    assert ("secure" in attrs) is https
    assert client.cookies.get(_COOKIE) is None


def test_sub_path_logout_clears_cookie_set_at_root():
    """Behind a sub-path proxy the cookie is set and cleared with the same path=/."""
    client, login = _login(_HTTP, root_path="/triggarr")
    assert _cookie_attrs(login)["path"] == "/"
    assert client.cookies.get(_COOKIE)
    response = client.post("/logout")
    assert response.status_code == 303
    assert _cookie_attrs(response)["path"] == "/"
    assert client.cookies.get(_COOKIE) is None


def test_sub_path_basic_signin_cookie_path_is_root():
    response = _basic_signin(_HTTP, root_path="/triggarr")
    assert response.status_code == 200
    assert _cookie_attrs(response)["path"] == "/"
