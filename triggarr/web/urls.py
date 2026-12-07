"""In-app addresses as paths on the page's own origin.

A browser always reaches the application on the origin it loaded the page from, whatever scheme or
host the server believes it has behind a reverse proxy. Addresses written into pages and redirects
are therefore paths (the deployment root path followed by the route's own path), never absolute URLs.
"""

from __future__ import annotations

from typing import Any

from starlette._utils import get_route_path
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Match, Router
from starlette.types import ASGIApp, Receive, Scope, Send


def app_path(request: Request, name: str, /, **path_params: Any) -> str:
    """Return the path of the named route (or of the ``static`` mount, with ``path=``).

    The result is the deployment root path followed by the route's path, with exactly one leading
    ``/`` and no scheme, host or query. It is built from the application's route table and the root
    path only; the Host header and forwarded headers are deliberately not consulted. An unknown name
    raises the same error ``request.url_for`` raises.
    """
    scope = request.scope
    provider = scope.get("router") or scope.get("app")
    if provider is None:
        raise RuntimeError("app_path can only be used inside an application or with a router.")
    route_path = str(provider.url_path_for(name, **path_params))
    root_path = str(scope.get("app_root_path", scope.get("root_path", ""))).rstrip("/")
    return "/" + (root_path + route_path).lstrip("/")


def _slash_redirect_target(router: Router, scope: Scope) -> str | None:
    """Return the same-origin path of the other trailing-slash spelling, or None for no redirect."""
    route_path = get_route_path(scope)
    if route_path == "/":
        return None
    other_scope = dict(scope)
    if route_path.endswith("/"):
        other_scope["path"] = scope["path"].rstrip("/")
    else:
        other_scope["path"] = scope["path"] + "/"
    if not any(route.matches(other_scope)[0] is not Match.NONE for route in router.routes):
        return None
    root_path = str(scope.get("app_root_path", scope.get("root_path", ""))).rstrip("/")
    target = root_path + get_route_path(other_scope)
    if not target.startswith("/") or target.startswith("//"):
        return None
    # The scope path is decoded: re-escape what would otherwise end the path, as the framework's URL does.
    target = target.replace("?", "%3F").replace("#", "%23").replace("\\", "%5C")
    # Pass the query on byte for byte: printable ASCII as is, every other byte (and "#", which would start a
    # fragment) percent-encoded. Decoding it as text first would encode non-ASCII bytes twice (95 FIX1 WR-01).
    query = scope.get("query_string", b"")
    encoded = "".join(chr(b) if 0x20 < b < 0x7F and b != 0x23 else f"%{b:02X}" for b in query)
    return target + ("?" + encoded if query else "")


def _same_origin_not_found(router: Router, original: ASGIApp) -> ASGIApp:
    async def handler(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            target = _slash_redirect_target(router, scope)
            if target is not None:
                await RedirectResponse(url=target, status_code=307)(scope, receive, send)
                return
        await original(scope, receive, send)

    return handler


def install_same_origin_slash_redirect(app: Starlette) -> None:
    """Replace the framework's trailing-slash redirect with one that answers with a same-origin path.

    The framework builds an absolute address from the scheme and Host the server believes it has, which
    is wrong behind a reverse proxy that is not trusted. The replacement sits in the router's not-found
    slot, so it is reached exactly where the framework's redirect ran, and keeps the root path.
    """
    router: Router = app.router
    if getattr(router, "_same_origin_slash_redirect", False):
        return
    router.redirect_slashes = False
    router.default = _same_origin_not_found(router, router.default)
    router._same_origin_slash_redirect = True  # type: ignore[attr-defined]
