"""The one place the web application is assembled.

Production (`triggarr.__main__`) and every test that serves the real routes build the app through
these functions, so an assembly step added here reaches all of them (95-REVIEW WR-02).
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from triggarr.web.middleware import install_security_middleware
from triggarr.web.routes import STATIC_DIR, router
from triggarr.web.urls import install_same_origin_slash_redirect


def install_routes(app: FastAPI) -> None:
    """Mount the static files and the routes, then the same-origin trailing-slash redirect.

    The redirect must be installed after the routes, because it wraps the router's not-found handler.
    """
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(router)
    install_same_origin_slash_redirect(app)


def build_app(lifespan: Any = None) -> FastAPI:
    """Build the production application: security middleware first, then the routes."""
    app = FastAPI(lifespan=lifespan)
    install_security_middleware(app)
    install_routes(app)
    return app
