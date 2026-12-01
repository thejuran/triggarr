"""Basic-auth characterization: failed-attempt limit (R8), non-ASCII username (R9), accepted paths."""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from tests.test_auth_middleware import _API_KEY, _PASSWORD, _basic_auth_header, _configured_auth, _make_auth_app

_CHALLENGE = 'Basic realm="Triggarr"'


def _client(**kwargs) -> TestClient:
    app = _make_auth_app(_configured_auth(method="Basic"))
    return TestClient(app, follow_redirects=False, **kwargs)


@pytest.mark.xfail(strict=True, reason="REPRODUCED R8: Basic auth has no failed-attempt limit")
def test_wrong_username_attempts_are_limited():
    """Ten wrong-username Basic requests get 401 with the challenge; the 11th gets 429 with Retry-After."""
    client = _client()
    header = {"Authorization": _basic_auth_header("nobody", "x")}
    for _ in range(10):
        response = client.get("/", headers=header)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == _CHALLENGE
    response = client.get("/", headers=header)
    assert response.status_code == 429
    assert "retry-after" in response.headers


@pytest.mark.xfail(strict=True, reason="REPRODUCED R9: non-ASCII username returns 500 on Basic auth")
def test_non_ascii_username_is_a_normal_rejection():
    client = _client(raise_server_exceptions=False)
    response = client.get("/", headers={"Authorization": _basic_auth_header("ädmin", "x")})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == _CHALLENGE


def test_no_authorization_header_gets_challenge():
    response = _client().get("/")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == _CHALLENGE


def test_malformed_base64_gets_challenge():
    response = _client().get("/", headers={"Authorization": "Basic !!!not-base64!!!"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == _CHALLENGE


def test_valid_credentials_pass_and_set_session_cookie():
    response = _client().get("/", headers={"Authorization": _basic_auth_header("admin", _PASSWORD)})
    assert response.status_code == 200
    assert "triggarr_session=" in response.headers["set-cookie"]


def test_valid_api_key_passes_without_authorization_header():
    response = _client().get("/", headers={"X-Api-Key": _API_KEY})
    assert response.status_code == 200
    assert "authorization" not in response.request.headers


def test_utf8_password_is_decoded_before_comparison():
    """Credentials are base64 of UTF-8 text; an ASCII username with a non-ASCII password is a plain 401."""
    token = base64.b64encode("admin:pässword".encode()).decode()
    response = _client().get("/", headers={"Authorization": f"Basic {token}"})
    assert response.status_code == 401
