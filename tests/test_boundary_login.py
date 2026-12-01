"""Login-form characterization: failed-attempt counting, non-ASCII username (R9), reset-confirm limiter (R10)."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from tests.test_auth_routes import _TEST_PASSWORD, _configured_auth, _make_route_app
from tests.test_reset import _configured_reset_auth, _make_reset_app
from triggarr.web import routes
from triggarr.web.routes import RESET_CONFIRM_RATE_LIMIT_SECONDS


def _client(**kwargs) -> TestClient:
    app = _make_route_app(auth_config=_configured_auth())
    return TestClient(app, follow_redirects=False, **kwargs)


def _count_checkpw(monkeypatch) -> list[int]:
    calls: list[int] = []
    real = routes.verify_password_async

    async def counting(password, hashed):
        calls.append(1)
        return await real(password, hashed)

    monkeypatch.setattr(routes, "verify_password_async", counting)
    return calls


def test_wrong_username_uses_up_allowance_like_wrong_password(monkeypatch):
    """Ten wrong-username attempts each add one entry; the 11th is refused with Retry-After."""
    calls = _count_checkpw(monkeypatch)
    client = _client()
    for i in range(10):
        response = client.post("/login", data={"username": "nobody", "password": "x"})
        assert response.status_code == 200
        assert "Invalid username or password" in response.text
        assert len(routes._login_failures["testclient"]) == i + 1
    response = client.post("/login", data={"username": "nobody", "password": "x"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
    assert calls == [], "a wrong username must not reach the password check"


def test_mixed_wrong_usernames_and_passwords_share_one_allowance():
    client = _client()
    for _ in range(5):
        assert client.post("/login", data={"username": "nobody", "password": "x"}).status_code == 200
    for _ in range(5):
        assert client.post("/login", data={"username": "admin", "password": "wrong"}).status_code == 200
    response = client.post("/login", data={"username": "admin", "password": _TEST_PASSWORD})
    assert response.status_code == 429
    assert "retry-after" in response.headers


def test_non_ascii_username_is_a_normal_failure():
    client = _client(raise_server_exceptions=False)
    response = client.post("/login", data={"username": "ädmin", "password": "x"})
    assert response.status_code == 200
    assert "Invalid username or password" in response.text
    assert len(routes._login_failures["testclient"]) == 1


def test_non_ascii_username_never_reaches_the_password_check(monkeypatch):
    calls = _count_checkpw(monkeypatch)
    client = _client(raise_server_exceptions=False)
    response = client.post("/login", data={"username": "ädmin", "password": "x"})
    assert response.status_code == 200
    assert calls == []
    assert len(routes._login_failures["testclient"]) == 1


def test_reset_confirm_limiter_is_one_per_interval_per_address(tmp_path):
    """Reset-confirm allows one request per RESET_CONFIRM_RATE_LIMIT_SECONDS per address.

    It is keyed by address and timed by a single last-request stamp (no 10-per-5-minutes
    window like the login form). The difference is documented, not aligned: the reset
    token is 43 random characters, so guessing it is infeasible, and a lockout would
    block the recovery flow.
    """
    config_path = tmp_path / "triggarr.toml"
    app = _make_reset_app(auth_config=_configured_reset_auth(), config_path=config_path)
    app.state.reset_token = ("tok", time.monotonic() + 900)
    client = TestClient(app, follow_redirects=False)
    data = {"token": "wrong", "new_password": "a", "confirm_password": "a"}

    first = client.post("/reset/confirm", data=data)
    assert first.status_code == 200
    assert "Invalid or expired reset token" in first.text
    second = client.post("/reset/confirm", data=data)
    assert second.status_code == 429
    assert set(app.state.last_reset_time) == {"confirm_testclient"}
    assert RESET_CONFIRM_RATE_LIMIT_SECONDS == 5

    # Once the interval has passed the address may try again: there is no longer window.
    app.state.last_reset_time["confirm_testclient"] -= RESET_CONFIRM_RATE_LIMIT_SECONDS + 1
    assert client.post("/reset/confirm", data=data).status_code == 200
