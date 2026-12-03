"""Compatibility rows: real nginx in front of the shipped image.

Row ``nginx`` loads ``docs/reverse-proxy/nginx.conf`` (Host forwarded with its port), once with the proxy
listed as trusted and once without. Every test here renders a credential page, so the whole module is marked
credential_pages (the capture guard refuses to run it with tracing, screenshots or video).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page

from tests.compat import flows
from tests.compat.envs import CompatSession, RowEnv, open_row_env
from tests.e2e.conftest import Credentials, SensitiveRegistry

pytestmark = pytest.mark.credential_pages

# The second client reaches the proxy by its network name on the standard HTTPS port.
_LOGIN_FROM_NETWORK = "https://proxy/login"


def _open(
    compat: CompatSession,
    credentials: Credentials,
    registry: SensitiveRegistry,
    cert_dir,
    row: str,
    *,
    trusted: bool,
) -> Iterator[RowEnv]:
    with open_row_env(compat, credentials, registry, cert_dir, row, trusted=trusted) as env:
        yield env


@pytest.fixture(scope="module")
def nginx_trusted(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry, tls_cert_dir
) -> Iterator[RowEnv]:
    yield from _open(compat_stack, credentials, sensitive_registry, tls_cert_dir, "nginx", trusted=True)


@pytest.fixture(scope="module")
def nginx_untrusted(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry, tls_cert_dir
) -> Iterator[RowEnv]:
    yield from _open(compat_stack, credentials, sensitive_registry, tls_cert_dir, "nginx", trusted=False)


def _browser_cookies(page: Page) -> list[dict]:
    return [c for c in page.context.cookies() if c["name"] == flows.SESSION_COOKIE]


# --- row nginx, proxy listed as trusted -------------------------------------------------------------------


def test_nginx_trusted_browser_login_save_logout(
    page: Page, nginx_trusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Over HTTPS through nginx, a person signs in, saves Settings unchanged and signs out."""
    flows.check_row_browser_flow(page, nginx_trusted, credentials, sensitive_registry)


def test_nginx_trusted_cookie_is_secure(
    page: Page, nginx_trusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_secure_cookie(nginx_trusted, credentials, sensitive_registry, expect_secure=True)
    flows.browser_sign_in(page, nginx_trusted.base_url, credentials, sensitive_registry)
    cookies = _browser_cookies(page)
    assert cookies, "the browser holds no session cookie after signing in"
    assert all(c["secure"] is True for c in cookies)


def test_nginx_trusted_slash_redirect_stays_on_the_public_address(nginx_trusted: RowEnv) -> None:
    flows.check_slash_redirect(nginx_trusted)


def test_nginx_trusted_cross_site_post_is_refused(nginx_trusted: RowEnv, credentials: Credentials) -> None:
    flows.check_cross_site_refused(nginx_trusted, credentials)


def test_nginx_trusted_limiter_counts_each_client_separately(nginx_trusted: RowEnv, net_client) -> None:
    """Last in this environment: it uses up the runner's sign-in allowance."""
    flows.check_limiter_buckets(nginx_trusted, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=False)


# --- row nginx, proxy NOT listed as trusted ---------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="REPRODUCED M20: behind an HTTPS proxy not listed as trusted the sign-in form posts to http://, so a "
    "browser cannot sign in",
)
def test_nginx_untrusted_browser_login_still_works(
    page: Page, nginx_untrusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_browser_flow(page, nginx_untrusted, credentials, sensitive_registry)


def test_nginx_untrusted_cookie_is_not_secure(
    nginx_untrusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """The documented consequence of an unlisted proxy: HTTPS is not detected, so no Secure flag.

    Checked on the sign-in response; a browser cannot complete this sign-in (see the M20 test above).
    """
    flows.check_row_secure_cookie(nginx_untrusted, credentials, sensitive_registry, expect_secure=False)


def test_nginx_untrusted_login_form_posts_to_plain_http(nginx_untrusted: RowEnv) -> None:
    """Pins the cause of M20: the form's action is built from the scheme Triggarr detected, which is http."""
    with flows.http_client() as client:
        response = client.get(f"{nginx_untrusted.base_url}/login")
    match = re.search(r'<form[^>]*\saction="([^"]*)"', response.text)
    assert match, "the sign-in page has no form action"
    action = urlsplit(match.group(1))
    assert action.scheme == "http", match.group(1)
    assert action.netloc == urlsplit(nginx_untrusted.base_url).netloc, match.group(1)


def test_nginx_untrusted_slash_redirect_observation(nginx_untrusted: RowEnv) -> None:
    """Pins the Location returned when HTTPS is not detected (observation)."""
    with flows.http_client() as client:
        response = client.get(f"{nginx_untrusted.base_url}/login/")
    assert response.status_code in (301, 302, 307, 308), response.status_code
    location = urlsplit(response.headers["location"])
    assert location.scheme == "http", response.headers["location"]
    assert location.netloc == urlsplit(nginx_untrusted.base_url).netloc, response.headers["location"]
    assert location.path == "/login", response.headers["location"]


def test_nginx_untrusted_clients_share_one_allowance(nginx_untrusted: RowEnv, net_client) -> None:
    """Last in this environment: with the proxy unlisted every client appears as the proxy's address."""
    flows.check_limiter_buckets(nginx_untrusted, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=True)
