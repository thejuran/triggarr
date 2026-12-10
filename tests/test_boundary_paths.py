"""Which paths skip sign-in: the pinned public-route list and exempt-path matching.

The public set is computed from the whole route table of the production-equivalent app
(app-level routes, mounts and router routes), replayed as stubs behind the real
AuthMiddleware so no real handler runs. A new public route or mount must be added to
PUBLIC_ROUTES deliberately.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Mount, Route

from tests.test_auth_hashing_async import _production_stack_app
from tests.test_auth_middleware import _configured_auth
from triggarr.models.config import AuthConfig
from triggarr.web.middleware import AuthMiddleware
from triggarr.web.routes import router

Entry = tuple[str, str]

PUBLIC_ROUTES = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/login"),
        ("POST", "/login"),
        ("GET", "/setup"),
        ("POST", "/setup"),
        ("GET", "/reset/request"),
        ("GET", "/reset/confirm"),
        ("POST", "/reset/request"),
        ("POST", "/reset/confirm"),
        ("MOUNT", "/static"),
    }
)

_IGNORED_METHODS = {"HEAD", "OPTIONS"}


def _walk(routes, prefix: str, entries: set[Entry]) -> None:
    for route in routes:
        if hasattr(route, "original_router") and hasattr(route, "include_context"):
            # Newer FastAPI keeps an included router as one entry holding the router and its prefix.
            _walk(route.original_router.routes, prefix + route.include_context.prefix, entries)
        elif isinstance(route, Mount):
            entries.add(("MOUNT", prefix + route.path))
        elif isinstance(route, Route):
            for method in route.methods or ():
                if method not in _IGNORED_METHODS:
                    entries.add((method, prefix + route.path))
        else:
            raise AssertionError(f"unclassified route type {type(route).__name__}: {route!r}")


def inventory(app) -> frozenset[Entry]:
    """Every (method, path) and mount of the app's whole route table, included routers flattened."""
    entries: set[Entry] = set()
    _walk(app.routes, "", entries)
    return frozenset(entries)


async def _stub(request):
    return Response(status_code=204)


def _shadow_app(entries: frozenset[Entry]) -> Starlette:
    routes: list[Route] = []
    for method, path in sorted(entries):
        concrete = re.sub(r"\{[^}]*\}", "x", path)
        if method == "MOUNT":
            routes.append(Route(concrete, _stub, methods=["GET"]))
            routes.append(Route(concrete + "/{rest:path}", _stub, methods=["GET"]))
        else:
            routes.append(Route(concrete, _stub, methods=[method]))
    app = Starlette(routes=routes)
    app.add_middleware(AuthMiddleware)
    settings = MagicMock()
    settings.auth = _configured_auth()
    app.state.settings = settings
    return app


def _classify(app) -> tuple[frozenset[Entry], frozenset[Entry]]:
    entries = inventory(app)
    client = TestClient(_shadow_app(entries))
    public: set[Entry] = set()
    protected: set[Entry] = set()
    for method, path in sorted(entries):
        concrete = re.sub(r"\{[^}]*\}", "x", path)
        response = client.get(concrete + "/probe.txt") if method == "MOUNT" else client.request(method, concrete)
        if response.status_code == 204:
            public.add((method, path))
        elif response.status_code == 401:
            protected.add((method, path))
        else:
            pytest.fail(f"{method} {path} -> unexpected status {response.status_code}")
    return frozenset(public), frozenset(protected)


def compute_public(app) -> frozenset[Entry]:
    return _classify(app)[0]


async def _asgi_stub(scope, receive, send):  # pragma: no cover - never called
    raise AssertionError("stub ASGI app must not run")


_NEW_PUBLIC_MESSAGE = (
    "The set of routes reachable without signing in changed. A new public route or mount needs a "
    "deliberate edit to PUBLIC_ROUTES (and a security review)."
)


def test_public_routes_are_pinned():
    assert compute_public(_production_stack_app()) == PUBLIC_ROUTES, _NEW_PUBLIC_MESSAGE


def test_public_routes_constant_has_ten_entries():
    assert len(PUBLIC_ROUTES) == 10


def test_inventory_is_whole_route_table():
    entries = inventory(_production_stack_app())
    router_entries = {
        (m, r.path) for r in router.routes for m in (r.methods or ()) if m not in _IGNORED_METHODS
    }
    assert router_entries <= entries
    assert ("MOUNT", "/static") in entries
    assert ("GET", "/openapi.json") in entries
    assert ("GET", "/docs") in entries
    assert ("GET", "/openapi.json") not in router_entries
    assert ("GET", "/docs") not in router_entries


def test_protected_entries():
    public, protected = _classify(_production_stack_app())
    assert protected
    assert public.isdisjoint(protected)
    for entry in [
        ("GET", "/"),
        ("GET", "/settings"),
        ("POST", "/logout"),
        ("GET", "/openapi.json"),
        ("GET", "/docs"),
        ("GET", "/redoc"),
    ]:
        assert entry in protected, entry


def test_main_registers_only_what_the_inventory_app_registers():
    # __main__ builds the app with triggarr.web.app.build_app, which the inventory app also uses; the
    # registrations live in triggarr/web/app.py, and __main__ itself registers nothing.
    root = Path(__file__).resolve().parent.parent / "triggarr"

    def _code(path: Path) -> str:
        return "\n".join(ln for ln in path.read_text().splitlines() if not ln.strip().startswith("#"))

    main_code = _code(root / "__main__.py")
    code = _code(root / "web" / "app.py")
    note = "A route or mount registered in the app factory must also be registered in the inventory app this test uses."
    assert "build_app(" in main_code, note
    for registration in ("FastAPI(", "app.mount(", "app.include_router("):
        assert registration not in main_code, f"{registration} {note}"
    assert code.count("FastAPI(") == 1, note
    assert code.count("app.mount(") == 1, note
    assert re.search(r'app\.mount\(\s*"/static"', code), note
    assert code.count("app.include_router(") == 1, note
    assert re.search(r"app\.include_router\(\s*router", code), note
    for forbidden in (
        "app.add_api_route(",
        "app.add_route(",
        "app.add_websocket_route(",
        "app.websocket(",
        "app.get(",
        "app.post(",
        "@app.",
    ):
        assert forbidden not in code and forbidden not in main_code, f"{forbidden} {note}"


def test_negative_control_new_public_app_level_route():
    app = _production_stack_app()

    async def extra():
        return {"ok": True}

    app.add_api_route("/health/extra", extra, methods=["GET"])
    assert compute_public(app) != PUBLIC_ROUTES
    assert compute_public(app) - PUBLIC_ROUTES == {("GET", "/health/extra")}
    assert PUBLIC_ROUTES - compute_public(app) == frozenset()


def test_negative_control_new_public_mount():
    app = _production_stack_app()
    app.mount("/login/assets", _asgi_stub)
    assert compute_public(app) != PUBLIC_ROUTES
    assert compute_public(app) - PUBLIC_ROUTES == {("MOUNT", "/login/assets")}


def test_negative_control_new_protected_route_leaves_public_set_unchanged():
    app = _production_stack_app()

    async def extra():
        return {"ok": True}

    app.add_api_route("/new-protected", extra, methods=["GET"])
    public, protected = _classify(app)
    assert public == PUBLIC_ROUTES
    assert ("GET", "/new-protected") in protected


# ---------------------------------------------------------------------------
# Exempt-path matching probes (rows R2a, R2b)
# ---------------------------------------------------------------------------


def _catch_all_client(
    seen: list[str] | None = None, *, root_path: str = "", needs_setup: bool = False
) -> TestClient:
    async def handler(request):
        if seen is not None:
            seen.append(request.scope["path"])
        return Response(status_code=204)

    app = Starlette(routes=[Route("/{full_path:path}", handler, methods=["GET", "POST"])])
    app.add_middleware(AuthMiddleware)
    settings = MagicMock()
    settings.auth = AuthConfig() if needs_setup else _configured_auth()
    app.state.settings = settings
    return TestClient(app, follow_redirects=False, root_path=root_path)


@pytest.mark.parametrize(
    "path",
    [
        "/loginx",
        "/login-admin",
        "/healthz",
        "/setup-x",
        "/staticx",
        "/resetx",
        "/settings",
        "/",
    ],
)
def test_look_alike_paths_are_gated(path):
    assert _catch_all_client().get(path).status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        "/login",
        "/login/",
        "/health",
        "/setup",
        "/static",
        "/static/css/output.css",
        "/reset",
        "/reset/",
        "/reset/request",
        "/reset/confirm",
    ],
)
def test_exempt_paths_stay_public(path):
    assert _catch_all_client().get(path).status_code == 204


@pytest.mark.parametrize(
    "path",
    ["/login/../settings", "/static/../settings", "//login", "/%6Cogin", "/login%2F..%2Fsettings"],
)
def test_path_probe_in_process_never_reaches_settings(path):
    """In-process probe of an exempt-path trick.

    The in-process client normalizes some of these before the app sees them; the authoritative
    evidence is the raw-socket test in tests/test_boundary_realserver.py. Here we only assert that
    no probe whose normalized target is /settings is let through.
    """
    seen: list[str] = []
    response = _catch_all_client(seen).get(path)
    assert response.status_code in (204, 401)
    # Whatever got past the gate must not be the literal protected page path.
    assert "/settings" not in seen


# ---------------------------------------------------------------------------
# Exact exempt-path predicate and sub-path behavior (BNDRY-04, row R3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path", ["/login", "/login/", "/health", "/setup", "/static", "/static/css/x.css", "/reset", "/reset/request"]
)
def test_is_exempt_path_true(path):
    from triggarr.web.middleware import is_exempt_path

    assert is_exempt_path(path) is True


@pytest.mark.parametrize("path", ["/loginx", "/healthz", "/setup-x", "/staticx", "/resetx", "", "/", "/settings"])
def test_is_exempt_path_false(path):
    from triggarr.web.middleware import is_exempt_path

    assert is_exempt_path(path) is False


_HTML = {"Accept": "text/html"}
_PREFIX = "/triggarr"


@pytest.mark.parametrize("path", ["/health", "/login", "/setup", "/static/css"])
def test_subpath_in_process_public_pages(path):
    assert _catch_all_client(root_path=_PREFIX).get(path).status_code == 204


def test_subpath_in_process_protected_page_redirects_with_prefix():
    client = _catch_all_client(root_path=_PREFIX)
    assert client.get("/settings").status_code == 401
    resp = client.get("/settings", headers=_HTML)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/triggarr/login?next=/triggarr/settings"


def test_subpath_in_process_needs_setup_redirect_and_json_carry_prefix():
    client = _catch_all_client(root_path=_PREFIX, needs_setup=True)
    resp = client.get("/settings", headers=_HTML)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/triggarr/setup"
    api = client.get("/settings")
    assert api.status_code == 401
    assert api.json()["setup_url"] == "/triggarr/setup"


def test_no_subpath_redirects_are_unchanged():
    client = _catch_all_client()
    assert client.get("/settings", headers=_HTML).headers["location"] == "/login?next=/settings"
    setup = _catch_all_client(needs_setup=True)
    assert setup.get("/settings", headers=_HTML).headers["location"] == "/setup"
    assert setup.get("/settings").json()["setup_url"] == "/setup"


@pytest.mark.parametrize(
    ("value", "root", "expected"),
    [
        ("/triggarr/settings", "/triggarr", "/triggarr/settings"),
        ("/triggarr", "/triggarr", "/triggarr"),
        ("/elsewhere", "/triggarr", "/triggarr/"),
        ("/triggarrx/settings", "/triggarr", "/triggarr/"),
        ("/triggarr/../admin", "/triggarr", "/triggarr/"),
        ("/triggarr/%2e%2e/admin", "/triggarr", "/triggarr/"),
        ("/triggarr/..#outside", "/triggarr", "/triggarr/"),
        ("/triggarr/%2e%2e#outside", "/triggarr", "/triggarr/"),
        ("/triggarr/..?x=1", "/triggarr", "/triggarr/"),
        ("/triggarr/..%23x", "/triggarr", "/triggarr/"),
        ("/triggarr/%23/%2e%2e/%2e%2e/admin", "/triggarr", "/triggarr/"),
        ("/triggarr/%3F/%2e%2e/%2e%2e/admin", "/triggarr", "/triggarr/"),
        ("/triggarr/%2523/%2e%2e/%2e%2e/admin", "/triggarr", "/triggarr/"),
        ("/triggarr/settings#section", "/triggarr", "/triggarr/settings#section"),
        ("/triggarr/settings?x=1", "/triggarr", "/triggarr/settings?x=1"),
        ("//evil.test", "/triggarr", "/triggarr/"),
        ("https://evil.test", "/triggarr", "/triggarr/"),
        ("", "/triggarr", "/triggarr/"),
        (None, "/triggarr", "/triggarr/"),
        ("/triggarr/settings", "/triggarr/", "/triggarr/settings"),
        ("/elsewhere", "/triggarr/", "/triggarr/"),
        ("/triggarr/a..b", "/triggarr", "/triggarr/a..b"),
        ("/settings", "", "/settings"),
        ("/elsewhere", "", "/elsewhere"),
        ("//evil.test", "", "/"),
    ],
)
def test_safe_next_url_with_root_path(value, root, expected):
    from triggarr.web.routes import _safe_next_url

    assert _safe_next_url(value, root) == expected
