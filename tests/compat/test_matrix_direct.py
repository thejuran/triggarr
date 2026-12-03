"""Compatibility row: direct access over plain HTTP, no proxy.

With no proxy in front, the sign-in cookie has no Secure flag, a client-sent forwarding header changes
neither that flag nor the address the sign-in limit counts, a cross-site sign-in is refused, and the
slash-redirect stays on the address that was requested. Every test here renders a credential page, so the
whole module is marked credential_pages (the capture guard refuses to run it with tracing, screenshots or video).
"""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
from playwright.sync_api import Page

from tests.compat import flows
from tests.compat.envs import CompatApp, CompatSession, open_app
from tests.e2e.conftest import Credentials, SensitiveRegistry

pytestmark = pytest.mark.credential_pages

_APP_PORT = 8484
_LOGIN_FROM_NETWORK = f"http://triggarr:{_APP_PORT}/login"


@pytest.fixture(scope="module")
def direct_app(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> Iterator[CompatApp]:
    with open_app(compat_stack, credentials, sensitive_registry, trusted=False) as app:
        yield app


def test_direct_browser_login_save_logout(
    page: Page, direct_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """A person can sign in, save Settings unchanged and sign out, and nothing is refused as cross-site."""
    flows.check_row_browser_flow(page, flows.direct_env(direct_app), credentials, sensitive_registry)


def test_direct_cookie_is_not_secure_over_plain_http(
    page: Page, direct_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Over plain HTTP the session cookie is HttpOnly, SameSite=Lax and not Secure, in the response and the browser."""
    flows.check_row_secure_cookie(flows.direct_env(direct_app), credentials, sensitive_registry, expect_secure=False)
    flows.browser_sign_in(page, direct_app.direct_url, credentials, sensitive_registry)
    cookies = [c for c in page.context.cookies() if c["name"] == flows.SESSION_COOKIE]
    assert cookies, "the browser holds no session cookie after signing in"
    assert all(c["secure"] is False for c in cookies)


def test_direct_forged_forwarded_proto_adds_no_secure_flag(
    direct_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """A client cannot ask for the Secure flag by claiming it came over HTTPS."""
    with flows.http_client() as client:
        response = flows.sign_in_response(
            client, direct_app.direct_url, credentials, extra_headers={"X-Forwarded-Proto": "https"}
        )
    assert response.status_code in (302, 303)
    flags = flows.session_cookie_flags(response, sensitive_registry)
    assert "secure" not in flags, sorted(flags)


def test_direct_slash_redirect_stays_on_the_same_address(direct_app: CompatApp) -> None:
    flows.check_slash_redirect(flows.direct_env(direct_app))


def test_direct_cross_site_post_is_refused(direct_app: CompatApp, credentials: Credentials) -> None:
    flows.check_cross_site_refused(flows.direct_env(direct_app), credentials)


def test_direct_limiter_counts_the_real_address(app_factory, net_client) -> None:
    """Ten wrong sign-ins from one address are counted (the sign-in page again) and the eleventh is 429; a
    forged X-Forwarded-For gains nothing; a different real address (the second client) has its own allowance."""
    app = app_factory.start(trusted=False)
    plan = flows.expected_limiter_sequence(expect_shared=False)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        answers = [flows.wrong_sign_in(client, app.direct_url).status_code for _ in plan.runner]
        assert answers == list(plan.runner), answers
        forged = flows.wrong_sign_in(client, app.direct_url, extra_headers={"X-Forwarded-For": "203.0.113.9"})
        assert forged.status_code == 429, f"a forged X-Forwarded-For earned an answer of {forged.status_code}"
    result = net_client.run(app.net, ["--url", _LOGIN_FROM_NETWORK, "--mode", "forms", "--count", "1"])
    assert result["errors"] == 0, result
    assert result["statuses"] == {str(flows.COUNTED): 1}, result
