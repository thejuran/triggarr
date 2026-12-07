"""Compatibility rows: Triggarr served under ``/triggarr`` behind a proxy that removes the prefix.

The three rows (nginx, Traefik, Caddy) load the shipped ``subpath-*`` example files from ``docs/reverse-proxy``
unchanged, with the proxy listed as trusted and the application started with ``ROOT_PATH=/triggarr``. Every
test here renders a credential page, so the whole module is marked credential_pages (the capture guard refuses
to run it with tracing, screenshots or video).
"""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urljoin, urlsplit

import pytest
from playwright.sync_api import Page

from tests.compat import flows
from tests.compat.envs import CompatSession, RowEnv, open_row_env
from tests.compat.proxies import SUBPATH_PREFIX
from tests.e2e.conftest import Credentials, SensitiveRegistry

pytestmark = pytest.mark.credential_pages

SUBPATH_ROWS = ("subpath-nginx", "subpath-traefik", "subpath-caddy")

# The second client reaches the proxy by its network name on the standard HTTPS port, under the prefix.
_LOGIN_FROM_NETWORK = f"https://proxy{SUBPATH_PREFIX}/login"
_HTML = {"Accept": "text/html"}


@pytest.fixture(scope="module", params=SUBPATH_ROWS)
def subpath_env(
    request: pytest.FixtureRequest,
    compat_stack: CompatSession,
    credentials: Credentials,
    sensitive_registry: SensitiveRegistry,
    tls_cert_dir,
) -> Iterator[RowEnv]:
    with open_row_env(compat_stack, credentials, sensitive_registry, tls_cert_dir, request.param, trusted=True) as env:
        yield env


def test_subpath_browser_login_save_logout(
    page: Page, subpath_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """The whole browser flow under the prefix; after sign-out the address is ``<base>/login``."""
    assert subpath_env.base_url.endswith(SUBPATH_PREFIX)
    flows.check_row_browser_flow(page, subpath_env, credentials, sensitive_registry)


def test_subpath_public_pages_and_assets(subpath_env: RowEnv) -> None:
    with flows.http_client() as client:
        for path in ("/health", "/login", "/static/css/output.css", "/reset/request"):
            response = client.get(f"{subpath_env.base_url}{path}")
            assert response.status_code == 200, f"{path} answered {response.status_code}"


def test_subpath_unauthenticated_redirect_keeps_the_prefix(subpath_env: RowEnv) -> None:
    with flows.http_client() as client:
        response = client.get(f"{subpath_env.base_url}/", headers=_HTML)
    assert 300 <= response.status_code < 400, f"/ answered {response.status_code}, expected a redirect to sign-in"
    location = urlsplit(response.headers["location"])
    assert location.path.startswith(f"{SUBPATH_PREFIX}/login"), response.headers["location"]
    if location.netloc:
        assert location.netloc == urlsplit(subpath_env.base_url).netloc, response.headers["location"]


def test_subpath_slash_redirect_keeps_the_prefix(subpath_env: RowEnv) -> None:
    flows.check_slash_redirect(subpath_env)


def test_subpath_bare_prefix_stays_on_the_public_address(subpath_env: RowEnv) -> None:
    """``GET <base>`` (no trailing slash) reaches the application without leaving the published address.

    The proxy is published on a port other than its listening port, so a redirect built from the proxy's own
    port would leave it (Phase 95 pre-merge Codex F001).
    """
    public = urlsplit(subpath_env.base_url)
    url = subpath_env.base_url
    with flows.http_client() as client:
        for _ in range(5):
            response = client.get(url, headers=_HTML)
            if not 300 <= response.status_code < 400:
                break
            url = urljoin(str(response.request.url), response.headers["location"])
            hop = urlsplit(url)
            assert (hop.scheme, hop.netloc) == (public.scheme, public.netloc), f"redirected off the address: {url}"
            assert hop.path.startswith(SUBPATH_PREFIX), f"redirected out of the prefix: {url}"
        else:
            pytest.fail(f"more than 5 redirects from {subpath_env.base_url}")
    assert response.status_code == 200, f"{url} answered {response.status_code}"


def test_subpath_cookie_is_secure_with_root_path(
    subpath_env: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Secure is present and the cookie path is ``/`` (``check_row_secure_cookie`` requires ``path=/``)."""
    flows.check_row_secure_cookie(subpath_env, credentials, sensitive_registry, expect_secure=True)


def test_subpath_cross_site_post_is_refused(subpath_env: RowEnv, credentials: Credentials) -> None:
    flows.check_cross_site_refused(subpath_env, credentials)


def test_subpath_limiter_counts_each_client_separately(subpath_env: RowEnv, net_client) -> None:
    """Last in this environment: it uses up the runner's sign-in allowance."""
    flows.check_limiter_buckets(subpath_env, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=False)


def test_subpath_unstripped_prefix_observation(app_factory) -> None:
    """What a proxy that leaves the prefix in the path would cause: with ``ROOT_PATH=/triggarr`` and no proxy,
    ``GET /triggarr/health`` is refused by the sign-in gate (401), the same answer Phase 94 observed in process:
    the application prepends the prefix again, so it sees ``/triggarr/triggarr/health``."""
    app = app_factory.start(trusted=False, root_path=SUBPATH_PREFIX)
    with flows.http_client() as client:
        response = client.get(f"{app.direct_url}{SUBPATH_PREFIX}/health")
    assert response.status_code == 401, response.status_code
