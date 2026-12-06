"""Compatibility rows: real Traefik and real Caddy in front of the shipped image.

Each row loads the shipped example files from ``docs/reverse-proxy`` unchanged, once with the proxy listed as
trusted and once without. Every test here renders a credential page, so the whole module is marked
credential_pages (the capture guard refuses to run it with tracing, screenshots or video).
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from playwright.sync_api import Page

from tests.compat import flows
from tests.compat.envs import CompatSession, RowEnv, open_row_env
from tests.e2e.conftest import Credentials, SensitiveRegistry

pytestmark = pytest.mark.credential_pages

PROXY_ROWS = ("traefik", "caddy")

# The second client reaches the proxy by its network name on the standard HTTPS port.
_LOGIN_FROM_NETWORK = "https://proxy/login"


@pytest.fixture(scope="module", params=PROXY_ROWS)
def trusted_env(
    request: pytest.FixtureRequest,
    compat_stack: CompatSession,
    credentials: Credentials,
    sensitive_registry: SensitiveRegistry,
    tls_cert_dir,
) -> Iterator[RowEnv]:
    with open_row_env(compat_stack, credentials, sensitive_registry, tls_cert_dir, request.param, trusted=True) as env:
        yield env


@pytest.fixture(scope="module", params=PROXY_ROWS)
def untrusted_env(
    request: pytest.FixtureRequest,
    compat_stack: CompatSession,
    credentials: Credentials,
    sensitive_registry: SensitiveRegistry,
    tls_cert_dir,
) -> Iterator[RowEnv]:
    with open_row_env(
        compat_stack, credentials, sensitive_registry, tls_cert_dir, request.param, trusted=False
    ) as env:
        yield env


def _browser_cookies(page: Page) -> list[dict]:
    return [c for c in page.context.cookies() if c["name"] == flows.SESSION_COOKIE]


# --- proxy listed as trusted ------------------------------------------------------------------------------


def test_trusted_browser_login_save_logout(
    page: Page, trusted_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Over HTTPS through the proxy, a person signs in, saves Settings unchanged and signs out."""
    flows.check_row_browser_flow(page, trusted_env, credentials, sensitive_registry)


def test_trusted_cookie_is_secure(
    page: Page, trusted_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_secure_cookie(trusted_env, credentials, sensitive_registry, expect_secure=True)
    flows.browser_sign_in(page, trusted_env.base_url, credentials, sensitive_registry)
    cookies = _browser_cookies(page)
    assert cookies, "the browser holds no session cookie after signing in"
    assert all(c["secure"] is True for c in cookies)


def test_trusted_slash_redirect_stays_on_the_public_address(trusted_env: RowEnv) -> None:
    flows.check_slash_redirect(trusted_env)


def test_trusted_cross_site_post_is_refused(trusted_env: RowEnv, credentials: Credentials) -> None:
    flows.check_cross_site_refused(trusted_env, credentials)


def test_trusted_limiter_counts_each_client_separately(trusted_env: RowEnv, net_client) -> None:
    """Last in this environment: it uses up the runner's sign-in allowance."""
    flows.check_limiter_buckets(trusted_env, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=False)


# --- proxy NOT listed as trusted --------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="REPRODUCED M20: behind an HTTPS proxy not listed as trusted the sign-in form posts to http://, so a "
    "browser cannot sign in",
)
def test_untrusted_browser_login_still_works(
    page: Page, untrusted_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_browser_flow(page, untrusted_env, credentials, sensitive_registry)


def test_untrusted_cookie_is_not_secure(
    untrusted_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """The documented consequence of an unlisted proxy: HTTPS is not detected, so no Secure flag."""
    flows.check_row_secure_cookie(untrusted_env, credentials, sensitive_registry, expect_secure=False)


def test_untrusted_login_form_posts_to_the_page_origin(untrusted_env: RowEnv) -> None:
    """With an unlisted proxy Triggarr still believes the connection is plain http, and the form stays on the
    page's own origin regardless: its action is a path, with no scheme and no host."""
    with flows.http_client() as client:
        response = client.get(f"{untrusted_env.base_url}/login")
    match = re.search(r'<form[^>]*\saction="([^"]*)"', response.text)
    assert match, "the sign-in page has no form action"
    assert match.group(1) == "/login", match.group(1)


def test_untrusted_slash_redirect_stays_on_the_public_address(untrusted_env: RowEnv) -> None:
    """With the proxy unlisted, /login/ still leads to the public /login over HTTPS."""
    flows.check_slash_redirect(untrusted_env)


def test_untrusted_clients_share_one_allowance(untrusted_env: RowEnv, net_client) -> None:
    """Last in this environment: with the proxy unlisted every client appears as the proxy's address."""
    flows.check_limiter_buckets(untrusted_env, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=True)
