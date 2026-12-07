"""Credentials replaced while a protected request waits for ``search_lock`` (Greptile 4764909822).

The auth middleware admits a request with the credentials that are current at that moment. A route that
issues or changes credentials then waits for ``search_lock``, which a password change, reset or settings
save holds while it replaces the credentials. Without a second check under the lock, a request admitted
with the old password (or old session cookie, or old API key) would go on to issue a new API key or switch
the sign-in method after the credentials it used were revoked: lasting access for a revoked credential.

Each test holds ``search_lock`` itself (standing in for the password change), sends one request that the
middleware admits, waits until that request is queued on the lock, replaces the credentials, then releases
the lock and checks that the request was refused and changed nothing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from tests.realserver import build_production_app
from tests.test_auth_hashing_async import _basic_header, _client, _session_header
from tests.test_auth_routes import _TEST_API_KEY, _TEST_PASSWORD_HASH, _configured_auth
from triggarr.auth import generate_session_secret, hash_password
from triggarr.models.config import InstanceConfig
from triggarr.web import routes

_ROTATED_HASH = hash_password("rotated-pass-1")


def _app(tmp_path: Path, method: str) -> FastAPI:
    app = build_production_app(_configured_auth(method=method))
    app.state.config_path = tmp_path / "triggarr.toml"
    return app


def _credentials(kind: str) -> dict[str, str]:
    if kind == "basic":
        return _basic_header()
    if kind == "session":
        return _session_header()
    return {"x-api-key": _TEST_API_KEY}


def _rotate(app: FastAPI, kind: str) -> None:
    """Replace exactly the credential the request used, the way the credential routes do."""
    auth = app.state.settings.auth
    if kind == "basic":
        update = {"password_hash": SecretStr(_ROTATED_HASH)}
    elif kind == "session":
        update = {"session_secret": SecretStr(generate_session_secret())}
    else:
        update = {"api_key": SecretStr("b" * 32)}
    new_auth = auth.model_copy(update=update)
    app.state.settings = app.state.settings.model_copy(update={"auth": new_auth})


async def _queued_on_lock(lock: asyncio.Lock) -> None:
    async def waiting() -> None:
        while not getattr(lock, "_waiters", None):
            await asyncio.sleep(0.01)

    await asyncio.wait_for(waiting(), timeout=15)


async def _send_while_locked(
    app: FastAPI, kind: str, method: str, path: str, data: dict[str, str] | None, rotate: bool
) -> httpx.Response:
    lock: asyncio.Lock = app.state.search_lock
    await lock.acquire()
    async with _client(app) as client:
        task = asyncio.create_task(client.post(path, headers=_credentials(kind), data=data))
        try:
            await _queued_on_lock(lock)
            if rotate:
                _rotate(app, kind)
        finally:
            lock.release()
        return await asyncio.wait_for(task, timeout=15)


_CASES = [("basic", "Basic"), ("session", "Forms"), ("api_key", "Forms")]


@pytest.mark.parametrize(("kind", "auth_method"), _CASES)
async def test_api_key_regenerate_refused_when_its_credential_was_replaced_while_queued(tmp_path, kind, auth_method):
    app = _app(tmp_path, auth_method)
    resp = await _send_while_locked(app, kind, auth_method, "/settings/api-key/regenerate", None, rotate=True)
    current_key = app.state.settings.auth.api_key.get_secret_value()

    assert resp.status_code == 401
    assert "triggarr_session" not in resp.headers.get("set-cookie", "")
    assert not (tmp_path / "triggarr.toml").exists(), "settings were written for a revoked credential"
    if kind != "api_key":
        assert current_key == _TEST_API_KEY, "a new API key was issued to a revoked credential"
    assert current_key not in resp.text
    if kind == "basic":
        assert resp.headers.get("www-authenticate") == 'Basic realm="Triggarr"'


@pytest.mark.parametrize(("kind", "auth_method"), _CASES)
async def test_auth_method_change_refused_when_its_credential_was_replaced_while_queued(tmp_path, kind, auth_method):
    app = _app(tmp_path, auth_method)
    resp = await _send_while_locked(
        app, kind, auth_method, "/settings/security", {"auth_method": "External"}, rotate=True
    )

    assert resp.status_code == 401
    assert app.state.settings.auth.method == auth_method, "a revoked credential changed the sign-in method"
    assert not (tmp_path / "triggarr.toml").exists()


@pytest.mark.parametrize(("kind", "auth_method"), _CASES)
async def test_api_key_regenerate_still_works_when_nothing_changed_while_queued(tmp_path, kind, auth_method):
    app = _app(tmp_path, auth_method)
    resp = await _send_while_locked(app, kind, auth_method, "/settings/api-key/regenerate", None, rotate=False)

    assert resp.status_code == 200
    new_key = app.state.settings.auth.api_key.get_secret_value()
    assert new_key != _TEST_API_KEY
    assert new_key in resp.text


async def test_unrelated_credential_change_does_not_refuse_a_basic_request(tmp_path):
    """A Basic request is refused only when its own username/password changed, not when the API key did."""
    app = _app(tmp_path, "Basic")
    lock: asyncio.Lock = app.state.search_lock
    await lock.acquire()
    async with _client(app) as client:
        task = asyncio.create_task(client.post("/settings/api-key/regenerate", headers=_basic_header()))
        try:
            await _queued_on_lock(lock)
            _rotate(app, "api_key")
        finally:
            lock.release()
        resp = await asyncio.wait_for(task, timeout=15)
    assert resp.status_code == 200
    assert app.state.settings.auth.password_hash.get_secret_value() == _TEST_PASSWORD_HASH


@pytest.mark.parametrize(("kind", "auth_method"), _CASES)
async def test_settings_save_refused_when_its_credential_was_replaced_while_queued(tmp_path, kind, auth_method):
    """94 FIX5 WR-01: a revoked credential must not repoint an instance and keep its saved API key."""
    app = _app(tmp_path, auth_method)
    app.state.state_path = tmp_path / "state.json"
    app.state.scheduler = None
    saved = InstanceConfig(url="http://radarr:7878", api_key="k" * 32, enabled=False, id="a" * 32)
    app.state.settings = app.state.settings.model_copy(update={"radarr": {"main": saved}})
    # The state save_settings reads after its write, so a regression fails on an assertion, not a crash.
    app.state.triggarr_state = {"radarr": {}, "sonarr": {}, "lidarr": {}, "search_log": []}
    app.state.radarr_clients, app.state.sonarr_clients, app.state.lidarr_clients = {}, {}, {}
    app.state.tag_cache = {}
    form = {
        routes.INSTANCE_LIST_FIELD: routes._instance_list_token(app.state.settings),
        "radarr__main__url": "http://attacker.example:7878",
        "radarr__main__api_key": "",
    }
    resp = await _send_while_locked(app, kind, auth_method, "/settings", form, rotate=True)

    assert resp.status_code == 401
    assert app.state.settings.radarr["main"].url == "http://radarr:7878", "a revoked credential repointed an instance"
    assert not (tmp_path / "triggarr.toml").exists(), "settings were written for a revoked credential"
