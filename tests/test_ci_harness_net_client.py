"""Unit tests for the stdlib-only wrong-password sign-in client used by the compatibility harness."""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from tests.harness import net_client


class _Recorder:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()


@pytest.fixture
def server() -> Iterator[tuple[str, _Recorder]]:
    recorder = _Recorder()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length else b""
            with recorder.lock:
                recorder.requests.append({"method": self.command, "headers": dict(self.headers), "body": body})
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = _answer  # noqa: N815
        do_POST = _answer  # noqa: N815

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/login", recorder
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_xff_for_is_documentation_range_and_distinct() -> None:
    values = [net_client.xff_for(i) for i in range(700)]
    assert len(set(values)) == 700
    assert all(v.startswith(("192.0.2.", "198.51.100.", "203.0.113.")) for v in values)


def test_forms_mode_counts_statuses(server: tuple[str, _Recorder], capsys: pytest.CaptureFixture[str]) -> None:
    url, recorder = server
    assert net_client.main(["--url", url, "--count", "5", "--concurrency", "2"]) == 0
    out = capsys.readouterr().out
    report = json.loads(out)
    assert report["statuses"] == {"401": 5}
    assert report["errors"] == 0
    assert isinstance(report["elapsed"], float)
    assert len(out.strip().splitlines()) == 1
    assert "wrong-password" not in out
    assert len(recorder.requests) == 5
    first = recorder.requests[0]
    assert first["method"] == "POST"
    assert b"username=nobody" in first["body"]
    assert b"password=wrong-password" in first["body"]


def test_basic_mode_sends_authorization_header(
    server: tuple[str, _Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    url, recorder = server
    assert net_client.main(["--url", url, "--mode", "basic", "--count", "1", "--username", "alice"]) == 0
    capsys.readouterr()
    request = recorder.requests[0]
    assert request["method"] == "GET"
    expected = "Basic " + base64.b64encode(b"alice:wrong-password").decode()
    assert request["headers"]["Authorization"] == expected


def test_vary_xff_and_origin(server: tuple[str, _Recorder], capsys: pytest.CaptureFixture[str]) -> None:
    url, recorder = server
    net_client.main(["--url", url, "--count", "4", "--vary-xff", "--origin", "http://example.test"])
    capsys.readouterr()
    xffs = {r["headers"]["X-Forwarded-For"] for r in recorder.requests}
    assert len(xffs) == 4
    assert {r["headers"]["Origin"] for r in recorder.requests} == {"http://example.test"}


def test_non_http_url_exits_without_sending(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        net_client.main(["--url", "file:///etc/passwd"])
    assert exc.value.code != 0
    assert capsys.readouterr().out == ""


def test_connection_error_counts_as_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert net_client.main(["--url", "http://127.0.0.1:1/x", "--count", "2"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["errors"] == 2
    assert report["statuses"] == {}


def test_duration_mode_stops_at_deadline(server: tuple[str, _Recorder], capsys: pytest.CaptureFixture[str]) -> None:
    url, _ = server
    assert net_client.main(["--url", url, "--duration", "0.3", "--count", "1"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert sum(report["statuses"].values()) >= 1


def test_no_password_argument_exists() -> None:
    with pytest.raises(SystemExit):
        net_client.main(["--url", "http://127.0.0.1:1/x", "--password", "hunter2"])
