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

import asyncio
import re
import socket
import time

import httpx
import pytest

from tests.realserver import RealServer, build_production_app, proxied_path, raw_request
from tests.test_auth_routes import _TEST_PASSWORD, _TEST_SESSION_SECRET, _configured_auth
from triggarr.auth import sign_session
from triggarr.models.config import AuthConfig
from triggarr.web import routes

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



# ---------------------------------------------------------------------------
# Helpers for the characterization groups
# ---------------------------------------------------------------------------

_HTML = {"Accept": "text/html"}
_PREFIX = "/triggarr"
_SETTINGS_MARKER = "<h1 class=\"text-2xl font-bold mb-6\">Settings</h1>"
_LOGIN_MARKER = "Sign In"


def _server(http, *, auth=None, **kwargs):
    return RealServer(build_production_app(auth if auth is not None else _configured_auth()), http=http, **kwargs)


def _client(srv):
    return httpx.Client(base_url=srv.base_url, follow_redirects=False)


def _wrong_login(client, headers=None):
    """POST /login with a wrong username (no bcrypt runs)."""
    return client.post("/login", data={"username": "nobody", "password": "x"}, headers=headers or {})


def _session_cookie():
    return sign_session("admin", _TEST_SESSION_SECRET)


# ---------------------------------------------------------------------------
# Group A: sub-path deployment (R3). Server root_path=/triggarr, prefix-stripping proxy.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize("path", ["/health", "/login", "/static/css/output.css", "/reset/request"])
def test_subpath_public_pages_reachable(http, path):
    """R3: public pages answer 200 when the app runs under a path prefix."""
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("http", PARSERS)
def test_subpath_setup_reachable_and_redirects_prefixed(http):
    """R3: needs-setup app serves /setup and redirects other pages to the prefixed /setup."""
    with _server(http, auth=AuthConfig(), root_path=_PREFIX) as srv, _client(srv) as client:
        assert client.get("/setup").status_code == 200
        resp = client.get("/settings", headers=_HTML)
        assert resp.status_code == 302
        assert resp.headers["location"] == f"{_PREFIX}/setup"


@pytest.mark.parametrize("http", PARSERS)
def test_subpath_unauthenticated_redirect_prefixed(http):
    """R3: unauthenticated browser request is sent to the prefixed login with a prefixed next."""
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        resp = client.get("/settings", headers=_HTML)
        assert resp.status_code == 302
        assert resp.headers["location"] == f"{_PREFIX}/login?next={_PREFIX}/settings"
        assert client.get("/settings").status_code == 401


@pytest.mark.parametrize("http", PARSERS)
def test_subpath_login_redirects_stay_in_app(http):
    """R3: sign-in redirects to the prefixed next target, and keeps an outside target inside the app."""
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        data = {"username": "admin", "password": _TEST_PASSWORD, "next": f"{_PREFIX}/settings"}
        resp = client.post("/login", data=data)
        assert resp.status_code == 303
        assert resp.headers["location"] == f"{_PREFIX}/settings"
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        data = {"username": "admin", "password": _TEST_PASSWORD, "next": "/elsewhere"}
        resp = client.post("/login", data=data)
        assert resp.status_code == 303
        assert httpx.URL(resp.headers["location"]).path == f"{_PREFIX}/"


_BARE_ROOT_ABSOLUTE = re.compile(r'(action|href|src|hx-[a-z-]+)="/(?!triggarr/)')


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize(
    "url",
    [
        "/reset/request",
        "/settings",
    ],
)
def test_subpath_rendered_links_carry_prefix(http, url):
    """R3: rendered pages contain no root-absolute attribute value that lacks the prefix."""
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        client.cookies.set("triggarr_session", _session_cookie())
        resp = client.get(url)
        assert resp.status_code == 200
        assert _BARE_ROOT_ABSOLUTE.search(resp.text) is None


_FORM_ACTION = re.compile(r'<form[^>]*action="([^"]+)"')
_NEXT_VALUE = re.compile(r'name="next" value="([^"]*)"')


def _path_of(address: str) -> str:
    return httpx.URL(address).raw_path.decode().split("?")[0] if address.startswith("http") else address.split("?")[0]


def _browser_address(address: str) -> str:
    """Root-relative form (path and query) of an address the browser sees; the host is dropped."""
    url = httpx.URL(address)
    return url.raw_path.decode() if address.startswith("http") else address


async def _open_dashboard_db(tmp_path):
    """A real, initialized database so the dashboard page the flow navigates to can render."""
    import aiosqlite

    from triggarr.db import init_db

    path = tmp_path / "flow.db"
    db = await aiosqlite.connect(path)
    await init_db(db, path)
    return db


@pytest.mark.parametrize("http", PARSERS)
def test_subpath_flow_sign_in_navigate_sign_out(http, tmp_path):
    """The whole browser journey under /triggarr through a prefix-stripping proxy, prefix exactly once."""
    app = build_production_app(_configured_auth())
    app.state.triggarr_state = {"search_log": []}
    app.state.db = asyncio.run(_open_dashboard_db(tmp_path))
    try:
        _run_subpath_flow(app, http)
    finally:
        asyncio.run(app.state.db.close())


def _run_subpath_flow(app, http):
    def visible(address: str) -> str:
        browser = _browser_address(address)
        assert "/triggarr/triggarr" not in browser
        return browser

    with RealServer(app, http=http, root_path=_PREFIX) as srv, _client(srv) as client:
        # 1. protected page without a session
        resp = client.get("/settings", headers=_HTML)
        assert resp.status_code == 302
        assert visible(resp.headers["location"]) == f"{_PREFIX}/login?next={_PREFIX}/settings"
        # 2. login page, forwarded as the proxy would
        login = client.get(proxied_path(visible(resp.headers["location"]), _PREFIX))
        assert login.status_code == 200
        action = visible(_FORM_ACTION.search(login.text).group(1))
        assert _path_of(action) == f"{_PREFIX}/login"
        next_value = _NEXT_VALUE.search(login.text).group(1)
        # 3. sign in
        post = client.post(
            proxied_path(action, _PREFIX),
            data={"username": "admin", "password": _TEST_PASSWORD, "next": next_value},
        )
        assert post.status_code == 303
        assert visible(post.headers["location"]) == f"{_PREFIX}/settings"
        # 4. return to the page
        page = client.get(proxied_path(post.headers["location"], _PREFIX))
        assert page.status_code == 200
        assert _SETTINGS_MARKER in page.text
        # 5. navigate: dashboard link
        hrefs = [visible(h) for h in re.findall(r'href="([^"]+)"', page.text) if h.startswith(("/", "http"))]
        dashboard = next(h for h in hrefs if _path_of(h) in (_PREFIX, f"{_PREFIX}/"))
        assert client.get(proxied_path(dashboard, _PREFIX)).status_code == 200
        # 6. sign out
        logout_action = next(
            visible(a) for a in _FORM_ACTION.findall(page.text) if _path_of(visible(a)).endswith("/logout")
        )
        assert _path_of(logout_action) == f"{_PREFIX}/logout"
        out = client.post(proxied_path(logout_action, _PREFIX))
        assert out.status_code in (302, 303)
        target = visible(out.headers["location"])
        assert _path_of(target).startswith(f"{_PREFIX}/")
        final = client.get(proxied_path(target, _PREFIX))
        assert final.status_code == 200
        assert _LOGIN_MARKER in final.text
        # 7. protected again
        again = client.get("/settings", headers=_HTML)
        assert again.status_code == 302
        assert visible(again.headers["location"]) == f"{_PREFIX}/login?next={_PREFIX}/settings"


@pytest.mark.parametrize("http", PARSERS)
def test_subpath_unstripped_prefix_observation(http):
    """Evidence for the Phase 95 COMPAT-03 sub-path row: GET /triggarr/health with the prefix NOT stripped.

    Observed: 401. uvicorn prepends the prefix again, so the app sees /triggarr/triggarr/health,
    which is not an exempt path and is refused by the sign-in gate.
    """
    with _server(http, root_path=_PREFIX) as srv, _client(srv) as client:
        assert client.get("/triggarr/health").status_code == 401


# ---------------------------------------------------------------------------
# Group B: client address (R4a, R4b) and trusted proxy (R7)
# ---------------------------------------------------------------------------

_TRUSTED = "127.0.0.1"
_UNTRUSTED = "10.255.255.1"


@pytest.mark.parametrize("http", PARSERS)
def test_client_addr_trusted_proxy_uses_forwarded_address(http):
    """R4b (supported case): a trusted peer's X-Forwarded-For becomes the limiter key."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        _wrong_login(client, {"X-Forwarded-For": "203.0.113.7"})
        _wrong_login(client, {"X-Forwarded-For": "198.51.100.9"})
        assert set(routes._login_failures) == {"203.0.113.7", "198.51.100.9"}


@pytest.mark.parametrize("http", PARSERS)
def test_client_addr_untrusted_proxy_shares_one_bucket(http):
    """R4a: behind a proxy that is not trusted, every user is counted under the proxy's address."""
    with _server(http, forwarded_allow_ips=_UNTRUSTED) as srv, _client(srv) as client:
        _wrong_login(client, {"X-Forwarded-For": "203.0.113.7"})
        _wrong_login(client, {"X-Forwarded-For": "198.51.100.9"})
        assert set(routes._login_failures) == {"127.0.0.1"}
        assert len(routes._login_failures["127.0.0.1"]) == 2


@pytest.mark.parametrize("http", PARSERS)
def test_client_addr_trust_everything_allows_spoofed_keys(http):
    """R4b: with trust set to '*', invented forwarded addresses each create their own limiter key."""
    with _server(http, forwarded_allow_ips="*") as srv, _client(srv) as client:
        for addr in ("203.0.113.1", "203.0.113.2", "203.0.113.3"):
            _wrong_login(client, {"X-Forwarded-For": addr})
        assert len(routes._login_failures) == 3


@pytest.mark.parametrize("http", PARSERS)
def test_client_addr_forwarded_host_does_not_change_origin_check(http):
    """R7: X-Forwarded-Host from a trusted peer does not make a foreign Origin acceptable."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _wrong_login(client, {"Origin": "http://evil.example", "X-Forwarded-Host": "evil.example"})
        assert resp.status_code == 403


@pytest.mark.parametrize("http", PARSERS)
def test_client_addr_trusted_proxy_browser_post_not_blocked(http):
    """R7: a browser POST through a trusted proxy with matching Origin and Host is not a false 403."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _wrong_login(
            client, {"Origin": "https://example.com", "Host": "example.com", "X-Forwarded-Proto": "https"}
        )
        assert resp.status_code != 403


@pytest.mark.parametrize("http", PARSERS)
def test_trusted_proxy_cross_site_fetch_metadata_rejected(http):
    """Through a trusted proxy, Sec-Fetch-Site: cross-site is a 403 on the login form."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _wrong_login(
            client,
            {"Sec-Fetch-Site": "cross-site", "X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"},
        )
        assert resp.status_code == 403


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize(
    "extra",
    [
        {"Sec-Fetch-Site": "same-origin", "Origin": "https://example.com", "Host": "example.com"},
        {"Origin": "https://example.com", "Host": "example.com:443"},
    ],
)
def test_trusted_proxy_same_origin_browser_post_not_blocked(http, extra):
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _wrong_login(client, {**extra, "X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"})
        assert resp.status_code != 403


@pytest.mark.parametrize("http", PARSERS)
def test_trusted_proxy_forged_forwarded_host_is_not_trusted(http):
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _wrong_login(
            client,
            {
                "Origin": "https://example.com",
                "Host": "internal:8484",
                "X-Forwarded-Host": "example.com",
                "X-Forwarded-For": "203.0.113.7",
                "X-Forwarded-Proto": "https",
            },
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Group C: Secure flag through the proxy (R5)
# ---------------------------------------------------------------------------


def _signin(client, headers=None):
    return client.post("/login", data={"username": "admin", "password": _TEST_PASSWORD}, headers=headers or {})


@pytest.mark.parametrize("http", PARSERS)
def test_secure_flag_behind_trusted_proxy(http):
    """R5: sign-in via a trusted proxy reporting https sets Secure, HttpOnly, SameSite=lax, Path=/."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        resp = _signin(client, {"X-Forwarded-Proto": "https"})
        assert resp.status_code == 303
        cookie = next(v for k, v in resp.headers.multi_items() if k == "set-cookie" and "triggarr_session" in v)
        attrs = {part.strip().lower() for part in cookie.split(";")[1:]}
        assert {"secure", "httponly", "samesite=lax", "path=/"} <= attrs


@pytest.mark.parametrize("http", PARSERS)
def test_secure_flag_absent_from_untrusted_peer(http):
    """R5: the same request from an untrusted peer gets no Secure attribute."""
    with _server(http, forwarded_allow_ips=_UNTRUSTED) as srv, _client(srv) as client:
        resp = _signin(client, {"X-Forwarded-Proto": "https"})
        cookie = next(v for k, v in resp.headers.multi_items() if k == "set-cookie" and "triggarr_session" in v)
        assert "secure" not in {part.strip().lower() for part in cookie.split(";")[1:]}


# ---------------------------------------------------------------------------
# Group D: path probes over a raw socket (R2a)
# ---------------------------------------------------------------------------

_BYPASS_PROBES = [
    "/login/../settings",
    "/static/../settings",
    "/static/%2e%2e/settings",
    "/health%2f..%2fsettings",
    "/setup/../settings",
    "//settings",
]


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize("target", _BYPASS_PROBES)
def test_path_probe_exempt_prefix_does_not_reach_settings(http, target):
    """R2a: no dot-segment, encoded or doubled-slash probe reaches the settings page without a session."""
    with _server(http) as srv:
        resp = raw_request(srv.port, "GET", target)
        assert resp.status in (302, 401, 404)
        assert _SETTINGS_MARKER not in resp.body.decode("utf-8", "replace")


@pytest.mark.parametrize("http", PARSERS)
@pytest.mark.parametrize(("target", "expected"), [("//login", 401), ("//health", 401)])
def test_path_probe_doubled_slash_observation(http, target, expected):
    """R2a observation: status for a doubled-slash form of an exempt path (observed: 401 for both)."""
    with _server(http) as srv:
        assert raw_request(srv.port, "GET", target).status == expected


@pytest.mark.parametrize("http", PARSERS)
def test_path_probe_encoded_letter_resolves_to_login(http):
    """R2a: /%6Cogin is unquoted by uvicorn and serves the login page."""
    with _server(http) as srv:
        resp = raw_request(srv.port, "GET", "/%6Cogin")
        assert resp.status == 200
        assert _LOGIN_MARKER in resp.body.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Group E: slash redirect (R11)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("http", PARSERS)
def test_slash_redirect_location_is_a_same_origin_path(http):
    """R11: /login/ redirects with a Location that is a path on the page's own origin.

    Recorded in Phase 94 as an absolute address built from the request Host; changed in Phase 95
    plan 95-16 as part of M20.
    """
    with _server(http) as srv, _client(srv) as client:
        resp = client.get("/login/")
        assert resp.status_code == 307
        assert resp.headers["location"] == "/login"


# ---------------------------------------------------------------------------
# Group F: limiter eviction in supported configurations (R4c)
# ---------------------------------------------------------------------------
#
# Question: in a deployment Triggarr supports (direct access, or a correctly configured trusted
# proxy; never TRUSTED_PROXY_IPS=*), can an attacker push a used-up sign-in record out of the
# limiter's table and return to that same address with a fresh allowance?
#
# Only the table size is scaled: production holds 10,000 records, the tests use 4, so every
# address count below scales with that number. "Used up" is 10 wrong-username POST /login
# requests from one address followed by an 11th that returns 429. A "real client address" is
# what a correctly configured appending proxy reports: the right-most X-Forwarded-For entry.
# IPv6 entries are written in the bracketed form that uvicorn's _parse_host_port accepts.

_SCALED_TABLE = 4
_LIMIT = 10


@pytest.fixture
def small_table(monkeypatch):
    monkeypatch.setattr(routes._login_limiter, "max_tracked_ips", _SCALED_TABLE)


def _xff(real: str, forged: str | None = None) -> dict[str, str]:
    shown = f"[{real}]" if ":" in real else real
    return {"X-Forwarded-For": f"{forged}, {shown}" if forged else shown}


def _use_up(client, headers=None):
    for _ in range(_LIMIT):
        assert _wrong_login(client, headers).status_code == 200
    assert _wrong_login(client, headers).status_code == 429


@pytest.mark.parametrize("http", PARSERS)
def test_evict_direct_access_forged_headers_make_one_record(http, small_table):
    """R4c F1: direct access (peer not trusted): forged forwarding headers never create more records."""
    with _server(http, forwarded_allow_ips=_UNTRUSTED) as srv, _client(srv) as client:
        _use_up(client)
        for i in range(8):
            forged = {
                "X-Forwarded-For": f"203.0.113.{i}",
                "Forwarded": f"for=198.51.100.{i}",
                "X-Real-IP": f"192.0.2.{i}",
            }
            assert _wrong_login(client, forged).status_code == 429
        assert list(routes._login_failures) == ["127.0.0.1"]
        assert _wrong_login(client).status_code == 429


@pytest.mark.parametrize("http", PARSERS)
def test_evict_trusted_proxy_one_real_address_stays_one_record(http, small_table):
    """R4c F2: trusted appending proxy, attacker with one real address: forged left entries are ignored."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        real = "198.51.100.10"
        _use_up(client, _xff(real))
        for i in range(8):
            assert _wrong_login(client, _xff(real, forged=f"203.0.113.{i}")).status_code == 429
        assert list(routes._login_failures) == [real]
        assert _wrong_login(client, _xff(real)).status_code == 429


def _flush_attempt(http, others: int, real_addrs: list[str]):
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        target = real_addrs[0]
        _use_up(client, _xff(target))
        for addr in real_addrs[1 : 1 + others]:
            _wrong_login(client, _xff(addr))
        resp = _wrong_login(client, _xff(target))
        return resp.status_code, len(routes._login_failures.get(target, []))


_V6_ADDRS = [f"2001:db8::{n:x}" for n in range(1, 8)]


@pytest.mark.parametrize("http", PARSERS)
def test_evict_trusted_proxy_many_addresses_table_full(http, small_table):
    """R4c F3: attacker owning a whole /64 uses one request from each of 4 other addresses (the table size)."""
    status, tracked = _flush_attempt(http, others=_SCALED_TABLE, real_addrs=_V6_ADDRS)
    assert (status, tracked) == (429, _LIMIT)


@pytest.mark.parametrize("http", PARSERS)
def test_evict_trusted_proxy_many_addresses_one_short_of_table(http, small_table):
    """R4c F4: the same with 3 other addresses, one fewer than the table holds."""
    status, tracked = _flush_attempt(http, others=_SCALED_TABLE - 1, real_addrs=_V6_ADDRS)
    assert (status, tracked) == (429, _LIMIT)


@pytest.mark.parametrize("http", PARSERS)
def test_evict_ipv6_neighbours_each_get_their_own_record(http, small_table):
    """R4c F5 (observation): each distinct address in one /64 is its own record with its own allowance."""
    with _server(http, forwarded_allow_ips=_TRUSTED) as srv, _client(srv) as client:
        for addr in _V6_ADDRS[:3]:
            _wrong_login(client, _xff(addr))
        assert set(routes._login_failures) == set(_V6_ADDRS[:3])
        assert all(len(v) == 1 for v in routes._login_failures.values())
