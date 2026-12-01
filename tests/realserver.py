"""Host the production middleware stack on a real uvicorn server in a daemon thread.

The in-process test client never exercises uvicorn's root_path prepending, path
unquoting or proxy-header handling, so the boundary tests start a real server on
a loopback socket and talk to it over HTTP (``httpx``) or a raw socket.
"""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import NamedTuple

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from tests.test_auth_routes import _make_route_app
from triggarr.models.config import AuthConfig
from triggarr.web.middleware import AuthMiddleware, OriginCheckMiddleware, SecurityHeadersMiddleware
from triggarr.web.routes import router


def build_production_app(auth_config: AuthConfig | None = None) -> FastAPI:
    """Real routes behind the three middleware layers, with the state the routes read."""
    base = _make_route_app(auth_config)
    app = FastAPI()
    # Same order as triggarr/__main__.py: the last middleware added runs first.
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    static_dir = Path(__file__).resolve().parent.parent / "triggarr" / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.include_router(router)
    app.state = base.state
    app.state.reset_token = None
    app.state.last_reset_time = {}
    return app


class RealServer:
    """A uvicorn server on an ephemeral loopback port, run in a daemon thread."""

    def __init__(
        self,
        app: FastAPI,
        *,
        root_path: str = "",
        forwarded_allow_ips: str = "127.0.0.1",
        http: str = "auto",
        startup_timeout: float = 10.0,
    ) -> None:
        self.startup_timeout = startup_timeout
        self._thread: threading.Thread | None = None
        self._sock = socket.socket()
        try:
            self._sock.bind(("127.0.0.1", 0))
            self._sock.listen()
            self.port: int = self._sock.getsockname()[1]
            self.base_url = f"http://127.0.0.1:{self.port}"
            config = uvicorn.Config(
                app,
                log_level="warning",
                root_path=root_path,
                proxy_headers=True,
                forwarded_allow_ips=forwarded_allow_ips,
                lifespan="off",
                http=http,
            )
            self.server = uvicorn.Server(config)
            self._thread = threading.Thread(target=self._serve, daemon=True)
        except BaseException:
            self._sock.close()
            raise

    def _serve(self) -> None:
        self.server.run(sockets=[self._sock])

    def _shutdown(self) -> None:
        """Stop the server, join its thread and release the socket. Safe to call twice."""
        try:
            self.server.should_exit = True
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=10)
        finally:
            self._sock.close()

    def __enter__(self) -> RealServer:
        assert self._thread is not None
        try:
            self._thread.start()
            deadline = time.monotonic() + self.startup_timeout
            while not self.server.started:
                if time.monotonic() > deadline:
                    raise AssertionError("server did not start")
                time.sleep(0.02)
        except BaseException:
            self._shutdown()
            raise
        return self

    def __exit__(self, *exc: object) -> None:
        self._shutdown()
        assert self._thread is not None
        assert not self._thread.is_alive(), "server thread still running after shutdown"


class RawResponse(NamedTuple):
    status: int
    headers: list[tuple[str, str]]
    body: bytes

    def header(self, name: str) -> str | None:
        """First header value with this name, or None."""
        lowered = name.lower()
        for key, value in self.headers:
            if key == lowered:
                return value
        return None


def raw_request(
    port: int,
    method: str,
    target: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> RawResponse:
    """Send one request with the target exactly as given (no client-side normalization)."""
    extra = headers or {}
    for text in (target, *extra.keys(), *extra.values()):
        if "\r" in text or "\n" in text:
            raise ValueError("CR/LF not allowed in a raw request target or header")
    lines = [f"{method} {target} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close"]
    lines.extend(f"{key}: {value}" for key, value in extra.items())
    if body:
        lines.append(f"Content-Length: {len(body)}")
    payload = ("\r\n".join(lines) + "\r\n\r\n").encode("latin1") + body
    chunks: list[bytes] = []
    with socket.create_connection(("127.0.0.1", port), timeout=10) as conn:
        conn.sendall(payload)
        while True:
            data = conn.recv(65536)
            if not data:
                break
            chunks.append(data)
    raw = b"".join(chunks)
    head, _, resp_body = raw.partition(b"\r\n\r\n")
    head_lines = head.decode("latin1").split("\r\n")
    status = int(head_lines[0].split(" ", 2)[1])
    parsed: list[tuple[str, str]] = []
    for line in head_lines[1:]:
        name, _, value = line.partition(":")
        parsed.append((name.strip().lower(), value.strip()))
    return RawResponse(status, parsed, resp_body)


def proxied_path(url: str, prefix: str) -> str:
    """What a prefix-stripping reverse proxy forwards for a browser-visible root-relative address."""
    assert url.startswith("/") and not url.startswith("//"), f"expected a root-relative address, got {url!r}"
    path, sep, query = url.partition("?")
    assert path == prefix or path.startswith(prefix + "/"), f"{url!r} does not start with prefix {prefix!r}"
    rest = path[len(prefix) :] or "/"
    assert rest != prefix and not rest.startswith(prefix + "/"), f"{url!r} carries a doubled prefix {prefix!r}"
    return rest + sep + query
