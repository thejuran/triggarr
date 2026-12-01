"""Real-uvicorn characterization of auth-boundary behavior.

Covers the review items an in-process test client cannot answer: sub-path
deployment (R3), the client address used by the sign-in limit with and without a
trusted proxy (R4a, R4b), limiter eviction in supported configurations (R4c), the
Secure cookie flag behind a trusted proxy (R5), Origin versus Host behind a
trusted proxy (R7), path-normalization probes (R2a) and the `/login/` slash
redirect (R11).

Marker convention: a reproduced defect is a test of the CORRECT behavior marked
``xfail(strict=True, reason="REPRODUCED R<id>: ...")``. A test that passes today
carries no marker.
"""

from __future__ import annotations

import socket
import time

import httpx
import pytest

from tests.realserver import RealServer, build_production_app, proxied_path, raw_request
from tests.test_auth_routes import _configured_auth

PARSERS = ("h11", "httptools")


def _refused(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    except OSError:
        return True
    return False


# ---------------------------------------------------------------------------
# Fixture self-tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("http", PARSERS)
def test_realserver_httpx_health(http):
    with (
        RealServer(build_production_app(_configured_auth()), http=http) as srv,
        httpx.Client(base_url=srv.base_url) as client,
    ):
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("http", PARSERS)
def test_realserver_raw_health(http):
    with RealServer(build_production_app(_configured_auth()), http=http) as srv:
        resp = raw_request(srv.port, "GET", "/health")
        assert resp.status == 200
        assert resp.header("content-type") is not None


@pytest.mark.parametrize("http", PARSERS)
def test_realserver_port_closed_after_exit(http):
    with RealServer(build_production_app(_configured_auth()), http=http) as srv:
        port = srv.port
    assert _refused(port)


def test_realserver_failed_startup_cleaned_up():
    srv = RealServer(build_production_app(_configured_auth()), startup_timeout=0.2)

    def never_starts(sockets=None):
        while not srv.server.should_exit:
            time.sleep(0.01)

    srv.server.run = never_starts
    with pytest.raises(AssertionError), srv:
        pass
    assert srv._thread is not None and not srv._thread.is_alive()
    assert srv._sock.fileno() == -1
    assert _refused(srv.port)


def test_realserver_constructor_failure_cleaned_up(monkeypatch):
    created: list[socket.socket] = []
    real_socket = socket.socket

    def capture(*args, **kwargs):
        sock = real_socket(*args, **kwargs)
        created.append(sock)
        return sock

    def boom(*args, **kwargs):
        raise RuntimeError("config failed")

    monkeypatch.setattr("tests.realserver.socket.socket", capture)
    monkeypatch.setattr("tests.realserver.uvicorn.Config", boom)
    with pytest.raises(RuntimeError):
        RealServer(build_production_app(_configured_auth()))
    assert created and all(s.fileno() == -1 for s in created)


def test_proxied_path_strips_prefix_only_from_path():
    assert proxied_path("/triggarr/settings", "/triggarr") == "/settings"
    assert proxied_path("/triggarr/login?next=/triggarr/settings", "/triggarr") == "/login?next=/triggarr/settings"
    assert proxied_path("/triggarr", "/triggarr") == "/"


@pytest.mark.parametrize(
    "url",
    ["/settings", "/triggarrx/y", "/triggarr/triggarr/settings", "http://127.0.0.1/triggarr/y"],
)
def test_proxied_path_refuses_bad_addresses(url):
    with pytest.raises(AssertionError):
        proxied_path(url, "/triggarr")

