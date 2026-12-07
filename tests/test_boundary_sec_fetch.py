"""Cross-site request with no Origin or Referer, in every auth mode (row R1b)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from loguru import logger

from tests.test_auth_middleware import _basic_auth_header, _configured_auth, _valid_session_cookie
from triggarr.web.middleware import AuthMiddleware, OriginCheckMiddleware

_MODES = ["Forms", "Basic", "External", "Disabled"]


def _app_and_headers(mode: str) -> tuple[FastAPI, dict[str, str], dict[str, str]]:
    """Return an app with production-order middleware, plus request headers and cookies for the mode."""
    from unittest.mock import MagicMock

    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    settings = MagicMock()
    settings.auth = _configured_auth(method=mode)
    app.state.settings = settings

    @app.post("/act")
    async def act():
        return {"ok": True}

    @app.get("/act")
    async def act_get():
        return {"ok": True}

    headers: dict[str, str] = {}
    cookies: dict[str, str] = {}
    if mode == "Forms":
        cookies["triggarr_session"] = _valid_session_cookie()
    elif mode == "Basic":
        headers["Authorization"] = _basic_auth_header()
    return app, headers, cookies


def _client(mode: str) -> tuple[TestClient, dict[str, str]]:
    app, headers, cookies = _app_and_headers(mode)
    client = TestClient(app, follow_redirects=False)
    client.cookies.update(cookies)
    return client, headers


@pytest.mark.parametrize("mode", _MODES)
def test_cross_site_post_without_origin_or_referer_is_rejected(mode):
    client, headers = _client(mode)
    response = client.post("/act", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


@pytest.mark.parametrize("mode", _MODES)
def test_post_without_fetch_metadata_or_origin_is_accepted(mode):
    client, headers = _client(mode)
    assert client.post("/act", headers=headers).status_code == 200


@pytest.mark.parametrize("mode", _MODES)
def test_same_origin_post_with_matching_origin_is_accepted(mode):
    client, headers = _client(mode)
    response = client.post(
        "/act", headers={**headers, "Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"}
    )
    assert response.status_code == 200


@pytest.mark.parametrize("mode", _MODES)
def test_cross_site_get_is_accepted(mode):
    client, headers = _client(mode)
    response = client.get("/act", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200


_OWN = "http://testserver"
_FOREIGN = "http://evil.test"


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize(
    ("fetch_site", "origin", "expected"),
    [
        ("cross-site", None, 403),
        ("cross-site", _OWN, 403),
        ("cross-site", _FOREIGN, 403),
        ("same-origin", _OWN, 200),
        ("same-site", _OWN, 200),
        ("same-site", _FOREIGN, 403),
        ("none", None, 200),
        (None, None, 200),
        ("future-value", None, 200),
        ("future-value", _FOREIGN, 403),
        ("Cross-Site", None, 403),
        ("  cross-site  ", None, 403),
    ],
)
def test_post_fetch_site_matrix(mode, fetch_site, origin, expected):
    client, headers = _client(mode)
    headers = dict(headers)
    if fetch_site is not None:
        headers["Sec-Fetch-Site"] = fetch_site
    if origin is not None:
        headers["Origin"] = origin
    assert client.post("/act", headers=headers).status_code == expected


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_other_mutating_methods_cross_site_rejected(mode, method):
    app, headers, cookies = _app_and_headers(mode)

    @app.put("/act")
    async def act_put():
        return {"ok": True}

    @app.patch("/act")
    async def act_patch():
        return {"ok": True}

    @app.delete("/act")
    async def act_delete():
        return {"ok": True}

    client = TestClient(app, follow_redirects=False)
    client.cookies.update(cookies)
    response = client.request(method, "/act", headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


def test_api_key_client_without_browser_headers_is_accepted():
    from tests.test_auth_middleware import _API_KEY

    client, _ = _client("Forms")
    client.cookies.clear()
    assert client.post("/act", headers={"X-Api-Key": _API_KEY}).status_code == 200


@pytest.mark.parametrize("mode", _MODES)
def test_htmx_request_same_origin_accepted_cross_site_rejected(mode):
    client, headers = _client(mode)
    ok = client.post(
        "/act", headers={**headers, "HX-Request": "true", "Sec-Fetch-Site": "same-origin", "Origin": _OWN}
    )
    assert ok.status_code == 200
    bad = client.post("/act", headers={**headers, "HX-Request": "true", "Sec-Fetch-Site": "cross-site"})
    assert bad.status_code == 403


@pytest.mark.parametrize("mode", _MODES)
def test_user_agent_never_changes_the_outcome(mode):
    client, headers = _client(mode)
    browser = client.post("/act", headers={**headers, "User-Agent": "Mozilla/5.0 (X11; Linux) Firefox/130.0"})
    assert browser.status_code == 200
    curl = client.post("/act", headers={**headers, "User-Agent": "curl/8.5.0", "Sec-Fetch-Site": "cross-site"})
    assert curl.status_code == 403


@pytest.fixture
def warning_records():
    records: list[str] = []
    sink = logger.add(lambda m: records.append(m.record["message"]), level="WARNING")
    yield records
    logger.remove(sink)


def _from(client, address: str, headers: dict[str, str]):
    """POST from a chosen peer address by replacing the client tuple."""
    client._transport.client = (address, 50000)  # type: ignore[attr-defined]
    return client.post("/act", headers=headers)


def test_blocked_cross_site_posts_log_one_throttled_warning(warning_records):
    client, headers = _client("Disabled")
    for _ in range(15):
        assert _from(client, "203.0.113.5", {**headers, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    blocked = [r for r in warning_records if r.startswith("cross_site_request_blocked")]
    assert blocked == ["cross_site_request_blocked rule=sec_fetch_site client_ip=203.0.113.5"]


def test_blocked_foreign_origin_logs_rule_origin(warning_records):
    client, headers = _client("Disabled")
    assert _from(client, "203.0.113.6", {**headers, "Origin": _FOREIGN}).status_code == 403
    blocked = [r for r in warning_records if r.startswith("cross_site_request_blocked")]
    assert blocked == ["cross_site_request_blocked rule=origin client_ip=203.0.113.6"]


def test_block_warning_leaks_no_header_values(warning_records):
    client, headers = _client("Forms")
    cookie = client.cookies.get("triggarr_session")
    _from(
        client,
        "203.0.113.7",
        {
            **headers,
            "Origin": "http://secret-origin.test",
            "Referer": "http://secret-referer.test/x",
            "Sec-Fetch-Site": "cross-site",
        },
    )
    _from(client, "203.0.113.8", {**headers, "Origin": "http://secret-origin.test"})
    text = "\n".join(warning_records)
    assert "cross_site_request_blocked" in text
    for value in ("secret-origin", "secret-referer", cookie or "no-cookie"):
        assert value not in text
    assert "Sec-Fetch" not in text
