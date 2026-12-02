"""Fixtures for the three-engine boundary suite: the real server, a second site and a request recorder."""

from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import aiosqlite
import pytest

from tests.browser_boundary.engines import ENGINES, ENGINES_WITHOUT_CI_EVIDENCE
from tests.realserver import RealServer, build_production_app
from tests.test_auth_routes import _TEST_PASSWORD, _configured_auth
from triggarr.db import init_db

_HERE = os.path.dirname(os.path.abspath(__file__))


def pytest_collection_finish(session: pytest.Session) -> None:
    """Fail the run unless exactly the engines that must have evidence were requested."""
    if not any(str(item.path).startswith(_HERE) for item in session.items):
        return
    if os.environ.get("TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET"):
        return
    requested = set(session.config.getoption("browser") or ["chromium"])
    expected = set(ENGINES) - set(ENGINES_WITHOUT_CI_EVIDENCE)
    if requested != expected:
        raise pytest.UsageError(
            f"browser_boundary must run exactly {sorted(expected)} (requested {sorted(requested)}). "
            "Use `python -m tests.browser_boundary.run_engines`; a subset is never D-06 evidence."
        )


Record = dict[str, Any]


class _Recorder:
    """Pure-ASGI wrapper that records every HTTP request and passes it on unchanged."""

    def __init__(self, app: Any, records: list[Record]) -> None:
        self._app = app
        self._records = records

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
            self._records.append({"method": scope["method"], "path": scope["path"], "headers": headers})
        await self._app(scope, receive, send)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._app, name)


@dataclass
class Target:
    url: str
    records: list[Record] = field(default_factory=list)

    def clear(self) -> None:
        self.records.clear()

    def find(self, method: str, path: str) -> list[Record]:
        return [r for r in list(self.records) if r["method"] == method and r["path"] == path]

    def wait_for(self, method: str, path: str, timeout: float = 15.0) -> Record:
        """Poll until a request with this method and path was recorded; return the first."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = self.find(method, path)
            if found:
                return found[0]
            time.sleep(0.05)
        raise AssertionError(f"no {method} {path} recorded within {timeout}s")


@pytest.fixture(scope="session")
def target() -> Iterator[Target]:
    records: list[Record] = []
    app = build_production_app(_configured_auth())
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "boundary.db"

        async def _open() -> aiosqlite.Connection:
            db = await aiosqlite.connect(db_path)
            await init_db(db, db_path)
            return db

        db = asyncio.run(_open())
        # The dashboard reads the database and the per-instance state; an empty one renders the real pages.
        app.state.db = db
        app.state.triggarr_state = {}
        try:
            with RealServer(_Recorder(app, records)) as server:  # type: ignore[arg-type]
                yield Target(url=f"http://localhost:{server.port}", records=records)
        finally:
            asyncio.run(db.close())


def _page(body: str) -> bytes:
    return f"<!doctype html><html><head>{body}</head><body></body></html>".encode()


def _make_handler(target_url: str) -> type[BaseHTTPRequestHandler]:
    form = (
        f'<form method="post" action="{target_url}/login">'
        '<input name="username" value="admin"><input name="password" value="wrong-password"></form>'
        "<script>document.forms[0].submit()</script>"
    )
    pages = {
        "/post-form": ("", form),
        "/post-form-no-referrer": ('<meta name="referrer" content="no-referrer">', form),
        "/link": ("", f'<a id="go" href="{target_url}/">go</a>'),
        "/frame": ("", f'<iframe id="f" src="{target_url}/login" width="600" height="600"></iframe>'),
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            entry = pages.get(self.path)
            if entry is None:
                self.send_error(404)
                return
            head, body = entry
            payload = f"<!doctype html><html><head>{head}</head><body>{body}</body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    return Handler


@dataclass
class OtherSite:
    url: str


@pytest.fixture(scope="session")
def other_site(target: Target) -> Iterator[OtherSite]:
    """A second site on a different host name (127.0.0.1) than the target (localhost)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(target.url))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield OtherSite(url=f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


@pytest.fixture(autouse=True)
def _fresh_records(target: Target) -> None:
    target.clear()


def sign_in(page: Any, target: Target) -> None:
    """Open /login and submit the real login form with the disposable test credentials."""
    page.goto(f"{target.url}/login")
    page.fill("#username", "admin")
    page.fill("#password", _TEST_PASSWORD)
    with page.expect_navigation():
        page.click("button[type=submit]")


__all__ = ["OtherSite", "Target", "sign_in"]
