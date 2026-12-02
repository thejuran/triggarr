"""Basic-auth failed-attempt limit (RLIM-02, RLIM-03), disconnect rule, body safety, lockout warning.

Every request test drives the real middleware and routes on the test's own event loop (httpx over
ASGITransport or a raw ASGI call). A wrong username is used wherever only a count
is needed, so no password check runs.

Cookie rule: a response to a correct Basic credential sets ``triggarr_session``, and a request that
carries that cookie is admitted by the cookie check before the Basic handler runs, so it is neither a
Basic attempt nor counted. Tests that send another Basic attempt after a successful one clear the jar.

The limiter names are imported inside each test (helpers below) so a missing name fails only that test.
"""

from __future__ import annotations

import asyncio
import hashlib

import httpx
import pytest
from fastapi import FastAPI, Request
from loguru import logger
from pydantic import SecretStr

import triggarr.auth as auth_mod
import triggarr.web.middleware as middleware_mod
from tests.realserver import RealServer, build_production_app
from tests.test_auth_hashing_async import (  # noqa: F401  (fixture re-used so the hash limiter is pinned)
    _ADDR,
    _assert_loop_free,
    _basic_app,
    _basic_header,
    _change_form,
    _client,
    _config_file,
    _gate_checkpw,
    _reset_request_path_state,
    _scenario,
    _session_header,
    _spawn,
    _wait_gate,
    _wait_until,
)
from tests.test_auth_routes import _TEST_PASSWORD, _TEST_PASSWORD_HASH, _configured_auth, _make_route_app
from triggarr.auth import generate_session_secret, hash_password
from triggarr.web import routes
from triggarr.web.disconnect import watch_client_disconnect as _real_watch

_CHALLENGE = 'Basic realm="Triggarr"'
_OTHER_ADDR = "8.8.8.8"


def _lim():
    from triggarr.web.rate_limit import basic_auth_limiter

    return basic_auth_limiter


def _entries(addr: str = _ADDR) -> int:
    return len(_lim().failures.get(addr, []))


def _wrong_user() -> dict[str, str]:
    return _basic_header(username="nobody")


def _open_gate(monkeypatch):
    """A bcrypt gate that never holds a check; it only counts them."""
    gate = _gate_checkpw(monkeypatch)
    gate.release()
    return gate


class _Calls:
    def __init__(self) -> None:
        self.counted = 0
        self.echo: list[tuple[int, str]] = []


def _app() -> tuple[FastAPI, _Calls]:
    """Basic-mode app with a counted GET route and a POST route that reports the body it received."""
    app = _basic_app()
    calls = _Calls()
    _add_routes(app, calls)
    return app, calls


def _add_routes(app: FastAPI, calls: _Calls) -> None:
    @app.get("/counted")
    async def counted() -> dict[str, bool]:
        calls.counted += 1
        return {"ok": True}

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, object]:
        body = await request.body()
        digest = hashlib.sha256(body).hexdigest()
        calls.echo.append((len(body), digest))
        return {"len": len(body), "sha": digest}

    @app.post("/echo-form")
    async def echo_form(request: Request) -> dict[str, object]:
        form = await request.form()
        return {"field": form.get("field")}


def _spy_watch(monkeypatch) -> list[int]:
    """Count calls to the middleware's disconnect watch (raising=False so this runs before the name exists)."""
    seen: list[int] = []

    def spy(receive):
        seen.append(1)
        return _real_watch(receive)

    monkeypatch.setattr(middleware_mod, "watch_client_disconnect", spy, raising=False)
    return seen


class _RawRequest:
    """Drive one request straight through the ASGI interface with a controllable ``receive``.

    Delivers the given body messages in order, then blocks until ``deliver_disconnect()`` and from then
    on returns ``http.disconnect``. It never cancels the app task.
    """

    def __init__(
        self,
        app: FastAPI,
        *,
        method: str = "GET",
        path: str = "/counted",
        host: str = _ADDR,
        headers: dict[str, str] | None = None,
        chunks: list[tuple[bytes, bool]] | None = None,
        content_length: int | None = None,
        hold_body: asyncio.Event | None = None,
    ) -> None:
        self._chunks = list(chunks) if chunks is not None else [(b"", False)]
        self._disconnect = asyncio.Event()
        self._hold_body = hold_body
        self.body_requested = asyncio.Event()
        self.delivered = 0
        self.messages: list[dict] = []
        raw_headers = [(b"host", b"test")]
        for name, value in (headers or {}).items():
            raw_headers.append((name.lower().encode(), value.encode()))
        if content_length is not None:
            raw_headers.append((b"content-length", str(content_length).encode()))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": raw_headers,
            "client": (host, 123),
            "server": ("test", 80),
        }
        self.task = asyncio.create_task(app(scope, self._receive, self._send))

    async def _receive(self) -> dict:
        if self._chunks:
            self.body_requested.set()
            if self._hold_body is not None:
                await self._hold_body.wait()
            body, more = self._chunks.pop(0)
            return {"type": "http.request", "body": body, "more_body": more}
        await self._disconnect.wait()
        self.delivered += 1
        return {"type": "http.disconnect"}

    async def _send(self, message: dict) -> None:
        self.messages.append(message)

    def deliver_disconnect(self) -> None:
        self._disconnect.set()

    @property
    def status(self) -> int | None:
        for message in self.messages:
            if message["type"] == "http.response.start":
                return message["status"]
        return None

    @property
    def challenge(self) -> str | None:
        for message in self.messages:
            if message["type"] == "http.response.start":
                for name, value in message.get("headers", []):
                    if name.lower() == b"www-authenticate":
                        return value.decode()
        return None

    @property
    def has_session_cookie(self) -> bool:
        for message in self.messages:
            if message["type"] == "http.response.start":
                for name, value in message.get("headers", []):
                    if name.lower() == b"set-cookie" and value.startswith(b"triggarr_session="):
                        return True
        return False

    async def finish(self) -> None:
        await asyncio.wait_for(asyncio.gather(self.task, return_exceptions=True), timeout=15)


def _split(body: bytes, size: int) -> list[bytes]:
    return [body[i : i + size] for i in range(0, len(body), size)] or [b""]


# ---------------------------------------------------------------------------
# Limit and counting
# ---------------------------------------------------------------------------


async def test_limit_eleventh_wrong_username_is_429(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            resp = await client.get("/counted", headers=_wrong_user())
            assert resp.status_code == 401
            assert resp.headers["www-authenticate"] == _CHALLENGE
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 429
        assert 1 <= int(resp.headers["retry-after"]) <= 300
        assert "www-authenticate" not in resp.headers
        assert gate.started == 0


async def test_wrong_password_is_counted_like_a_wrong_username(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(2):
            assert (await client.get("/counted", headers=_basic_header("wrong"))).status_code == 401
        for _ in range(8):
            assert (await client.get("/counted", headers=_wrong_user())).status_code == 401
        assert (await client.get("/counted", headers=_wrong_user())).status_code == 429
        assert gate.started == 2


async def test_refused_attempts_add_nothing_to_the_window(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        for _ in range(5):
            assert (await client.get("/counted", headers=_wrong_user())).status_code == 429
        assert _entries() == 10


async def test_unlocked_after_the_window_even_while_retrying(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        for _ in range(3):
            assert (await client.get("/counted", headers=_wrong_user())).status_code == 429
        stored = _lim().failures[_ADDR]
        stored[:] = [t - 400 for t in stored]
        resp = await client.get("/counted", headers=_basic_header())
        assert resp.status_code == 200


async def test_success_gives_back_only_its_own_unit(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(9):
            assert (await client.get("/counted", headers=_wrong_user())).status_code == 401
        resp = await client.get("/counted", headers=_basic_header())
        assert resp.status_code == 200
        assert "triggarr_session=" in resp.headers["set-cookie"]
        assert _entries() == 9
        client.cookies.clear()
        assert len(client.cookies) == 0
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 401
        assert resp.headers["www-authenticate"] == _CHALLENGE
        assert "cookie" not in resp.request.headers
        assert _entries() == 10
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 429
        assert "cookie" not in resp.request.headers


async def test_session_cookie_bypasses_the_basic_counter(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        resp = await client.get("/counted", headers=_basic_header())
        assert resp.status_code == 200
        assert len(client.cookies) == 1
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 200
        assert _entries() == 0
        client.cookies.clear()
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        assert _entries() == 10
        resp = await client.get("/counted", headers={**_wrong_user(), **_session_header()})
        assert resp.status_code == 200
        assert _entries() == 10
        assert gate.started == 1  # only the first, cookie-less sign-in ran a password check


async def test_correct_credential_while_limited_is_429_without_a_check(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        resp = await client.get("/counted", headers=_basic_header())
        assert resp.status_code == 429
        assert gate.started == 0


async def test_basic_and_login_form_counters_are_separate(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            assert (await client.get("/counted", headers=_wrong_user())).status_code == 401
        assert _ADDR not in routes._login_failures
        resp = await client.post("/login", data={"username": "nobody", "password": "x"})
        assert resp.status_code == 200
        assert len(routes._login_failures[_ADDR]) == 1
    routes._reset_rate_limiter()
    _lim().reset()
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            await client.post("/login", data={"username": "nobody", "password": "x"})
        assert len(routes._login_failures[_ADDR]) == 10
        assert (await client.post("/login", data={"username": "nobody", "password": "x"})).status_code == 429
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 401
        assert _entries() == 1


async def test_challenge_without_credentials_is_never_counted(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(20):
            resp = await client.get("/counted")
            assert resp.status_code == 401
            assert resp.headers["www-authenticate"] == _CHALLENGE
        assert _lim().failures == {}
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        resp = await client.get("/counted")
        assert resp.status_code == 401
        assert resp.headers["www-authenticate"] == _CHALLENGE
        resp = await client.get("/counted", headers={"Authorization": "Bearer abc"})
        assert resp.status_code == 401
        assert _entries() == 10
    _lim().reset()
    async with _scenario(app, gate) as (client, _tasks):
        resp = await client.get("/counted", headers={"Authorization": "Bearer abc"})
        assert resp.status_code == 401
        assert _lim().failures == {}


async def test_malformed_attempts_are_counted(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        resp = await client.get("/counted", headers={"Authorization": "Basic !!!not-base64!!!"})
        assert resp.status_code == 401
        assert _entries() == 1
        resp = await client.get("/counted", headers=_basic_header(password="a\x01b"))
        assert resp.status_code == 401
        assert _entries() == 2


async def test_non_ascii_username_is_a_counted_401_not_500(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        resp = await client.get("/counted", headers=_basic_header(username="ädmin"))
        assert resp.status_code == 401
        assert resp.headers["www-authenticate"] == _CHALLENGE
        assert _entries() == 1
        assert gate.started == 0


async def test_burst_of_30_wrong_passwords_runs_at_most_10_checks(monkeypatch):
    app, _ = _app()
    gate = _gate_checkpw(monkeypatch)
    async with _scenario(app, gate) as (client, tasks):
        reqs = [_spawn(tasks, client.get("/counted", headers=_basic_header("wrong"))) for _ in range(30)]
        await _wait_gate(lambda: sum(t.done() for t in reqs) >= 20, gate)
        refused = [t for t in reqs if t.done()]
        assert len(refused) == 20
        assert all(t.result().status_code == 429 for t in refused)
        gate.release()
        results = await asyncio.gather(*reqs)
        assert sorted(r.status_code for r in results) == [401] * 10 + [429] * 20
        assert gate.started <= 10
        assert _entries() == 10
        _assert_loop_free(gate)


async def test_task_cancellation_keeps_the_unit(monkeypatch):
    app, _ = _app()
    gate = _gate_checkpw(monkeypatch)
    async with _scenario(app, gate) as (client, tasks):
        req = _spawn(tasks, client.get("/counted", headers=_basic_header("wrong")))
        await _wait_gate(lambda: gate.started == 1, gate)
        req.cancel()
        await asyncio.gather(req, return_exceptions=True)
        assert _entries() == 1


async def test_api_key_still_works_from_a_limited_address(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    api_key = app.state.settings.auth.api_key.get_secret_value()
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(10):
            await client.get("/counted", headers=_wrong_user())
        assert (await client.get("/counted", headers=_wrong_user())).status_code == 429
        assert (await client.get("/counted", headers={"X-Api-Key": api_key})).status_code == 200


async def test_limit_is_per_address(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    async with _scenario(app, gate) as (client, _tasks):
        for _ in range(11):
            await client.get("/counted", headers=_wrong_user())
    async with _scenario(app, gate, host=_OTHER_ADDR) as (client, _tasks):
        resp = await client.get("/counted", headers=_wrong_user())
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Disconnect before the result
# ---------------------------------------------------------------------------


async def test_correct_password_disconnect_in_flight_keeps_the_unit(monkeypatch):
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    raw: _RawRequest | None = None
    try:
        raw = _RawRequest(app, headers=_basic_header())
        await _wait_gate(lambda: gate.started == 1, gate)
        raw.deliver_disconnect()
        await _wait_gate(lambda: raw.delivered >= 1, gate)
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
        assert raw.status == 400
        assert raw.has_session_cookie is False
        assert calls.counted == 0
        assert _entries() == 1
        assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)
    finally:
        gate.release()
        if raw is not None:
            await raw.finish()


async def test_correct_password_without_disconnect_is_delivered_and_given_back(monkeypatch):
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    raw = _RawRequest(app, headers=_basic_header())
    try:
        await asyncio.wait_for(raw.task, timeout=15)
        assert raw.status == 200
        assert raw.has_session_cookie is True
        assert calls.counted == 1
        assert _entries() == 0
    finally:
        raw.deliver_disconnect()
        await raw.finish()
    _assert_loop_free(gate)


async def test_wrong_password_disconnect_in_flight_keeps_the_unit(monkeypatch):
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    errors: list[str] = []
    sink = logger.add(lambda m: errors.append(m), level="ERROR")
    raw: _RawRequest | None = None
    try:
        raw = _RawRequest(app, headers=_basic_header("wrong"))
        await _wait_gate(lambda: gate.started == 1, gate)
        raw.deliver_disconnect()
        await _wait_gate(lambda: raw.delivered >= 1, gate)
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
        assert raw.status == 401
        assert calls.counted == 0
        assert _entries() == 1
        assert errors == []
    finally:
        logger.remove(sink)
        gate.release()
        if raw is not None:
            await raw.finish()


async def test_disconnect_before_the_body_is_complete_keeps_the_unit(monkeypatch):
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    errors: list[str] = []
    sink = logger.add(lambda m: errors.append(m), level="ERROR")
    raw: _RawRequest | None = None
    try:
        raw = _RawRequest(
            app,
            method="POST",
            path="/echo",
            headers=_basic_header(),
            chunks=[(b"abcd", True)],
            content_length=10,
        )
        await asyncio.sleep(0.05)
        raw.deliver_disconnect()
        await asyncio.wait_for(raw.task, timeout=15)
        assert gate.started == 0
        assert _entries() == 1
        assert calls.echo == []
        assert errors == []
    finally:
        logger.remove(sink)
        gate.release()
        if raw is not None:
            await raw.finish()


# ---------------------------------------------------------------------------
# Credentials replaced while a Basic request waits (F001)
# ---------------------------------------------------------------------------

_ROTATED_HASH = hash_password("rotated-pass-1")


def _rotate_credentials(app: FastAPI, kind: str) -> None:
    """Replace the settings object the way the password, reset and settings routes do."""
    secret = generate_session_secret()
    if kind == "password":
        new_auth = _configured_auth(method="Basic", password_hash=_ROTATED_HASH, session_secret=secret)
    elif kind == "username":
        new_auth = _configured_auth(method="Basic", username="someone-else", session_secret=secret)
    else:
        new_auth = _configured_auth(method="Forms", password_hash=_TEST_PASSWORD_HASH, session_secret=secret)
    app.state.settings = app.state.settings.model_copy(update={"auth": new_auth})


def _assert_refused_without_refund(raw: _RawRequest, calls: _Calls) -> None:
    assert calls.counted == 0, "protected handler ran after the credentials were replaced"
    assert calls.echo == [], "protected handler ran after the credentials were replaced"
    assert raw.status == 401
    assert raw.challenge == _CHALLENGE
    assert raw.has_session_cookie is False
    assert _entries() == 1


async def test_credentials_replaced_during_body_read_refuse_the_old_password():
    """F001: real bcrypt; the one-byte body is held while the owner replaces the password."""
    app, calls = _app()
    hold = asyncio.Event()
    raw = _RawRequest(
        app,
        method="POST",
        path="/echo",
        headers=_basic_header(),
        chunks=[(b"x", False)],
        content_length=1,
        hold_body=hold,
    )
    try:
        await asyncio.wait_for(raw.body_requested.wait(), timeout=15)
        _rotate_credentials(app, "password")
        hold.set()
        await asyncio.wait_for(raw.task, timeout=15)
        _assert_refused_without_refund(raw, calls)
    finally:
        hold.set()
        raw.deliver_disconnect()
        await raw.finish()


@pytest.mark.parametrize("kind", ["password", "username", "method"])
@pytest.mark.parametrize("body", ["none", "bounded"])
async def test_credentials_replaced_during_password_check_refuse_the_old_password(monkeypatch, kind, body):
    """F001: the credentials change while the request holds (or waits for) a password-check slot.

    The body case used to be chunked; since CR-01 a chunked Basic body is refused with 413 before the
    password check, so the body case here is a bounded body sent in two messages.
    """
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    raw: _RawRequest | None = None
    try:
        if body == "none":
            raw = _RawRequest(app, headers=_basic_header())
        else:
            raw = _RawRequest(
                app,
                method="POST",
                path="/echo",
                headers=_basic_header(),
                chunks=[(b"abc", True), (b"def", False)],
                content_length=6,
            )
        await _wait_gate(lambda: gate.started == 1, gate)
        _rotate_credentials(app, kind)
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
        _assert_refused_without_refund(raw, calls)
    finally:
        gate.release()
        if raw is not None:
            raw.deliver_disconnect()
            await raw.finish()
    _assert_loop_free(gate)


async def _refused_after_rotation(app: FastAPI, monkeypatch, *, host: str = _ADDR) -> _RawRequest:
    """One correct-password Basic GET whose credentials are replaced while it holds the password check."""
    gate = _gate_checkpw(monkeypatch)
    raw = _RawRequest(app, headers=_basic_header(), host=host)
    try:
        await _wait_gate(lambda: gate.started == 1, gate)
        _rotate_credentials(app, "password")
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
    finally:
        gate.release()
        raw.deliver_disconnect()
        await raw.finish()
    return raw


async def test_refusal_after_credentials_changed_logs_one_throttled_warning(monkeypatch):
    """IN-02: the F001 refusal logs fixed text and the peer address, at most once per address per interval."""
    records: list[str] = []
    sink = logger.add(lambda m: records.append(str(m)), level="WARNING")
    try:
        for host in (_ADDR, _ADDR, _OTHER_ADDR):
            app, calls = _app()
            raw = await _refused_after_rotation(app, monkeypatch, host=host)
            assert raw.status == 401
            assert calls.counted == 0
    finally:
        logger.remove(sink)
    changed = [r for r in records if "credentials_changed" in r]
    assert len(changed) == 2, "expected one warning per address (the throttle drops the repeat)"
    assert "basic_auth_rejected reason=credentials_changed client_ip=9.9.9.9" in changed[0]
    assert "basic_auth_rejected reason=credentials_changed client_ip=8.8.8.8" in changed[1]
    joined = "\n".join(records)
    encoded = _basic_header()["Authorization"].split(" ", 1)[1]
    for sensitive in (_TEST_PASSWORD, encoded, _TEST_PASSWORD_HASH, _ROTATED_HASH, "admin", "Authorization"):
        assert sensitive not in joined


async def test_unrelated_settings_save_during_the_wait_still_admits(monkeypatch):
    """A settings save that keeps the same credentials must not refuse a correct password."""
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    raw = _RawRequest(app, headers=_basic_header())
    try:
        await _wait_gate(lambda: gate.started == 1, gate)
        app.state.settings = app.state.settings.model_copy()
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
        assert raw.status == 200
        assert raw.has_session_cookie is True
        assert calls.counted == 1
        assert _entries() == 0
    finally:
        gate.release()
        raw.deliver_disconnect()
        await raw.finish()


# ---------------------------------------------------------------------------
# Session cookie after a handler that changes the credentials (IN-01)
# ---------------------------------------------------------------------------


def _session_cookies(resp: httpx.Response) -> list[str]:
    values = []
    for header in resp.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        if name.strip() == "triggarr_session":
            values.append(rest.split(";", 1)[0])
    return values


async def test_basic_password_change_keeps_the_handlers_fresh_cookie(tmp_path):
    """IN-01: a Basic client that changes its own password must get a cookie signed with the new secret."""
    app = _make_route_app(_configured_auth(method="Basic"), _config_file(tmp_path))
    old_secret = app.state.settings.auth.session_secret.get_secret_value()
    async with _client(app) as client:
        resp = await client.post(
            "/settings/password", data=_change_form(_TEST_PASSWORD, "newpass456"), headers=_basic_header()
        )
    assert resp.status_code == 200
    assert "Password updated" in resp.text
    new_secret = app.state.settings.auth.session_secret.get_secret_value()
    assert new_secret != old_secret
    cookies = _session_cookies(resp)
    assert len(cookies) == 1, "the middleware added a second session cookie on top of the handler's"
    assert auth_mod.validate_session(cookies[0], new_secret) == "admin"
    assert auth_mod.validate_session(cookies[0], old_secret) is None
    assert _entries() == 0


async def test_basic_cookie_is_not_signed_with_a_secret_rotated_by_the_handler():
    """IN-01: a handler that rotates only the session secret (and sets no cookie) gets no stale cookie."""
    app, _calls = _app()

    @app.get("/rotate-secret")
    async def rotate_secret() -> dict[str, bool]:
        current = app.state.settings.auth
        rotated = current.model_copy(update={"session_secret": SecretStr(generate_session_secret())})
        app.state.settings = app.state.settings.model_copy(update={"auth": rotated})
        return {"ok": True}

    async with _client(app) as client:
        resp = await client.get("/rotate-secret", headers=_basic_header())
    assert resp.status_code == 200
    latest = app.state.settings.auth.session_secret.get_secret_value()
    for value in _session_cookies(resp):
        assert auth_mod.validate_session(value, latest) == "admin", "cookie signed with a stale session secret"


# ---------------------------------------------------------------------------
# Body safety: the disconnect mechanism must never take a body away from the handler
# ---------------------------------------------------------------------------


def _body(size: int) -> bytes:
    return (b"0123456789abcdef" * (size // 16 + 1))[:size]


async def _post_raw(app, body: bytes, *, messages: int = 1, **kwargs) -> _RawRequest:
    size = max(1, -(-len(body) // messages))
    pieces = _split(body, size)
    chunks = [(piece, i < len(pieces) - 1) for i, piece in enumerate(pieces)]
    headers = {**_basic_header(), **kwargs.pop("headers", {})}
    raw = _RawRequest(app, method="POST", path="/echo", headers=headers, chunks=chunks, **kwargs)
    try:
        await asyncio.wait_for(raw.task, timeout=15)
    finally:
        raw.deliver_disconnect()
        await raw.finish()
    return raw


async def test_body_single_message_reaches_the_handler(monkeypatch):
    app, calls = _app()
    _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    body = _body(2048)
    raw = await _post_raw(app, body, content_length=len(body))
    assert raw.status == 200
    assert calls.echo == [(2048, hashlib.sha256(body).hexdigest())]
    assert spy == [1]


async def test_body_in_three_messages_reaches_the_handler(monkeypatch):
    app, calls = _app()
    _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    body = _body(2048)
    raw = await _post_raw(app, body, messages=3, content_length=len(body))
    assert raw.status == 200
    assert calls.echo == [(2048, hashlib.sha256(body).hexdigest())]
    assert spy == [1]


def _assert_refused_413(raw: _RawRequest, calls: _Calls, gate, spy: list[int]) -> None:
    """CR-01: refused before the attempt limiter, the password check and the handler."""
    assert raw.status == 413
    assert calls.echo == [], "the handler ran for a Basic request with an unbounded body"
    assert raw.has_session_cookie is False
    assert gate.started == 0, "a password check ran for a request that is refused anyway"
    assert spy == []
    assert _entries() == 0, "a refused unbounded body must neither take nor refund an attempt unit"


async def test_body_over_the_cap_is_refused_with_413_without_the_handler(monkeypatch):
    """CR-01 (owner decision 2026-12-01): a Basic body over 64 KiB never reaches the handler."""
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    body = _body(70_000)
    raw = await _post_raw(app, body, messages=4, content_length=len(body))
    _assert_refused_413(raw, calls, gate, spy)


async def test_chunked_body_is_refused_with_413_without_the_handler(monkeypatch):
    """CR-01 (owner decision 2026-12-01): a chunked Basic body never reaches the handler."""
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    body = _body(3000)
    raw = await _post_raw(app, body, messages=3, headers={"transfer-encoding": "chunked"})
    _assert_refused_413(raw, calls, gate, spy)


@pytest.mark.parametrize("kind", ["chunked", "over-cap"])
async def test_unbounded_body_with_a_wrong_password_is_the_same_413(monkeypatch, kind):
    """The 413 does not depend on the credentials, so it reveals nothing about a guessed password."""
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    body = _body(70_000)
    headers = {"transfer-encoding": "chunked"} if kind == "chunked" else {}
    for header in (_basic_header("wrong-password"), _wrong_user(), _basic_header()):
        raw = await _post_raw(
            app,
            body,
            messages=2,
            headers={**header, **headers},
            content_length=None if kind == "chunked" else len(body),
        )
        _assert_refused_413(raw, calls, gate, spy)
        assert raw.challenge is None


async def test_unbounded_body_held_open_across_a_password_change_never_runs_the_handler(monkeypatch):
    """CR-01 regression: a chunked body trickled past a password change must not run the handler."""
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    hold = asyncio.Event()
    raw = _RawRequest(
        app,
        method="POST",
        path="/echo",
        headers={**_basic_header(), "transfer-encoding": "chunked"},
        chunks=[(b"abc", True), (b"def", False)],
        hold_body=hold,
    )
    requested = asyncio.ensure_future(raw.body_requested.wait())
    try:
        # Before the fix the handler asks for the body; with it the request ends without reading any.
        done, _pending = await asyncio.wait([raw.task, requested], timeout=15, return_when=asyncio.FIRST_COMPLETED)
        assert done
        _rotate_credentials(app, "password")
        hold.set()
        await asyncio.wait_for(raw.task, timeout=15)
        _assert_refused_413(raw, calls, gate, spy)
    finally:
        requested.cancel()
        hold.set()
        raw.deliver_disconnect()
        await raw.finish()


@pytest.mark.parametrize("credential", ["cookie", "api-key"])
@pytest.mark.parametrize("kind", ["chunked", "over-cap"])
async def test_unbounded_body_rule_is_basic_only(monkeypatch, credential, kind):
    """A session-cookie or API-key request with a large or chunked body still reaches the handler."""
    app, calls = _app()
    gate = _open_gate(monkeypatch)
    body = _body(70_000)
    auth = _session_header() if credential == "cookie" else {"x-api-key": "a" * 32}
    headers = {**auth, "transfer-encoding": "chunked"} if kind == "chunked" else auth
    pieces = _split(body, 20_000)
    raw = _RawRequest(
        app,
        method="POST",
        path="/echo",
        headers=headers,
        chunks=[(piece, i < len(pieces) - 1) for i, piece in enumerate(pieces)],
        content_length=None if kind == "chunked" else len(body),
    )
    try:
        await asyncio.wait_for(raw.task, timeout=15)
    finally:
        raw.deliver_disconnect()
        await raw.finish()
    assert raw.status == 200
    assert calls.echo == [(70_000, hashlib.sha256(body).hexdigest())]
    assert gate.started == 0
    assert _entries() == 0


async def test_bodyless_get_starts_the_watch_once(monkeypatch):
    app, calls = _app()
    _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    raw = _RawRequest(app, headers=_basic_header())
    try:
        await asyncio.wait_for(raw.task, timeout=15)
    finally:
        raw.deliver_disconnect()
        await raw.finish()
    assert raw.status == 200
    assert calls.counted == 1
    assert spy == [1]


async def test_body_cap_boundary(monkeypatch):
    app, calls = _app()
    _open_gate(monkeypatch)
    spy = _spy_watch(monkeypatch)
    at_cap = _body(65_536)
    raw = await _post_raw(app, at_cap, content_length=len(at_cap))
    assert raw.status == 200
    assert calls.echo[-1] == (65_536, hashlib.sha256(at_cap).hexdigest())
    assert spy == [1]
    over_cap = _body(65_537)
    raw = await _post_raw(app, over_cap, content_length=len(over_cap))
    assert raw.status == 413
    assert len(calls.echo) == 1
    assert spy == [1]
    small = _body(10)
    raw = await _post_raw(app, small, content_length=len(small))
    assert raw.status == 200
    assert calls.echo[-1] == (10, hashlib.sha256(small).hexdigest())
    empty = await _post_raw(app, b"", content_length=0)
    assert empty.status == 200
    assert calls.echo[-1] == (0, hashlib.sha256(b"").hexdigest())


async def _od4_run(monkeypatch, body: bytes, extra_headers: dict[str, str], content_length: int | None) -> tuple:
    app, calls = _app()
    gate = _gate_checkpw(monkeypatch)
    spy = _spy_watch(monkeypatch)
    pieces = _split(body, 8192)
    chunks = [(piece, i < len(pieces) - 1) for i, piece in enumerate(pieces)]
    raw: _RawRequest | None = None
    try:
        raw = _RawRequest(
            app,
            method="POST",
            path="/echo",
            headers={**_basic_header(), **extra_headers},
            chunks=chunks,
            content_length=content_length,
        )
        # A request refused before the password check finishes without ever reaching the gate.
        await _wait_gate(lambda: gate.started == 1 or raw.task.done(), gate)
        raw.deliver_disconnect()
        await asyncio.sleep(0.05)
        gate.release()
        await asyncio.wait_for(raw.task, timeout=15)
    finally:
        gate.release()
        if raw is not None:
            await raw.finish()
    return spy, calls, raw


async def test_od4_large_body_is_refused_so_no_disconnect_exception_remains(monkeypatch):
    """CR-01 supersedes the OD-4 pass-through for Basic: a body over 64 KiB is refused with 413.

    With the disconnect delivered, nothing is watched (the request never reaches the password check),
    the handler never runs, and no attempt unit is taken or given back.
    """
    body = _body(70_000)
    spy, calls, raw = await _od4_run(monkeypatch, body, {}, len(body))
    assert raw is not None and raw.status == 413
    assert spy == []
    assert calls.echo == []
    assert _entries() == 0


async def test_od4_chunked_body_is_refused_so_no_disconnect_exception_remains(monkeypatch):
    """CR-01 supersedes the OD-4 pass-through for Basic: a chunked body is refused with 413."""
    body = _body(20_000)
    spy, calls, raw = await _od4_run(monkeypatch, body, {"transfer-encoding": "chunked"}, None)
    assert raw is not None and raw.status == 413
    assert spy == []
    assert calls.echo == []
    assert _entries() == 0


@pytest.mark.parametrize("http", ["h11", "httptools"])
def test_real_server_bodies_reach_the_handler(http):
    app = build_production_app(_configured_auth(method="Basic"))
    _add_routes(app, _Calls())
    auth = _basic_header()
    sizes = (2048, 65_536)

    def generated(data: bytes):
        yield data[:1000]
        yield data[1000:]

    with RealServer(app, http=http) as srv, httpx.Client(base_url=srv.base_url, headers=auth) as client:
        for size in sizes:
            data = _body(size)
            resp = client.post("/echo", content=data)
            client.cookies.clear()
            assert resp.status_code == 200
            assert resp.json() == {"len": size, "sha": hashlib.sha256(data).hexdigest()}
        # CR-01: a Basic body over 64 KiB, or a chunked one, is refused with 413 through the full stack.
        for content in (_body(70_000), generated(_body(5000))):
            resp = client.post("/echo", content=content)
            assert resp.status_code == 413
            assert resp.headers["x-frame-options"] == "DENY"
            assert "content-security-policy" in resp.headers
            assert "triggarr_session" not in resp.headers.get("set-cookie", "")
            assert "triggarr_session" not in client.cookies
        resp = client.post("/echo-form", data={"field": "value"})
        client.cookies.clear()
        assert resp.status_code == 200
        assert resp.json() == {"field": "value"}


@pytest.mark.parametrize("http", ["h11", "httptools"])
def test_real_server_wrong_password_with_body_keeps_connection_usable(http):
    app = build_production_app(_configured_auth(method="Basic"))
    _add_routes(app, _Calls())
    with RealServer(app, http=http) as srv, httpx.Client(base_url=srv.base_url) as client:
        resp = client.post("/echo", content=_body(2048), headers=_basic_header("wrong"))
        assert resp.status_code == 401
        resp = client.get("/health")
        assert resp.status_code == 200
        resp = client.post("/echo", content=_body(10), headers=_basic_header())
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Lockout warning (D-07) and warning throttle
# ---------------------------------------------------------------------------


async def test_lockout_logs_one_warning_per_address(monkeypatch):
    app, _ = _app()
    gate = _open_gate(monkeypatch)
    records: list[str] = []
    sink = logger.add(lambda m: records.append(str(m)), level="WARNING")
    secret = _TEST_PASSWORD
    try:
        async with _scenario(app, gate) as (client, _tasks):
            for _ in range(10):
                await client.get("/counted", headers=_basic_header(secret, username="nobody"))
            for _ in range(5):
                resp = await client.get("/counted", headers=_basic_header(secret, username="nobody"))
                assert resp.status_code == 429
        async with _scenario(app, gate, host=_OTHER_ADDR) as (client, _tasks):
            for _ in range(10):
                await client.get("/counted", headers=_wrong_user())
            for _ in range(3):
                await client.get("/counted", headers=_wrong_user())
    finally:
        logger.remove(sink)
    locked = [r for r in records if "basic_auth_locked_out" in r]
    assert len(locked) == 2
    assert "basic_auth_locked_out client_ip=9.9.9.9" in locked[0]
    assert "basic_auth_locked_out client_ip=8.8.8.8" in locked[1]
    joined = "\n".join(records)
    encoded = _basic_header(secret, username="nobody")["Authorization"].split(" ", 1)[1]
    assert secret not in joined
    assert encoded not in joined
    assert "Authorization" not in joined


def test_warning_throttle_once_per_key_per_interval(monkeypatch):
    from triggarr.web import rate_limit

    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    throttle = rate_limit.WarningThrottle(interval_seconds=300.0)
    assert throttle.should_log("a") is True
    assert throttle.should_log("a") is False
    now[0] += 299
    assert throttle.should_log("a") is False
    now[0] += 2
    assert throttle.should_log("a") is True


def test_warning_throttle_caps_total_per_interval(monkeypatch):
    from triggarr.web import rate_limit

    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    throttle = rate_limit.WarningThrottle(interval_seconds=300.0, max_per_interval=3)
    assert [throttle.should_log(k) for k in ("a", "b", "c", "d")] == [True, True, True, False]
    now[0] += 301
    assert throttle.should_log("d") is True


def test_warning_throttle_bounds_its_key_table(monkeypatch):
    from triggarr.web import rate_limit

    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    throttle = rate_limit.WarningThrottle(interval_seconds=300.0, max_keys=2, max_per_interval=100)
    for i in range(10):
        throttle.should_log(f"k{i}")
        now[0] += 1
        assert len(throttle._last) <= 2


def test_warning_throttle_reset_clears_state(monkeypatch):
    from triggarr.web import rate_limit

    throttle = rate_limit.WarningThrottle()
    assert throttle.should_log("a") is True
    throttle.reset()
    assert throttle.should_log("a") is True


def test_reset_boundary_state_clears_the_limiter_and_throttles():
    from triggarr.web import rate_limit

    throttles = (
        rate_limit.basic_lockout_warnings,
        rate_limit.cross_site_warnings,
        rate_limit.untrusted_proxy_warnings,
        rate_limit.credentials_changed_warnings,
    )
    rate_limit.basic_auth_limiter.reserve("1.1.1.1")
    for throttle in throttles:
        assert throttle.should_log("k") is True
    rate_limit.reset_boundary_state()
    assert rate_limit.basic_auth_limiter.failures == {}
    for throttle in throttles:
        assert throttle.should_log("k") is True


# ---------------------------------------------------------------------------
# Least-loaded eviction (R4c) and capacity pressure (OD-5)
# ---------------------------------------------------------------------------


def _small(max_ips: int = 3):
    from triggarr.web.rate_limit import AttemptLimiter

    return AttemptLimiter(max_attempts=10, window_seconds=300, max_tracked_ips=max_ips)


def _use_up(limiter, ip: str) -> None:
    for _ in range(10):
        assert limiter.reserve(ip)[0] is not None
    assert limiter.reserve(ip)[0] is None


def test_evict_exhausted_address_survives_other_addresses_filling_the_table():
    limiter = _small()
    _use_up(limiter, "v")
    for ip in ("a", "b", "c"):
        assert limiter.reserve(ip)[0] is not None
    assert limiter.reserve("v")[0] is None
    assert len(limiter.failures["v"]) == 10


def test_evict_equal_load_drops_the_oldest_first_attempt():
    limiter = _small()
    for ip in ("a", "b", "c"):
        assert limiter.reserve(ip)[0] is not None
    assert limiter.reserve("d")[0] is not None
    assert set(limiter.failures) == {"b", "c", "d"}


def test_evict_expired_record_goes_before_any_live_record():
    limiter = _small()
    _use_up(limiter, "v")
    for ip in ("a", "b"):
        limiter.reserve(ip)
    stored = limiter.failures["v"]
    stored[:] = [t - 400 for t in stored]
    assert limiter.reserve("new")[0] is not None
    assert "v" not in limiter.failures
    assert {"a", "b", "new"} == set(limiter.failures)


def test_evict_table_never_exceeds_its_size():
    limiter = _small()
    for i in range(50):
        limiter.reserve(f"ip{i}")
        assert len(limiter.failures) <= 3


def test_evict_release_still_removes_exactly_its_own_entry():
    limiter = _small()
    first, _ = limiter.reserve("a")
    second, _ = limiter.reserve("a")
    assert first is not None and second is not None
    limiter.release(first)
    assert limiter.failures["a"] == [second.timestamp]


def test_evict_rule_is_shared_by_the_basic_and_login_limiters():
    from triggarr.web.rate_limit import AttemptLimiter, basic_auth_limiter

    assert type(basic_auth_limiter) is AttemptLimiter
    assert type(routes._login_limiter) is AttemptLimiter


def test_capacity_pressure_partly_used_record_outlasts_lighter_records():
    """OD-5: a partly used victim record is kept over lighter records; its count is never reset."""
    limiter = _small()
    for _ in range(6):
        assert limiter.reserve("v")[0] is not None
    for ip in ("a", "b"):
        assert limiter.reserve(ip)[0] is not None
    for ip in ("n1", "n2", "n3", "n4"):
        assert limiter.reserve(ip)[0] is not None
        assert len(limiter.failures["v"]) == 6
        assert len(limiter.failures) == 3
    for _ in range(4):
        assert limiter.reserve("v")[0] is not None
    assert limiter.reserve("v")[0] is None


def test_capacity_pressure_ranks_records_by_live_attempts_not_expired_ones(monkeypatch):
    """Records mixing expired and live attempts are ranked by their live attempts only.

    "a" and "b" each hold ten attempts but only one is still inside the window; "v" holds six live
    attempts. A new address must push out a one-live-attempt record, and "v" keeps its six live
    attempts, so it cannot get a fresh allowance.
    """
    from triggarr.web import rate_limit

    now = [100.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    limiter = _small()
    for ip in ("a", "b"):
        for _ in range(9):
            assert limiter.reserve(ip)[0] is not None
    now[0] = 300.0
    for ip in ("a", "b"):
        assert limiter.reserve(ip)[0] is not None
    now[0] = 450.0
    for _ in range(6):
        assert limiter.reserve("v")[0] is not None

    assert limiter.reserve("new")[0] is not None
    assert "v" in limiter.failures
    assert limiter.failures["v"] == [450.0] * 6
    assert len(limiter.failures) == 3
    assert "a" not in limiter.failures
    for _ in range(4):
        assert limiter.reserve("v")[0] is not None
    assert limiter.reserve("v")[0] is None


def test_capacity_pressure_residual_equally_exhausted_table_still_drops_one():
    """OD-5 residual: when every tracked record is equally exhausted one still gets dropped.

    Owner-accepted and documented; pinned so it cannot change silently. At production size it takes
    10,000 addresses each making 10 failed attempts inside 5 minutes.
    """
    limiter = _small()
    for ip in ("v", "a", "b"):
        _use_up(limiter, ip)
    assert limiter.reserve("new")[0] is not None
    assert "v" not in limiter.failures
    assert len(limiter.failures) == 3
    assert limiter.reserve("a")[0] is None
    assert limiter.reserve("b")[0] is None
    assert limiter.reserve("v")[0] is not None

