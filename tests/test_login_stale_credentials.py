"""A form sign-in whose credentials are replaced while its password check runs (Phase 95 Codex F001).

``login_post`` checks the password against the credentials that are current when the request arrives.
A password change or reset can replace the credentials and the session secret while that check waits
for a hashing slot or runs in a worker. Without a second look at the live settings the sign-in would
report success, give back the attempt and set a cookie signed with the old secret: a cookie that is
already invalid, and that can overwrite a fresh one set in the same browser.

Each test replaces the check with one that rotates the credentials before it answers, so the race is
deterministic.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.test_auth_routes import _TEST_PASSWORD, _configured_auth, _make_route_app
from triggarr.auth import generate_session_secret, hash_password
from triggarr.web import routes


def _rotate(app, field: str) -> None:
    auth = app.state.settings.auth
    update = {
        "password_hash": {"password_hash": SecretStr(hash_password("rotated-pass-1"))},
        "session_secret": {"session_secret": SecretStr(generate_session_secret())},
        "username": {"username": "someone-else"},
    }[field]
    app.state.settings = app.state.settings.model_copy(update={"auth": auth.model_copy(update=update)})


def _client_with_rotating_check(monkeypatch, field: str | None):
    app = _make_route_app(auth_config=_configured_auth())
    released: list[object] = []
    real_release = routes._release_attempt

    async def check_then_rotate(password, password_hash, **kwargs):
        if field is not None:
            _rotate(app, field)
        return True

    def record_release(reservation):
        released.append(reservation)
        real_release(reservation)

    monkeypatch.setattr(routes, "verify_password_async", check_then_rotate)
    monkeypatch.setattr(routes, "_release_attempt", record_release)
    return TestClient(app, follow_redirects=False), released


@pytest.mark.parametrize("field", ["password_hash", "session_secret", "username"])
def test_login_refused_when_credentials_change_during_the_check(monkeypatch, field):
    client, released = _client_with_rotating_check(monkeypatch, field)
    response = client.post("/login", data={"username": "admin", "password": _TEST_PASSWORD})

    assert response.status_code == 409
    assert "triggarr_session" not in response.headers.get("set-cookie", "")
    assert "sign-in details changed" in response.text
    assert released == [], "a stale sign-in gave back its attempt"


def test_login_still_succeeds_when_nothing_changed(monkeypatch):
    client, released = _client_with_rotating_check(monkeypatch, None)
    response = client.post("/login", data={"username": "admin", "password": _TEST_PASSWORD})

    assert response.status_code == 303
    assert "triggarr_session" in response.headers.get("set-cookie", "")
    assert len(released) == 1
