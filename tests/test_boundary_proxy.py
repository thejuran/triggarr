"""Untrusted-proxy warning (BNDRY-05, row R4a, owner decision OD-2: detection only).

Row R4a reproduced: behind a proxy that is not in the trusted list, uvicorn ignores the forwarded
headers and every user is counted under the proxy's address. The application reads
``X-Forwarded-For`` in exactly one place, to decide whether to log one throttled warning that names
the peer. These tests pin that the warning appears for an untrusted peer, not for a trusted one, and
that the read changes nothing else.

Blind spot, documented on purpose: a proxy that lists its own address in the header
(``X-Forwarded-For: 203.0.113.77, 127.0.0.1`` from an untrusted peer) looks trusted to this check,
because the peer address is one of the header's entries. No warning is logged for it.
"""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest
from loguru import logger
from starlette.requests import Request

from tests.realserver import RealServer, build_production_app
from tests.test_auth_routes import _configured_auth
from triggarr.web import routes

PARSERS = ("h11", "httptools")
_TRUSTED = "127.0.0.1"
_UNTRUSTED = "10.255.255.1"
_FORGED = "203.0.113.77"
_ROOT = Path(__file__).resolve().parent.parent / "triggarr"


def _server(http, forwarded_allow_ips):
    return RealServer(build_production_app(_configured_auth()), http=http, forwarded_allow_ips=forwarded_allow_ips)


class _Captured:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self._id: int | None = None

    def __enter__(self) -> _Captured:
        self._id = logger.add(lambda m: self.messages.append(m.record["message"]), level="WARNING", format="{message}")
        return self

    def __exit__(self, *exc: object) -> None:
        assert self._id is not None
        logger.remove(self._id)

    def warnings(self) -> list[str]:
        return [m for m in self.messages if m.startswith("untrusted_proxy_forwarded_headers")]


@pytest.mark.parametrize("http", PARSERS)
def test_untrusted_peer_gets_one_warning(http):
    with _Captured() as cap, _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        for _ in range(10):
            client.get("/health", headers={"X-Forwarded-For": _FORGED})
            client.get("/login", headers={"X-Forwarded-For": _FORGED})
        records = cap.warnings()
        assert len(records) == 1, cap.messages
        assert records[0].startswith("untrusted_proxy_forwarded_headers peer=127.0.0.1")
        # WR-02: any direct client can trigger this, so it must not invite trusting the address unconditionally.
        assert "only if it is your own reverse proxy" in records[0]
        assert "a client is sending forwarded headers directly and nothing should change" in records[0]
        assert not any(_FORGED in m for m in cap.messages)


@pytest.mark.parametrize("http", PARSERS)
def test_trusted_peer_gets_no_warning(http):
    with _Captured() as cap, _server(http, _TRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        for _ in range(5):
            client.get("/health", headers={"X-Forwarded-For": _FORGED})
        assert cap.warnings() == []


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize(
    "forwarded", ["[2001:db8::1]", "[2001:db8::1]:443", "203.0.113.7:54321", "198.51.100.9, 203.0.113.7:54321"]
)
def test_trusted_peer_with_port_or_bracketed_ipv6_gets_no_warning(http, forwarded):
    """Codex 59d777e4 F001 / Greptile 4819469670: uvicorn accepts these forms from a trusted proxy.

    It strips the brackets and the port before it sets the client address, so the check must compare
    the same normalized host, or a correctly configured proxy is reported as untrusted.
    """
    with _Captured() as cap, _server(http, _TRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.get("/health", headers={"X-Forwarded-For": forwarded})
        assert cap.warnings() == []


@pytest.mark.parametrize("http", PARSERS)
def test_trusted_peer_sending_two_header_lines_gets_no_warning(http):
    """94 FIX8 WR-01: uvicorn joins every X-Forwarded-For line, so the check must read them all."""
    headers = [("X-Forwarded-For", "198.51.100.9"), ("X-Forwarded-For", "203.0.113.7:54321")]
    with _Captured() as cap, _server(http, _TRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.get("/health", headers=headers)
        assert cap.warnings() == []


@pytest.mark.parametrize("http", PARSERS)
def test_untrusted_peer_sending_two_header_lines_still_gets_a_warning(http):
    headers = [("X-Forwarded-For", "198.51.100.9"), ("X-Forwarded-For", "203.0.113.7")]
    with _Captured() as cap, _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.get("/health", headers=headers)
        assert len(cap.warnings()) == 1, cap.messages


@pytest.mark.parametrize("http", PARSERS)
def test_untrusted_peer_with_port_form_still_gets_a_warning(http):
    with _Captured() as cap, _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.get("/health", headers={"X-Forwarded-For": "203.0.113.7:54321"})
        assert len(cap.warnings()) == 1, cap.messages


@pytest.mark.parametrize("http", PARSERS)
def test_no_forwarded_header_gets_no_warning(http):
    with _Captured() as cap, _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        for _ in range(5):
            client.get("/health")
        assert cap.warnings() == []


@pytest.mark.parametrize("http", PARSERS)
def test_blind_spot_proxy_listing_its_own_address_gets_no_warning(http):
    with _Captured() as cap, _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.get("/health", headers={"X-Forwarded-For": f"{_FORGED}, 127.0.0.1"})
        assert cap.warnings() == []


def _normalize_nonce(response: httpx.Response) -> tuple[int, str, list[tuple[str, str]], str]:
    """Status, body and headers with this response's own CSP nonce replaced by a fixed token."""
    csp = response.headers.get("content-security-policy", "")
    match = re.search(r"'nonce-([^']+)'", csp)
    assert match and match.group(1), f"no CSP nonce in {csp!r}"
    nonce = match.group(1)
    headers = sorted(
        (name.lower(), value.replace(nonce, "NONCE"))
        for name, value in response.headers.multi_items()
        if name.lower() != "date"
    )
    return response.status_code, response.text.replace(nonce, "NONCE"), headers, nonce


def _cookie_flags(response: httpx.Response) -> list[tuple[bool, bool, str, str]]:
    flags = []
    for raw in response.headers.get_list("set-cookie"):
        lowered = raw.lower()
        parts = raw.split(";")[1:]
        attrs = {part.split("=")[0].strip().lower(): part.partition("=")[2].strip().lower() for part in parts}
        flags.append(("secure" in lowered, "httponly" in lowered, attrs.get("samesite", ""), attrs.get("path", "")))
    return flags


_VARIANTS = (None, {"X-Forwarded-For": _FORGED}, {"X-Forwarded-For": "198.51.100.200"})


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize(("method", "path"), [("GET", "/health"), ("GET", "/login"), ("POST", "/login")])
def test_forwarded_header_has_no_other_effect(http, method, path):
    """OD-2: for an untrusted peer the header changes no status, body, header, cookie flag or limiter key."""
    with _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url, follow_redirects=False) as client:
        responses = []
        for extra in _VARIANTS:
            headers = dict(extra or {})
            if method == "POST":
                responses.append(client.post(path, data={"username": "nobody", "password": "x"}, headers=headers))
            else:
                responses.append(client.get(path, headers=headers))
        if method == "POST":
            assert set(routes._login_failures) == {"127.0.0.1"}, "limiter key must stay the peer address"
        normalized = [_normalize_nonce(r) for r in responses]
        # (1) no other effect on normalized status, body and headers
        for other in normalized[1:]:
            assert other[0] == normalized[0][0], "status changed"
            assert other[1] == normalized[0][1], "normalized body changed"
            assert other[2] == normalized[0][2], "normalized headers changed"
        # (2) nonce agreement and freshness
        nonces = [n[3] for n in normalized]
        assert len(set(nonces)) == 3, "nonces must differ per request"
        for response, nonce in zip(responses, nonces, strict=True):
            attrs = re.findall(r'nonce="([^"]*)"', response.text)
            assert all(a == nonce for a in attrs), "body nonce differs from header nonce"
        # (3) cookie flags
        assert _cookie_flags(responses[1]) == _cookie_flags(responses[0])
        assert _cookie_flags(responses[2]) == _cookie_flags(responses[0])


@pytest.mark.parametrize("http", PARSERS)
def test_trusted_peer_limiter_key_is_the_resolved_address(http):
    with _server(http, _TRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        client.post("/login", data={"username": "nobody", "password": "x"}, headers={"X-Forwarded-For": "198.51.100.9"})
        assert set(routes._login_failures) == {"198.51.100.9"}


def _request(value: bytes) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "headers": [(b"x-forwarded-for", value)],
        "client": ("127.0.0.1", 1),
        "query_string": b"",
    }
    return Request(scope)


_MANY = b", ".join(b"198.51.100.%d" % (i % 250) for i in range(10_000))


@pytest.mark.parametrize("value", [_MANY, b"\xff\xfe\x80, \xc3"])
def test_warning_function_never_raises_and_returns_nothing(value):
    from triggarr.web.middleware import _warn_untrusted_forwarder

    assert _warn_untrusted_forwarder(_request(value)) is None


@pytest.mark.parametrize("http", PARSERS)
def test_hostile_header_does_not_change_response(http):
    with _server(http, _UNTRUSTED) as srv, httpx.Client(base_url=srv.base_url) as client:
        plain = client.get("/health")
        # Large but under h11's 16 KiB incomplete-request limit: a bigger header is refused by the server
        # itself (400, before the app runs) whenever the request arrives in more than one TCP read.
        hostile = client.get("/health", headers={"X-Forwarded-For": ", ".join(["198.51.100.1"] * 900)})
        assert (plain.status_code, plain.text) == (hostile.status_code, hostile.text)


def _code_lines(path: Path) -> list[str]:
    return [line for line in path.read_text().splitlines() if not line.strip().startswith("#")]


def test_source_reads_x_forwarded_for_on_exactly_one_line():
    hits = []
    host_hits = []
    for path in _ROOT.rglob("*.py"):
        for line in _code_lines(path):
            lowered = line.lower()
            if "x-forwarded-for" in lowered and "headers.get" in lowered:  # .get( and .getlist(
                hits.append((path, line))
            if "x-forwarded-host" in lowered:
                host_hits.append((path, line))
    assert len(hits) == 1, hits
    assert host_hits == []
