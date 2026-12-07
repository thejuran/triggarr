"""Unit tests of the in-app address helper: same path as before, no scheme or host, no header read."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from tests.realserver import build_production_app
from triggarr.web.routes import router
from triggarr.web.urls import app_path

ROOT_PATHS = ["", "/triggarr"]
_SAMPLES = {"app_name": "radarr", "instance_name": "Café 4K"}


def _request(
    root_path: str = "",
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
    scheme: str = "http",
    server: tuple[str, int] = ("testserver", 80),
) -> Request:
    app = build_production_app()
    scope = {
        "type": "http",
        "app": app,
        "router": app.router,
        "root_path": root_path,
        "path": "/",
        "query_string": b"",
        "scheme": scheme,
        "server": server,
        "headers": headers or [(b"host", b"testserver")],
    }
    return Request(scope)


def _targets() -> list[tuple[str, dict[str, str]]]:
    targets = []
    for route in router.routes:
        params = {name: _SAMPLES[name] for name in route.param_convertors}
        targets.append((route.name, params))
    targets.append(("static", {"path": "css/output.css"}))
    return targets


def _ids(targets):
    return [f"{name}-{'-'.join(params) or 'plain'}" for name, params in targets]


@pytest.mark.parametrize("root_path", ROOT_PATHS)
@pytest.mark.parametrize(("name", "params"), _targets(), ids=_ids(_targets()))
def test_app_path_equals_the_path_part_of_the_old_address(root_path, name, params):
    request = _request(root_path)
    old = request.url_for(name, **params)
    assert app_path(request, name, **params) == old.path


@pytest.mark.parametrize("root_path", ROOT_PATHS)
@pytest.mark.parametrize(("name", "params"), _targets(), ids=_ids(_targets()))
def test_app_path_has_no_scheme_or_host(root_path, name, params):
    result = app_path(_request(root_path), name, **params)
    assert "://" not in result
    assert result.startswith("/")
    assert not result.startswith("//")


@pytest.mark.parametrize("root_path", ROOT_PATHS)
@pytest.mark.parametrize(
    "variant",
    [
        dict(headers=[(b"host", b"other.example:8443")], server=("other.example", 8443)),
        dict(headers=[(b"host", b"testserver"), (b"x-forwarded-host", b"evil.example")]),
        dict(headers=[(b"host", b"testserver"), (b"x-forwarded-proto", b"https")]),
        dict(headers=[(b"host", b"testserver"), (b"x-forwarded-for", b"203.0.113.9")]),
        dict(scheme="https", server=("testserver", 443)),
    ],
    ids=["other-host", "forwarded-host", "forwarded-proto", "forwarded-for", "https-scheme"],
)
def test_app_path_does_not_read_the_host_or_forwarded_headers(root_path, variant):
    baseline = app_path(_request(root_path), "login_page")
    assert app_path(_request(root_path, **variant), "login_page") == baseline


def test_app_path_keeps_the_root_path_once():
    assert app_path(_request("/triggarr"), "login_page") == "/triggarr/login"
    assert app_path(_request(""), "login_page") == "/login"


def test_app_path_ignores_a_trailing_slash_on_the_root_path():
    assert app_path(_request("/triggarr/"), "dashboard") == app_path(_request("/triggarr"), "dashboard") == "/triggarr/"


@pytest.mark.parametrize("root_path", ["//evil.example", "///evil.example/x"])
def test_app_path_never_starts_with_two_slashes(root_path):
    result = app_path(_request(root_path), "login_page")
    assert result.startswith("/")
    assert not result.startswith("//")
    assert "://" not in result


def test_app_path_raises_for_an_unknown_name():
    with pytest.raises(Exception) as helper_error:
        app_path(_request(), "no_such_route")
    with pytest.raises(Exception) as old_error:
        _request().url_for("no_such_route")
    assert type(helper_error.value) is type(old_error.value)
