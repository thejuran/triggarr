"""No-Docker regression tests for items reproduced by the Phase 95 compatibility matrix.

M20: behind an HTTPS proxy that is not listed in TRUSTED_PROXY_IPS the application believes the
connection is plain http, so every address it wrote into a page or a redirect started with
``http://``. Every in-app address must be a path on the page's own origin, under the deployment
root path, whatever scheme or host the server believes it has.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit

import aiosqlite
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Mount

from tests.realserver import RealServer, build_production_app, raw_request
from tests.test_auth_routes import _TEST_PASSWORD, _TEST_SESSION_SECRET, _configured_auth, auth_state
from triggarr.auth import sign_session
from triggarr.clients.base import Tag
from triggarr.db import init_db, insert_search_entry
from triggarr.models.config import AuthConfig, InstanceConfig
from triggarr.web import routes as routes_module

REPO = Path(__file__).resolve().parent.parent
PREFIXES = [pytest.param("", id="no-prefix"), pytest.param("/triggarr", id="sub-path")]

# ---------------------------------------------------------------------------
# The address check
# ---------------------------------------------------------------------------

_ATTRIBUTE = re.compile(
    r"""(?<![\w-])(?:action|href|src|hx-get|hx-post|hx-put|hx-patch|hx-delete|data-base-url)"""
    r"""\s*=\s*(?:"([^"]*)"|'([^']*)')"""
)
_INLINE_AJAX = re.compile(r"""htmx\.ajax\(\s*(['"])[A-Za-z]+\1\s*,\s*(['"])(.*?)\2""")

# Values that are allowed to leave the page's own origin: a bare fragment link and links to GitHub.
_ALLOWED_EXACT = frozenset({"#"})
_ALLOWED_PREFIXES = ("https://github.com/",)


def collect_addresses(html: str) -> list[str]:
    """Every address-bearing attribute value on the page, then the address of each inline htmx.ajax call."""
    values = [first if first is not None else second for first, second in _ATTRIBUTE.findall(html)]
    values.extend(match.group(3) for match in _INLINE_AJAX.finditer(html))
    return values


def address_problems(html: str, prefix: str, extra_allowed_prefixes: tuple[str, ...] = ()) -> list[str]:
    """Collected values that are not paths on the page's own origin under ``prefix``.

    ``extra_allowed_prefixes`` lets a caller name further external addresses for one page; the
    default allows only what every page may link to.
    """
    problems = []
    for value in collect_addresses(html):
        if value in _ALLOWED_EXACT or value.startswith(_ALLOWED_PREFIXES + tuple(extra_allowed_prefixes)):
            continue
        if value.startswith(prefix + "/") and not value.startswith("//") and "://" not in value:
            continue
        problems.append(f"{value} (not a path under {prefix or '/'})")
    return problems


def _clean_page(prefix: str) -> str:
    return (
        f'<link rel="stylesheet" href="{prefix}/static/css/output.css">'
        f'<script src="{prefix}/static/js/app.js"></script>'
        f'<form method="post" action="{prefix}/login"></form>'
        f'<a href="{prefix}/">home</a><a href="#">top</a><a href="https://github.com/thejuran/triggarr">repo</a>'
        f'<div hx-get="{prefix}/partials/stats" hx-post="{prefix}/a" hx-put="{prefix}/b"'
        f' hx-patch="{prefix}/c" hx-delete="{prefix}/d" data-base-url="{prefix}/partials/log-viewer"></div>'
        f"<script>htmx.ajax('GET', '{prefix}/changelog', {{target: '#x'}});</script>"
    )


@pytest.mark.parametrize("prefix", PREFIXES)
def test_address_check_accepts_a_clean_page(prefix):
    assert address_problems(_clean_page(prefix), prefix) == []


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize(
    ("good", "bad"),
    [
        ('action="{p}/login"', 'action="http://testserver/login"'),
        ('hx-get="{p}/partials/stats"', 'hx-get="http://testserver/partials/stats"'),
        ("htmx.ajax('GET', '{p}/changelog'", "htmx.ajax('GET', 'http://testserver/changelog'"),
    ],
    ids=["form-action", "hx-get", "inline-ajax"],
)
def test_address_check_reports_one_absolute_address(prefix, good, bad):
    page = _clean_page(prefix)
    good = good.format(p=prefix)
    assert good in page
    problems = address_problems(page.replace(good, bad), prefix)
    assert len(problems) == 1
    assert problems[0].startswith("http://testserver/")


def test_address_check_reports_an_address_that_drops_the_prefix():
    page = _clean_page("/triggarr").replace('action="/triggarr/login"', 'action="/login"')
    problems = address_problems(page, "/triggarr")
    assert len(problems) == 1
    assert problems[0].startswith("/login ")


@pytest.mark.parametrize("prefix", PREFIXES)
def test_address_check_reports_a_scheme_relative_address(prefix):
    page = _clean_page(prefix).replace(f'href="{prefix}/"', 'href="//evil.example/x"')
    problems = address_problems(page, prefix)
    assert len(problems) == 1
    assert problems[0].startswith("//evil.example/x")


def test_address_check_collects_every_attribute_kind():
    page = (
        '<a href="/1"></a><img src="/2"><form action="/3"></form>'
        '<div hx-get="/4" hx-post="/5" hx-put="/6" hx-patch="/7" hx-delete="/8" data-base-url="/9"></div>'
        "<script>htmx.ajax('POST', '/10', {});</script>"
        '<div data-href="/ignored" data-src="/ignored"></div>'
    )
    assert collect_addresses(page) == [f"/{n}" for n in range(1, 11)]


# ---------------------------------------------------------------------------
# Set-up helpers shared by the M20 fix plans
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _restore_auth_state():
    original = dict(auth_state)
    yield
    auth_state.clear()
    auth_state.update(original)


def _app(tmp_path: Path, name: str, auth: AuthConfig) -> FastAPI:
    """The production app on a private config file, so no two states share a limiter or a token."""
    directory = tmp_path / name
    directory.mkdir()
    config = directory / "triggarr.toml"
    config.write_text('[general]\nlog_level = "info"\n')
    app = build_production_app(auth)
    app.state.config_path = config
    return app


def configured_client(tmp_path: Path, name: str, root_path: str) -> TestClient:
    """A signed-out client for an app with credentials."""
    return TestClient(_app(tmp_path, name, _configured_auth()), follow_redirects=False, root_path=root_path)


def signed_in_client(tmp_path: Path, name: str, root_path: str) -> TestClient:
    """A client carrying a valid session for an app with credentials."""
    client = configured_client(tmp_path, name, root_path)
    client.cookies.set("triggarr_session", sign_session("admin", _TEST_SESSION_SECRET))
    return client


def needs_setup_client(tmp_path: Path, name: str, root_path: str) -> TestClient:
    """A client for an app that has no credentials yet."""
    return TestClient(_app(tmp_path, name, AuthConfig()), follow_redirects=False, root_path=root_path)


# ---------------------------------------------------------------------------
# M20 regression tests
# ---------------------------------------------------------------------------

_LOGIN_FORM_DATA = {"username": "nobody", "password": "x"}


def _page_states(tmp_path: Path, prefix: str):
    """Yield (state, response) for every state of the four signed-out pages a handler reaches."""
    counter = iter(range(1000))

    def fresh(kind):
        factory = {"configured": configured_client, "setup": needs_setup_client}[kind]
        return factory(tmp_path, f"s{next(counter)}", prefix)

    yield "sign-in page", 200, fresh("configured").get("/login")
    yield "sign-in page with a return address", 200, fresh("configured").get(f"/login?next={prefix}/settings")
    yield "sign-in page after setup", 200, fresh("configured").get("/login?setup=done")
    yield "sign-in page after a wrong entry", 200, fresh("configured").post("/login", data=_LOGIN_FORM_DATA)
    yield "reset request page", 200, fresh("configured").get("/reset/request")
    submitted = fresh("configured")
    yield "reset request page after a request", 200, submitted.post("/reset/request")
    yield "reset token page", 200, fresh("configured").get("/reset/confirm")
    yield "reset token page with a field error", 200, fresh("configured").post(
        "/reset/confirm", data={"token": "t", "new_password": "a", "confirm_password": "b"}
    )
    yield "reset token page with a wrong token", 200, fresh("configured").post(
        "/reset/confirm", data={"token": "t", "new_password": "a", "confirm_password": "a"}
    )
    yield "setup page", 200, fresh("setup").get("/setup")
    yield "setup page after mismatched passwords", 200, fresh("setup").post(
        "/setup", data={"username": "admin", "password": "a", "confirm_password": "b"}
    )
    yield "setup finished page", 200, fresh("setup").post(
        "/setup", data={"username": "admin", "password": _TEST_PASSWORD, "confirm_password": _TEST_PASSWORD}
    )


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_sign_in_addresses_stay_on_the_page_origin(tmp_path, prefix):
    problems: list[str] = []
    exact = {
        "sign-in page": [f"{prefix}/login", f"{prefix}/reset/request"],
        "setup page": [f"{prefix}/setup"],
    }
    for state, status, response in _page_states(tmp_path, prefix):
        assert response.status_code == status, f"{state}: expected {status}, got {response.status_code}"
        addresses = collect_addresses(response.text)
        assert addresses, f"{state}: no address found on the page"
        problems.extend(f"{problem} on the {state}" for problem in address_problems(response.text, prefix))
        missing = [want for want in exact.get(state, []) if want not in addresses]
        problems.extend(f"{', '.join(addresses)} lacks {want} on the {state}" for want in missing)
    assert not problems, "; ".join(problems)


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_redirects_stay_on_the_page_origin(tmp_path, prefix):
    mismatches: list[str] = []

    def expect(label: str, status: int, resp, expected: str, header: str = "location") -> None:
        assert resp.status_code == status, f"{label}: expected status {status}, got {resp.status_code}"
        actual = resp.headers.get(header)
        if actual != expected:
            mismatches.append(f"{actual} on {label} (expected {expected})")

    login = {"username": "admin", "password": _TEST_PASSWORD}
    setup_done = f"{prefix}/login?setup=done"
    settings = f"{prefix}/settings"

    sign_in = configured_client(tmp_path, "sign-in", prefix).post("/login", data=login)
    expect("correct sign-in", 303, sign_in, f"{prefix}/")
    expect("sign-out", 303, signed_in_client(tmp_path, "sign-out", prefix).post("/logout"), f"{prefix}/login")
    setup_get = configured_client(tmp_path, "setup-get", prefix).get("/setup")
    expect("GET /setup when configured", 302, setup_get, setup_done)
    expect(
        "POST /setup when configured",
        302,
        configured_client(tmp_path, "setup-post", prefix).post("/setup", data={}),
        setup_done,
    )
    signed_in_login = signed_in_client(tmp_path, "signed-in-login", prefix).get("/login")
    expect("sign-in page with a session", 302, signed_in_login, f"{prefix}/")
    expect(
        "rejected security setting",
        303,
        signed_in_client(tmp_path, "security", prefix).post("/settings/security", data={"auth_method": "Disabled"}),
        settings,
    )
    expect(
        "security setting saved",
        303,
        signed_in_client(tmp_path, "security-save", prefix).post("/settings/security", data={"auth_method": "Forms"}),
        settings,
    )
    removal = signed_in_client(tmp_path, "hx", prefix).post(
        "/api/instance/remove/radarr/Missing", headers={"HX-Request": "true"}
    )
    expect("HX-Redirect after removing a missing instance", 200, removal, settings, header="hx-redirect")

    assert not mismatches, "; ".join(mismatches)


_SCANNED_TEMPLATES = ("login.html", "reset.html", "setup.html", "base-auth.html")


def test_m20_handlers_and_signed_out_templates_no_longer_call_url_for():
    offenders = []
    routes = REPO / "triggarr" / "web" / "routes.py"
    for number, line in enumerate(routes.read_text().splitlines(), start=1):
        if "url_for(" in line and not line.lstrip().startswith("#"):
            offenders.append(f"routes.py:{number}")
    for name in _SCANNED_TEMPLATES:
        text = (REPO / "triggarr" / "templates" / name).read_text()
        lines = text.splitlines()
        offenders.extend(f"{name}:{number}" for number, line in enumerate(lines, start=1) if "url_for(" in line)
    assert not offenders, "url_for still called at " + ", ".join(offenders)


# ---------------------------------------------------------------------------
# The trailing-slash redirect (R11), on a real server
# ---------------------------------------------------------------------------

_HTML = {"Accept": "text/html"}


def _real_server(prefix: str) -> RealServer:
    return RealServer(build_production_app(_configured_auth()), root_path=prefix)


def _signed_in_http(server: RealServer) -> httpx.Client:
    client = httpx.Client(base_url=server.base_url, follow_redirects=False)
    client.cookies.set("triggarr_session", sign_session("admin", _TEST_SESSION_SECRET))
    return client


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_slash_redirect_stays_on_the_page_origin(prefix):
    with _real_server(prefix) as server:
        with httpx.Client(base_url=server.base_url, follow_redirects=False) as client:
            plain = client.get("/login/")
            assert plain.status_code == 307, f"{plain.headers.get('location')} status {plain.status_code}"
            assert plain.headers["location"] == f"{prefix}/login", f"{plain.headers['location']} for GET /login/"
            query = client.get("/login/?next=%2Fsettings")
            assert query.headers["location"] == f"{prefix}/login?next=%2Fsettings", (
                f"{query.headers['location']} for GET /login/?next=..."
            )
            posted = client.post("/login/", data={"username": "nobody", "password": "x"})
            assert posted.status_code == 307, f"{posted.headers.get('location')} status {posted.status_code}"
            assert posted.headers["location"] == f"{prefix}/login", f"{posted.headers['location']} for POST /login/"
        with _signed_in_http(server) as client:
            settings = client.get("/settings/")
            assert settings.status_code == 307, f"{settings.headers.get('location')} status {settings.status_code}"
            assert settings.headers["location"] == f"{prefix}/settings", (
                f"{settings.headers['location']} for GET /settings/"
            )


@pytest.mark.parametrize("prefix", PREFIXES)
def test_slash_redirect_only_fires_for_a_real_route(prefix):
    with _real_server(prefix) as server:
        with _signed_in_http(server) as client:
            with_slash = client.get("/no-such-page/")
            without = client.get("/no-such-page")
            assert with_slash.status_code == without.status_code == 404
            assert with_slash.content == without.content
            assert with_slash.headers["content-type"] == without.headers["content-type"]
            assert client.get("/settings").status_code == 200
            assert client.get("/health").status_code == 200
        with httpx.Client(base_url=server.base_url, follow_redirects=False) as client:
            signed_out = client.get("/settings/", headers=_HTML)
            location = signed_out.headers.get("location", "")
            assert signed_out.status_code == 302, f"{location} status {signed_out.status_code}"
            assert location.startswith(f"{prefix}/login?next="), f"{location} for signed-out GET /settings/"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_slash_redirect_keeps_an_encoded_question_mark_or_hash_in_the_path(prefix):
    with _real_server(prefix) as server, _signed_in_http(server) as client:
        for encoded in ("%3F", "%23"):
            response = client.get(f"/api/tags/radarr/a{encoded}b/")
            location = response.headers.get("location", "")
            assert response.status_code == 307, f"{location} status {response.status_code}"
            assert location == f"{prefix}/api/tags/radarr/a{encoded}b", f"{location} for GET a{encoded}b/"
        query = client.get("/api/tags/radarr/a%3Fb/?x=1")
        assert query.headers.get("location") == f"{prefix}/api/tags/radarr/a%3Fb?x=1"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_slash_redirect_keeps_an_encoded_query_through_a_real_server(prefix):
    with _real_server(prefix) as server:
        response = raw_request(server.port, "GET", "/login/?a=%C3%A9&b=1")
        assert response.status == 307, f"status {response.status}"
        assert response.header("location") == f"{prefix}/login?a=%C3%A9&b=1"


@pytest.mark.parametrize(
    ("raw_query", "expected"),
    [(b"q=\xc3\xa9", "q=%C3%A9"), (b"\xff", "%FF"), (b"a=%C3%A9&b=1", "a=%C3%A9&b=1"), (b"a=1#x", "a=1%23x")],
    ids=["utf8", "invalid-utf8", "already-encoded", "hash"],
)
def test_slash_redirect_target_keeps_the_query_bytes(raw_query, expected):
    """95 FIX1 WR-01: the query is passed on byte for byte, not decoded as latin-1 and encoded again.

    uvicorn's parsers refuse raw non-ASCII bytes before the app runs, so this is checked on the helper
    with the bytes an ASGI server may put in ``query_string``.
    """
    from triggarr.web.urls import _slash_redirect_target

    app = build_production_app(_configured_auth())
    scope = {"type": "http", "method": "GET", "path": "/login/", "root_path": "", "query_string": raw_query}
    assert _slash_redirect_target(app.router, scope) == f"/login?{expected}"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_slash_redirect_never_points_at_another_site(prefix):
    with _real_server(prefix) as server:
        for target in ("//evil.example/login/", "//evil.example/", "///evil.example/login/"):
            response = raw_request(server.port, "GET", target)
            location = response.header("location") or ""
            assert not location.startswith("//"), f"{location} for GET {target}"
            assert "://" not in location, f"{location} for GET {target}"


# ---------------------------------------------------------------------------
# The dashboard, its fragments and the page frame
# ---------------------------------------------------------------------------

_OPEN_DBS: list = []
_RELEASE_LINK = "https://github.com/thejuran/triggarr/releases/tag/v99.0.0"


@pytest.fixture(autouse=True)
def _close_dashboard_dbs():
    yield
    while _OPEN_DBS:
        asyncio.run(_OPEN_DBS.pop().close())


async def _open_db(path: Path, searches: int):
    db = await aiosqlite.connect(path)
    await init_db(db, path)
    for number in range(searches):
        await insert_search_entry(db, "Radarr", "missing", f"Test Movie {number}")
    return db


def dashboard_client(
    tmp_path: Path,
    name: str,
    root_path: str,
    *,
    radarr: dict[str, bool | None] | None = None,
    sonarr: dict[str, bool | None] | None = None,
    migrated: bool = False,
    searches: int = 1,
    auth: AuthConfig | None = None,
) -> TestClient:
    """A signed-in client for the production app with the state the dashboard reads.

    ``radarr`` and ``sonarr`` map an instance name to its connection state (True, False or None for
    not yet known). Everything else a dashboard render needs is filled in.
    """
    app = _app(tmp_path, name, auth or _configured_auth())
    state: dict = {"radarr": {}, "sonarr": {}, "lidarr": {}, "search_log": []}
    instances: dict[str, dict[str, InstanceConfig]] = {"radarr": {}, "sonarr": {}, "lidarr": {}}
    for app_name, wanted in (("radarr", radarr or {}), ("sonarr", sonarr or {})):
        for number, (instance, connected) in enumerate(wanted.items()):
            instances[app_name][instance] = InstanceConfig(
                url=f"http://{app_name}:7878", api_key="test-key", enabled=True, id=f"{app_name}-{number}"
            )
            state[app_name][instance] = {
                "last_run": "2026-04-13T14:32:10Z" if connected else None,
                "connected": connected,
                "unreachable_since": None,
                "missing_count": 42 if connected else None,
                "cutoff_count": 7 if connected else None,
                "total_items": 100 if connected else None,
            }
    settings = app.state.settings
    settings.radarr, settings.sonarr, settings.lidarr = instances["radarr"], instances["sonarr"], instances["lidarr"]
    app.state.triggarr_state = state
    db = asyncio.run(_open_db(tmp_path / f"{name}.db", searches))
    _OPEN_DBS.append(db)
    app.state.db = db
    scheduler = MagicMock()
    scheduler.get_job.return_value = MagicMock(next_run_time=None)
    app.state.scheduler = scheduler
    app.state.last_health_check = None
    app.state.last_search_time = {}
    if migrated:
        (Path(app.state.config_path).parent / ".migrated").write_text("")
    client = TestClient(app, follow_redirects=False, root_path=root_path)
    client.cookies.set("triggarr_session", sign_session("admin", _TEST_SESSION_SECRET))
    return client


def no_apps_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    return dashboard_client(tmp_path, name, root_path)


def one_app_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    return dashboard_client(tmp_path, name, root_path, radarr={"Default": True})


def two_instances_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    """Two instances of one app, one with a space in its name, plus one of another app."""
    return dashboard_client(
        tmp_path, name, root_path, radarr={"Default": True, "4K Movies": True}, sonarr={"Default": None}
    )


def disconnected_app_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    return dashboard_client(tmp_path, name, root_path, radarr={"Default": False})


def migration_notice_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    return dashboard_client(tmp_path, name, root_path, radarr={"Default": True}, migrated=True)


def no_activity_dashboard(tmp_path: Path, name: str, root_path: str) -> TestClient:
    return dashboard_client(tmp_path, name, root_path, radarr={"Default": True}, searches=0)


def update_available(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the page frame show the update badge with an external release link."""
    monkeypatch.setitem(routes_module.update_info, "update_available", True)
    monkeypatch.setitem(routes_module.update_info, "latest_version", "99.0.0")
    monkeypatch.setitem(routes_module.update_info, "html_url", _RELEASE_LINK)


def _located(addresses: list[str], path: str) -> bool:
    if path.startswith("https://"):
        return path in addresses
    return any(urlsplit(address).path.endswith(path) for address in addresses)


def _dashboard_states(tmp_path: Path, prefix: str, monkeypatch: pytest.MonkeyPatch):
    """Yield (state, request path, wanted route paths, response) for each state of the dashboard and its fragments."""
    counter = iter(range(1000))

    def fresh(factory):
        return factory(tmp_path, f"d{next(counter)}", prefix)

    card = "/partials/app-card/radarr/Default"
    actions = ["/api/search-now/radarr/Default", "/api/refresh-counts/radarr/Default"]
    frame = ["/", "/history", "/settings", "/logout", "/partials/connection-pill", "/changelog"]
    frame.append("/static/css/output.css")

    def get(state, factory, path, wanted):
        return state, path, wanted, fresh(factory).get(path)

    yield get("dashboard with no apps", no_apps_dashboard, "/", ["/settings", *frame])
    yield get(
        "dashboard with one app",
        one_app_dashboard,
        "/",
        [
            card,
            *actions,
            "/partials/stats-row",
            "/partials/health-summary",
            "/partials/activity-rail",
            "/partials/log-viewer",
            *frame,
        ],
    )
    yield get(
        "dashboard with several instances",
        two_instances_dashboard,
        "/",
        [card, "/partials/app-card/radarr/4K Movies", "/api/search-now/radarr/4K Movies", "/partials/stats-row"],
    )
    yield get("dashboard with a disconnected app", disconnected_app_dashboard, "/", [card, actions[0]])
    yield get("dashboard with the migration notice", migration_notice_dashboard, "/", ["/api/dismiss-migration"])
    yield get("app card, connected", one_app_dashboard, card, [card, *actions])
    yield get("app card, disconnected", disconnected_app_dashboard, card, [card, actions[0]])
    yield get("app card, instance with a space", two_instances_dashboard, "/partials/app-card/radarr/4K%20Movies", [
        "/partials/app-card/radarr/4K Movies",
        "/api/search-now/radarr/4K Movies",
        "/api/refresh-counts/radarr/4K Movies",
    ])
    yield get("log viewer, no level", one_app_dashboard, "/partials/log-viewer", ["/partials/log-viewer"])
    yield get(
        "log viewer, level selected", one_app_dashboard, "/partials/log-viewer?level=error", ["/partials/log-viewer"]
    )
    yield get("activity rail with an entry", one_app_dashboard, "/partials/activity-rail", ["/history"])
    yield get("activity rail without an entry", no_activity_dashboard, "/partials/activity-rail", ["/history"])
    yield get("stats row, no instance", two_instances_dashboard, "/partials/stats-row", ["/partials/stats-row"])
    yield get(
        "stats row, instance selected",
        two_instances_dashboard,
        "/partials/stats-row?instance=radarr/Default",
        ["/partials/stats-row"],
    )
    yield get("health summary", one_app_dashboard, "/partials/health-summary", ["/partials/health-summary"])
    yield get("connection indicator", one_app_dashboard, "/partials/connection-pill", ["/partials/connection-pill"])
    update_available(monkeypatch)
    yield get("dashboard with an update available", one_app_dashboard, "/", [*frame, _RELEASE_LINK])


def _log_level_address(html: str) -> list[str]:
    return [value for value in collect_addresses(html) if "level=" in value]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_dashboard_states_render(tmp_path, prefix, monkeypatch):
    missing: list[str] = []
    for state, path, wanted, response in _dashboard_states(tmp_path, prefix, monkeypatch):
        assert response.status_code == 200, f"{state}: GET {path} answered {response.status_code}"
        addresses = collect_addresses(response.text)
        missing.extend(f"{want} on the {state}" for want in wanted if not _located(addresses, want))
    assert not missing, "state did not show its address: " + "; ".join(missing)


@pytest.mark.parametrize("prefix", PREFIXES)
def test_dashboard_log_level_state_carries_the_level(tmp_path, prefix):
    response = one_app_dashboard(tmp_path, "level", prefix).get("/partials/log-viewer?level=error")
    assert response.status_code == 200
    assert any(value.endswith("/partials/log-viewer?level=ERROR") for value in _log_level_address(response.text)), (
        "log viewer with a level selected did not carry the level in its refresh address"
    )


@pytest.mark.parametrize("latest", [False, True])
@pytest.mark.parametrize("prefix", PREFIXES)
def test_changelog_fragment_has_content_and_no_bad_address(tmp_path, prefix, latest):
    client = one_app_dashboard(tmp_path, "changelog", prefix)
    response = client.get("/changelog?latest=true" if latest else "/changelog")
    assert response.status_code == 200, f"changelog answered {response.status_code}"
    assert re.search(r"<h[1-3][^>]*>\s*\[?v?\d+\.\d+", response.text), "changelog shows no version heading"
    versions = re.findall(r"<h2[^>]*>", response.text)
    if latest:
        assert len(versions) <= 1, "changelog with latest=true shows more than one section"
    assert address_problems(response.text, prefix) == [], "changelog carries an address that leaves the page's origin"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_dismissing_the_migration_notice_answers_empty_and_removes_it(tmp_path, prefix):
    client = migration_notice_dashboard(tmp_path, "dismiss", prefix)
    marker = Path(client.app.state.config_path).parent / ".migrated"
    assert marker.exists()
    assert "/api/dismiss-migration" in "".join(collect_addresses(client.get("/").text)), "notice not shown first"
    refused = client.delete("/api/dismiss-migration")
    assert refused.status_code == 403, f"dismissing without the htmx header answered {refused.status_code}"
    assert marker.exists(), "a refused dismissal removed the notice marker"
    answer = client.delete("/api/dismiss-migration", headers={"HX-Request": "true"})
    assert answer.status_code == 200
    assert answer.text == "", "dismissing answered with a body instead of an empty one"
    assert not marker.exists(), "dismissing left the notice marker behind"
    assert "/api/dismiss-migration" not in "".join(collect_addresses(client.get("/").text)), "notice still shown"


_NAV_ENTRY = re.compile(r'<a href="[^"]*"\s+class="[^"]*font-semibold[^"]*">.*?<span>(\w+)</span>', re.DOTALL)


def _active_nav_entries(html: str) -> list[str]:
    nav = html[html.index("<nav") : html.index("</nav>")]
    return _NAV_ENTRY.findall(nav)


@pytest.mark.parametrize("path", ["/", "/history", "/settings"])
@pytest.mark.parametrize("prefix", PREFIXES)
def test_nav_highlight_is_the_same_with_and_without_a_sub_path(tmp_path, prefix, path):
    client = one_app_dashboard(tmp_path, "nav", prefix)
    # A real server prepends the root path to the request path it hands the application.
    response = client.get(prefix + path)
    assert response.status_code == 200, f"GET {prefix}{path} answered {response.status_code}"
    expected = {"/": "Dashboard", "/history": "History", "/settings": "Settings"}[path]
    assert _active_nav_entries(response.text) == [expected], f"active navigation entry on {path}"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_dashboard_addresses_stay_on_the_page_origin(tmp_path, prefix, monkeypatch):
    problems: list[str] = []
    for state, path, _wanted, response in _dashboard_states(tmp_path, prefix, monkeypatch):
        assert response.status_code == 200, f"{state}: GET {path} answered {response.status_code}"
        problems.extend(f"{problem} on the {state}" for problem in address_problems(response.text, prefix))
    assert not problems, "; ".join(dict.fromkeys(problems))


_DASHBOARD_TEMPLATES = (
    "base.html",
    "dashboard.html",
    "partials/activity_rail.html",
    "partials/app_card.html",
    "partials/connection_pill.html",
    "partials/health_summary.html",
    "partials/log_viewer.html",
    "partials/migration_banner.html",
    "partials/stats_row.html",
)


def test_m20_dashboard_templates_no_longer_call_url_for():
    offenders = []
    for name in _DASHBOARD_TEMPLATES:
        lines = (REPO / "triggarr" / "templates" / name).read_text().splitlines()
        offenders.extend(f"{name}:{number}" for number, line in enumerate(lines, start=1) if "url_for(" in line)
    assert not offenders, "url_for still called at " + ", ".join(offenders)


# ---------------------------------------------------------------------------
# Settings, History and the password form
# ---------------------------------------------------------------------------

_NEW_PASSWORD = "a-brand-new-password"


def _count_addresses(addresses: list[str], want: str) -> int:
    """How many collected addresses are the path ``want``, or start with it when ``want`` carries a query.

    Only the path and query of an address are compared, so this finds an address whatever scheme and host it
    is written with; whether it may be written that way is the address check's question.
    """
    addresses = [urlsplit(unescape(a))._replace(scheme="", netloc="").geturl() for a in addresses]
    if "?" in want:
        return sum(1 for address in addresses if address.startswith(want))
    return sum(1 for address in addresses if address.split("?", 1)[0] == want)


def settings_client(
    tmp_path: Path, name: str, root_path: str, *, auth: AuthConfig | None = None, **instances: dict[str, bool | None]
) -> TestClient:
    """A signed-in client for the Settings page; ``radarr=`` and ``sonarr=`` name the instances it shows."""
    return dashboard_client(tmp_path, name, root_path, searches=0, auth=auth, **instances)


async def _add_history(db, instance_ids: list[str]) -> None:
    for number, instance in enumerate(instance_ids):
        await insert_search_entry(db, "Radarr", "missing", f"Test Movie {number}", instance_id=instance)


def history_client(tmp_path: Path, name: str, root_path: str, instance_ids: list[str]) -> TestClient:
    """A signed-in client whose history holds one entry per item of ``instance_ids`` (the entry's instance)."""
    client = dashboard_client(tmp_path, name, root_path, radarr={"Default": True}, searches=0)
    asyncio.run(_add_history(client.app.state.db, instance_ids))
    return client


_SETTINGS_TWO_INSTANCES = {"radarr": {"Default": True, "4K Movies": True}, "sonarr": {"Default": None}}


def _settings_states(tmp_path: Path, prefix: str):
    """Yield (state, response, wanted, marker): each state of Settings and of the password form."""
    counter = iter(range(1000))
    p = prefix
    frame = [f"{p}/settings", f"{p}/settings/security", f"{p}/settings/password", f"{p}/api/instance/add"]
    frame.append(f"{p}/settings/api-key/regenerate")

    def fresh(**kw):
        return settings_client(tmp_path, f"st{next(counter)}", prefix, **kw)

    yield "settings with no instance", fresh().get("/settings"), frame, "No instances configured"
    two = [
        f"{p}/api/instance/remove/radarr/Default",
        f"{p}/api/instance/remove/radarr/4K Movies",
        f"{p}/api/instance/remove/sonarr/Default",
        (f"{p}/api/tags/radarr/Default", 2),
        (f"{p}/api/tags/radarr/4K Movies", 2),
        (f"{p}/api/tags/sonarr/Default", 2),
    ]
    several = fresh(**_SETTINGS_TWO_INSTANCES).get("/settings")
    yield "settings with several instances", several, [*frame, *two], "4K Movies"
    yield "settings after a save refused as stale", fresh(radarr={"Default": True}).get("/settings?stale=1"), [
        *frame,
        f"{p}/api/instance/remove/radarr/Default",
    ], "An instance was added or removed since that page was loaded"
    yield "settings after a save refused as invalid", fresh(radarr={"Default": True}).get(
        "/settings?rejected=1"
    ), frame, "A submitted value was rejected"
    off = fresh(auth=_configured_auth(method="Disabled"))
    yield "settings with sign-in turned off", off.get("/settings"), frame, "Authentication is disabled"
    yield "settings with sign-in by form", fresh().get("/settings"), frame, "Authentication Method"
    password = [f"{p}/settings/password"]
    yield "password form, fields missing", fresh().post("/settings/password", data={}), password, (
        "Current password is required"
    )
    yield "password form, passwords differ", fresh().post(
        "/settings/password",
        data={"current_password": "x", "new_password": "a", "confirm_password": "b"},
    ), password, "Passwords do not match"
    yield "password form, wrong current password", fresh().post(
        "/settings/password",
        data={"current_password": "wrong", "new_password": _NEW_PASSWORD, "confirm_password": _NEW_PASSWORD},
    ), password, "Current password is incorrect"
    yield "password form, password changed", fresh().post(
        "/settings/password",
        data={"current_password": _TEST_PASSWORD, "new_password": _NEW_PASSWORD, "confirm_password": _NEW_PASSWORD},
    ), password, "Password updated"


def _history_states(tmp_path: Path, prefix: str):
    """Yield (state, response, wanted, marker): each state of the History page and of its results fragment."""
    counter = iter(range(1000))
    p = prefix
    results = f"{p}/partials/history-results"

    def fresh(rows):
        return history_client(tmp_path, f"h{next(counter)}", prefix, rows)

    empty = "No search history yet"
    filters = [f"{results}?page=1&app=Radarr&queue=&outcome=&instance=&search=", results]
    yield "history page with no entries", fresh([]).get("/history"), filters, empty
    yield "history fragment with no entries", fresh([]).get("/partials/history-results"), filters, empty
    yield "history page with entries", fresh(["Default"] * 3).get("/history"), filters, "Test Movie 0"
    several = ["Default", "Default", "4K Movies", "4K Movies"]
    both = [
        f"{results}?page=1&app=&queue=&outcome=&instance=Default&search=",
        f"{results}?page=1&app=&queue=&outcome=&instance=4K%20Movies&search=",
    ]
    yield "history page with several instances", fresh(several).get("/history"), [*filters, *both], "Instance:"
    yield "history fragment with several instances", fresh(several).get("/partials/history-results"), [
        *filters,
        *both,
    ], "Instance:"
    active = "app=Radarr&queue=missing&outcome=searched&instance=Default&search=Movie"
    yield "history fragment with every filter on", fresh(several).get(f"/partials/history-results?{active}"), [
        f"{results}?page=1&app=&queue=missing&outcome=searched&instance=Default&search=Movie",
        f"{results}?page=1&app=Radarr&queue=&outcome=searched&instance=Default&search=Movie",
        f"{results}?page=1&app=Radarr&queue=missing&outcome=&instance=Default&search=Movie",
        f"{results}?page=1&app=Radarr&queue=missing&outcome=searched&instance=&search=Movie",
        results,
    ], "Showing 1-2 of 2 results"
    many = ["Default"] * 101
    yield "history page, first of several pages", fresh(many).get("/history"), [
        *filters,
        (f"{results}?page=2&app=&queue=&outcome=&instance=&search=", 2),
    ], "Showing 1-50 of 101 results"
    yield "history fragment, middle page of several", fresh(many).get("/partials/history-results?page=2"), [
        *filters,
        (f"{results}?page=1&app=&queue=&outcome=&instance=&search=", 2),
        (f"{results}?page=3&app=&queue=&outcome=&instance=&search=", 2),
    ], "Showing 51-100 of 101 results"


@pytest.mark.parametrize("states", [_settings_states, _history_states], ids=["settings", "history"])
@pytest.mark.parametrize("prefix", PREFIXES)
def test_settings_and_history_states_render_their_own_addresses(tmp_path, prefix, states):
    missing: list[str] = []
    for state, response, wanted, marker in states(tmp_path, prefix):
        assert response.status_code == 200, f"{state}: answered {response.status_code}"
        assert marker in response.text, f"{marker!r} not shown: the {state} did not render"
        addresses = collect_addresses(response.text)
        for want in wanted:
            address, count = (want, None) if isinstance(want, str) else want
            found = _count_addresses(addresses, address)
            if (count is None and not found) or (count is not None and found != count):
                missing.append(f"{address} found {found} times on the {state}")
    assert not missing, "state did not show its address: " + "; ".join(missing)


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_settings_and_history_addresses_stay_on_the_page_origin(tmp_path, prefix):
    problems: list[str] = []
    for states in (_settings_states, _history_states):
        for state, response, _wanted, _marker in states(tmp_path, prefix):
            assert response.status_code == 200, f"{state}: answered {response.status_code}"
            problems.extend(f"{problem} on the {state}" for problem in address_problems(response.text, prefix))
    assert not problems, "; ".join(dict.fromkeys(problems))


# ---------------------------------------------------------------------------
# Every GET route, from the route table
# ---------------------------------------------------------------------------

_DOCS_EXTERNAL = ("https://cdn.jsdelivr.net/", "https://fastapi.tiangolo.com/", "https://fonts.googleapis.com/")
_VERSION_HEADING = r"<h[1-3][^>]*>\s*\[?v?\d+\.\d+"


@dataclass(frozen=True)
class Probe:
    """One request to a route and what its answer must show.

    ``kind`` 1: HTML that carries addresses; ``wanted`` is a path that must be among them.
    ``kind`` 2: HTML that carries none; ``wanted`` is a pattern its content must match.
    ``kind`` 3: a redirect; ``wanted`` is the path (without root path) of its Location.
    ``kind`` 4: generated documentation, judged by its own test.
    """

    kind: int
    who: str
    path: str
    wanted: str | None = None

    @property
    def label(self) -> str:
        return f"GET {self.path} ({self.who})"


_PROBES: dict[str, list[Probe]] = {
    "/": [Probe(1, "rich", "/", "/settings")],
    "/history": [Probe(1, "rich", "/history", "/partials/history-results")],
    "/settings": [Probe(1, "rich", "/settings", "/settings/password")],
    "/partials/history-results": [Probe(1, "rich", "/partials/history-results", "/partials/history-results")],
    "/partials/app-card/{app_name}/{instance_name}": [
        Probe(1, "rich", "/partials/app-card/radarr/Default", "/api/search-now/radarr/Default")
    ],
    "/partials/activity-rail": [Probe(1, "rich", "/partials/activity-rail", "/history")],
    "/partials/health-summary": [Probe(1, "rich", "/partials/health-summary", "/partials/health-summary")],
    "/partials/connection-pill": [Probe(1, "rich", "/partials/connection-pill", "/partials/connection-pill")],
    "/partials/stats-row": [Probe(1, "rich", "/partials/stats-row", "/partials/stats-row")],
    "/partials/log-viewer": [Probe(1, "rich", "/partials/log-viewer", "/partials/log-viewer")],
    "/login": [Probe(1, "signed_out", "/login", "/login"), Probe(3, "rich", "/login", "/")],
    "/reset/request": [Probe(1, "signed_out", "/reset/request", "/reset/request")],
    "/reset/confirm": [Probe(1, "signed_out", "/reset/confirm", "/reset/confirm")],
    "/setup": [Probe(1, "needs_setup", "/setup", "/setup"), Probe(3, "signed_out", "/setup", "/login?setup=done")],
    "/changelog": [Probe(2, "rich", "/changelog", _VERSION_HEADING)],
    "/api/tags/{app_name}/{instance_name}": [
        Probe(2, "rich", "/api/tags/radarr/Default", r'<option value="wanted">.*<option value="upgrade">')
    ],
    "/docs": [Probe(4, "rich", "/docs")],
    "/docs/oauth2-redirect": [Probe(4, "rich", "/docs/oauth2-redirect")],
    "/redoc": [Probe(4, "rich", "/redoc")],
    "/openapi.json": [Probe(4, "rich", "/openapi.json")],
}

# Kind 5: not HTML pages and not documentation. Each is skipped for the reason given, not by omission.
_SKIPPED_GET: dict[str, str] = {
    "/health": "JSON liveness answer for probes, not an HTML page",
    "/static": "mount of static files (CSS, scripts, images), not pages",
}


@dataclass(frozen=True)
class _Found:
    path: str
    name: str
    is_get: bool


def walk_routes(routes, prefix: str = "") -> list[_Found]:
    """Every route the application serves, nested routers included, from the route table itself."""
    found: list[_Found] = []
    for route in routes:
        if hasattr(route, "original_router"):
            nested = prefix + getattr(route.include_context, "prefix", "")
            found.extend(walk_routes(route.original_router.routes, nested))
        elif isinstance(route, Mount):
            found.append(_Found(prefix + route.path, route.name or "", True))
        else:
            methods = getattr(route, "methods", None) or set()
            found.append(_Found(prefix + route.path, getattr(route, "name", ""), "GET" in methods))
    return found


def classify_routes(app: FastAPI) -> dict[str, list[Probe]]:
    """Put every GET route into a kind; a route that fits none fails by name."""
    walked = walk_routes(app.routes)
    unknown = sorted({r.path for r in walked if r.is_get and r.path not in _PROBES and r.path not in _SKIPPED_GET})
    assert not unknown, "GET route not classified for the address test: " + ", ".join(unknown)
    return {r.path: _PROBES[r.path] for r in walked if r.is_get and r.path in _PROBES}


_MUST_FIND = frozenset(_PROBES) | frozenset(_SKIPPED_GET)
_PARTIAL_NAMES = frozenset(
    {
        "partial_history_results",
        "partial_app_card",
        "partial_activity_rail",
        "partial_health_summary",
        "partial_connection_pill",
        "partial_stats_row",
        "partial_log_viewer",
    }
)


class World:
    """The clients one run of the every-page test uses, each built once."""

    def __init__(self, tmp_path: Path, prefix: str) -> None:
        self.tmp_path = tmp_path
        self.prefix = prefix
        self._clients: dict[str, TestClient] = {}

    def client(self, who: str) -> TestClient:
        if who not in self._clients:
            if who == "rich":
                self._clients[who] = self._rich()
            elif who == "signed_out":
                self._clients[who] = configured_client(self.tmp_path, "world-out", self.prefix)
            else:
                self._clients[who] = needs_setup_client(self.tmp_path, "world-setup", self.prefix)
        return self._clients[who]

    def _rich(self) -> TestClient:
        """Signed in, two instances of one app, history rows, the migration notice and a tag lookup."""
        client = dashboard_client(
            self.tmp_path,
            "world-rich",
            self.prefix,
            radarr={"Default": True, "4K Movies": True},
            sonarr={"Default": None},
            migrated=True,
            searches=0,
        )
        asyncio.run(_add_history(client.app.state.db, ["Default", "4K Movies", "Default"]))
        arr = MagicMock()
        arr.get_tags = AsyncMock(return_value=[Tag(id=1, label="wanted"), Tag(id=2, label="upgrade")])
        client.app.state.radarr_clients = {"Default": arr}
        return client


def judge_probe(probe: Probe, response, prefix: str) -> list[str]:
    """Everything wrong with one answer; every address the answer carries is judged, whatever the kind."""
    label = probe.label
    if probe.kind == 3:
        if response.status_code not in (302, 303, 307):
            return [f"status {response.status_code} on {label}, expected a redirect"]
        location = response.headers.get("location")
        expected = prefix + (probe.wanted or "")
        return [] if location == expected else [f"{location} on {label} (expected {expected})"]
    if response.status_code != 200:
        return [f"status {response.status_code} on {label}"]
    problems = [f"{problem} on {label}" for problem in address_problems(response.text, prefix)]
    if probe.kind == 1:
        if not _count_addresses(collect_addresses(response.text), prefix + (probe.wanted or "")):
            problems.append(f"{prefix}{probe.wanted} missing on {label}")
    elif probe.kind == 2 and not re.search(probe.wanted or "", response.text, re.DOTALL):
        problems.append(f"{probe.wanted!r} not in the content of {label}")
    return problems


def run_probes(world: World, probes: list[Probe]) -> list[str]:
    problems: list[str] = []
    for probe in probes:
        problems.extend(judge_probe(probe, world.client(probe.who).get(probe.path), world.prefix))
    return problems


def _signed_out_pages() -> list[Probe]:
    return [p for probes in _PROBES.values() for p in probes if p.kind == 1 and p.who != "rich"]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_m20_every_page_address_stays_on_the_page_origin(tmp_path, prefix):
    world = World(tmp_path, prefix)
    app = world.client("rich").app
    walked = {r.path: r for r in walk_routes(app.routes) if r.is_get}
    absent = sorted(_MUST_FIND - set(walked))
    assert not absent, "the walk did not find: " + ", ".join(absent)
    assert {r.name for r in walked.values() if r.name.startswith("partial_")} == _PARTIAL_NAMES
    classified = classify_routes(app)
    probes = [p for route_probes in classified.values() for p in route_probes]
    assert sum(1 for p in probes if p.kind == 4) == 4, "the four documentation routes were not all classified"
    problems = run_probes(world, [p for p in probes if p.kind != 4])
    assert not problems, "; ".join(dict.fromkeys(problems))


@pytest.mark.parametrize("prefix", PREFIXES)
def test_framework_docs_pages_keep_internal_addresses_on_the_page_origin(tmp_path, prefix):
    client = signed_in_client(tmp_path, "docs", prefix)
    schema = f"{prefix}/openapi.json"
    for path, pattern in (("/docs", r"url:\s*'([^']*)'"), ("/redoc", r'spec-url="([^"]*)"')):
        response = client.get(path)
        assert response.status_code == 200, f"{path} answered {response.status_code}"
        assert re.findall(pattern, response.text) == [schema], f"schema address on {path}"
        assert address_problems(response.text, prefix, _DOCS_EXTERNAL) == [], f"address on {path}"
        external = {a for a in collect_addresses(response.text) if "://" in a}
        assert external, f"{path} no longer loads anything external; the allow-list may be stale"
        assert all(a.startswith(_DOCS_EXTERNAL) for a in external), f"external address on {path}"
    redirect = client.get("/docs/oauth2-redirect")
    assert redirect.status_code == 200, f"/docs/oauth2-redirect answered {redirect.status_code}"
    assert collect_addresses(redirect.text) == [], "/docs/oauth2-redirect carries an address"
    spec = client.get("/openapi.json")
    assert spec.status_code == 200, f"/openapi.json answered {spec.status_code}"
    assert all(s["url"] == prefix for s in spec.json().get("servers", [])), "schema server address"


@pytest.mark.parametrize("prefix", PREFIXES)
def test_documentation_allow_list_does_not_apply_to_other_pages(prefix):
    page = _clean_page(prefix) + '<script src="https://cdn.jsdelivr.net/npm/x.js"></script>'
    problems = address_problems(page, prefix)
    assert [p.split(" ")[0] for p in problems] == ["https://cdn.jsdelivr.net/npm/x.js"]
    assert address_problems(page, prefix, _DOCS_EXTERNAL) == []


def _replace_app_path(monkeypatch, route_name: str, change) -> None:
    real = routes_module.templates.env.globals["app_path"]

    def replacement(request, name, /, **path_params):
        path = real(request, name, **path_params)
        return change(path) if name == route_name else path

    monkeypatch.setitem(routes_module.templates.env.globals, "app_path", replacement)


def test_every_page_check_catches_an_absolute_address(tmp_path, monkeypatch):
    world = World(tmp_path, "")
    assert run_probes(world, _signed_out_pages()) == []
    _replace_app_path(monkeypatch, "login_post", lambda path: "http://testserver" + path)
    problems = run_probes(world, _signed_out_pages())
    assert any(p.startswith("http://testserver/login ") and "/login (signed_out)" in p for p in problems), problems


def test_every_page_check_catches_a_dropped_prefix(tmp_path, monkeypatch):
    world = World(tmp_path, "/triggarr")
    assert run_probes(world, _signed_out_pages()) == []
    _replace_app_path(monkeypatch, "login_post", lambda path: path.removeprefix("/triggarr"))
    problems = run_probes(world, _signed_out_pages())
    assert any(p.startswith("/login ") and "/login (signed_out)" in p for p in problems), problems


def test_every_page_check_rejects_an_unclassified_route(tmp_path):
    app = World(tmp_path, "").client("signed_out").app
    assert classify_routes(app)
    app.get("/brand-new-page")(lambda: "new")
    with pytest.raises(AssertionError, match="/brand-new-page"):
        classify_routes(app)


# ---------------------------------------------------------------------------
# No call to the framework's absolute-address builder is left
# ---------------------------------------------------------------------------


def _comment_free(path: Path) -> list[tuple[int, str]]:
    lines = path.read_text().splitlines()
    if path.suffix == ".py":
        return [(n, line) for n, line in enumerate(lines, start=1) if not line.lstrip().startswith("#")]
    return list(enumerate(lines, start=1))


def test_m20_templates_and_handlers_no_longer_call_url_for():
    sources = [p for p in (REPO / "triggarr" / "templates").rglob("*") if p.is_file()]
    sources += [p for p in (REPO / "triggarr" / "web").rglob("*.py") if p.name != "urls.py"]
    offenders = [
        f"{path.relative_to(REPO / 'triggarr')}:{number}"
        for path in sources
        for number, line in _comment_free(path)
        if "url_for(" in line or "request.base_url" in line
    ]
    assert not offenders, "url_for or request.base_url still used at " + ", ".join(offenders)
