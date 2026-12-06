"""No-Docker regression tests for items reproduced by the Phase 95 compatibility matrix.

M20: behind an HTTPS proxy that is not listed in TRUSTED_PROXY_IPS the application believes the
connection is plain http, so every address it wrote into a page or a redirect started with
``http://``. Every in-app address must be a path on the page's own origin, under the deployment
root path, whatever scheme or host the server believes it has.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import aiosqlite
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.realserver import RealServer, build_production_app, raw_request
from tests.test_auth_routes import _TEST_PASSWORD, _TEST_SESSION_SECRET, _configured_auth, auth_state
from triggarr.auth import sign_session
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


def address_problems(html: str, prefix: str) -> list[str]:
    """Collected values that are not paths on the page's own origin under ``prefix``."""
    problems = []
    for value in collect_addresses(html):
        if value in _ALLOWED_EXACT or value.startswith(_ALLOWED_PREFIXES):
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
) -> TestClient:
    """A signed-in client for the production app with the state the dashboard reads.

    ``radarr`` and ``sonarr`` map an instance name to its connection state (True, False or None for
    not yet known). Everything else a dashboard render needs is filled in.
    """
    app = _app(tmp_path, name, _configured_auth())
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


@pytest.mark.xfail(
    strict=True,
    reason="REPRODUCED M20: the dashboard, its fragments and the page frame write http:// addresses",
)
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


@pytest.mark.xfail(
    strict=True,
    reason="REPRODUCED M20: the dashboard templates still build addresses with request.url_for",
)
def test_m20_dashboard_templates_no_longer_call_url_for():
    offenders = []
    for name in _DASHBOARD_TEMPLATES:
        lines = (REPO / "triggarr" / "templates" / name).read_text().splitlines()
        offenders.extend(f"{name}:{number}" for number, line in enumerate(lines, start=1) if "url_for(" in line)
    assert not offenders, "url_for still called at " + ", ".join(offenders)
