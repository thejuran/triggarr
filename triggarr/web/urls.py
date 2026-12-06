"""In-app addresses as paths on the page's own origin.

A browser always reaches the application on the origin it loaded the page from, whatever scheme or
host the server believes it has behind a reverse proxy. Addresses written into pages and redirects
are therefore paths (the deployment root path followed by the route's own path), never absolute URLs.
"""

from __future__ import annotations

from typing import Any

from starlette.requests import Request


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
