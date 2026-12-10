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

from tests.compat import flows, proxies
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


def test_nginx_untrusted_browser_login_still_works(
    page: Page, nginx_untrusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_browser_flow(page, nginx_untrusted, credentials, sensitive_registry)


def test_nginx_untrusted_cookie_is_not_secure(
    nginx_untrusted: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """The documented consequence of an unlisted proxy: HTTPS is not detected, so no Secure flag.

    Checked on the sign-in response; the browser sign-in itself works in this setup (see the test above).
    """
    flows.check_row_secure_cookie(nginx_untrusted, credentials, sensitive_registry, expect_secure=False)


def test_nginx_untrusted_login_form_posts_to_the_page_origin(nginx_untrusted: RowEnv) -> None:
    """With an unlisted proxy Triggarr still believes the connection is plain http, and the form stays on the
    page's own origin regardless: its action is a path, with no scheme and no host."""
    with flows.http_client() as client:
        response = client.get(f"{nginx_untrusted.base_url}/login")
    match = re.search(r'<form[^>]*\saction="([^"]*)"', response.text)
    assert match, "the sign-in page has no form action"
    assert match.group(1) == "/login", match.group(1)


def test_nginx_untrusted_slash_redirect_stays_on_the_public_address(nginx_untrusted: RowEnv) -> None:
    """With the proxy unlisted, /login/ still leads to the public /login over HTTPS."""
    flows.check_slash_redirect(nginx_untrusted)


def test_nginx_untrusted_clients_share_one_allowance(nginx_untrusted: RowEnv, net_client) -> None:
    """Last in this environment: with the proxy unlisted every client appears as the proxy's address."""
    flows.check_limiter_buckets(nginx_untrusted, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=True)


# --- row nginx-host-rewrite: nginx left at its default Host handling, proxy listed as trusted ------------


@pytest.fixture(scope="module")
def nginx_host_rewrite(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry, tls_cert_dir
) -> Iterator[RowEnv]:
    yield from _open(compat_stack, credentials, sensitive_registry, tls_cert_dir, "nginx-host-rewrite", trusted=True)


_BLOCKED_BY_ORIGIN = "cross_site_request_blocked rule=origin"


def test_nginx_host_rewrite_login_page_loads(nginx_host_rewrite: RowEnv) -> None:
    with flows.http_client() as client:
        response = client.get(f"{nginx_host_rewrite.base_url}/login")
    assert response.status_code == 200


def test_nginx_host_rewrite_browser_sign_in_default_behavior(
    page: Page, nginx_host_rewrite: RowEnv, credentials: Credentials
) -> None:
    """nginx's default sends the upstream name as Host. The sign-in page loads and its form stays on the page's
    own origin (/login), but the browser's Origin is the public address while the application sees the upstream
    name as Host: the form's POST is refused with 403, the person stays signed out, and the application logs one
    cross-site refusal."""
    env = nginx_host_rewrite
    before = flows.app_log_count(env.app.name, _BLOCKED_BY_ORIGIN)
    page.goto(f"{env.base_url}/login")
    assert page.get_attribute("form", "action") == "/login"
    page.fill("#username", credentials.username)
    page.fill("#password", credentials.password)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.click("button[type=submit]")
    assert info.value.status == 403, info.value.status
    assert not _browser_cookies(page)
    assert flows.app_log_count(env.app.name, _BLOCKED_BY_ORIGIN) == before + 1


def test_nginx_host_rewrite_forged_forwarded_host_does_not_change_the_outcome(
    nginx_host_rewrite: RowEnv, credentials: Credentials
) -> None:
    """R7: X-Forwarded-Host is not trusted, so naming the public host in it changes nothing."""
    env = nginx_host_rewrite
    public_host = urlsplit(env.base_url).netloc
    with flows.http_client() as client:
        plain = flows.sign_in_response(client, env.base_url, credentials)
        forged = flows.sign_in_response(
            client, env.base_url, credentials, extra_headers={"X-Forwarded-Host": public_host}
        )
    assert plain.status_code == 403
    assert forged.status_code == 403


def test_nginx_host_rewrite_api_key_client_is_unaffected(
    nginx_host_rewrite: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """The refusal is specific to browser Origin checks: a client with no Origin through this proxy is not refused.

    A wrong sign-in with no Origin is counted, not refused as cross-site. An API-key client sends only its key (no
    cookie, Origin, Referer or fetch metadata): a valid key reads a protected page and saves a setting unchanged;
    a wrong key and a missing key are both refused.
    """
    env = nginx_host_rewrite
    key = flows.new_api_key(env.app, credentials, sensitive_registry)
    wrong = flows.wrong_api_key(key)
    blocked_before = flows.app_log_count(env.app.name, "cross_site_request_blocked")
    read_url = f"{env.base_url}{flows.KEY_READ_PATH}"
    write_url = f"{env.base_url}{flows.KEY_WRITE_PATH}"
    with flows.http_client() as client:
        read = client.get(read_url, headers={"X-Api-Key": key.value})
        write = client.post(write_url, data=flows.KEY_WRITE_FORM, headers={"X-Api-Key": key.value})
        wrong_read = client.get(read_url, headers={"X-Api-Key": wrong.value})
        wrong_write = client.post(write_url, data=flows.KEY_WRITE_FORM, headers={"X-Api-Key": wrong.value})
        missing_read = client.get(read_url)
        no_origin = {"Origin": None, "Sec-Fetch-Site": None}
        wrong_sign_in = flows.wrong_sign_in(client, env.base_url, extra_headers=no_origin)
    assert read.status_code == 200, f"a valid key through the proxy answered {read.status_code}"
    assert write.status_code == 303, f"a valid key on a state change through the proxy answered {write.status_code}"
    assert wrong_read.status_code == 401, f"a wrong key through the proxy answered {wrong_read.status_code}"
    assert wrong_write.status_code == 401, f"a wrong key on a state change answered {wrong_write.status_code}"
    assert missing_read.status_code == 401, f"no key through the proxy answered {missing_read.status_code}"
    assert wrong_sign_in.status_code == flows.COUNTED, f"a wrong no-Origin sign-in answered {wrong_sign_in.status_code}"
    blocked = flows.app_log_count(env.app.name, "cross_site_request_blocked") - blocked_before
    assert blocked == 0, f"the application logged {blocked} cross_site_request_blocked line(s) for a key client"


def test_nginx_host_rewrite_slash_redirect_stays_on_the_public_address(nginx_host_rewrite: RowEnv) -> None:
    """R11's named check: where /login/ leads when Host is rewritten to the upstream name.

    The Location is the path /login, which the browser resolves against the public address. Before plan
    95-16 it named the upstream.
    """
    flows.check_slash_redirect(nginx_host_rewrite)
    with flows.http_client() as client:
        response = client.get(f"{nginx_host_rewrite.base_url}/login/")
    assert proxies.UPSTREAM_ALIAS not in response.headers["location"], response.headers["location"]


# --- row swag-style: SWAG's conventions on the standard HTTPS port (Host $host), proxy listed as trusted ---


@pytest.fixture(scope="module")
def swag_style(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry, tls_cert_dir
) -> Iterator[RowEnv]:
    yield from _open(compat_stack, credentials, sensitive_registry, tls_cert_dir, "swag-style", trusted=True)


@pytest.fixture(scope="module")
def swag_custom_port(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry, tls_cert_dir
) -> Iterator[RowEnv]:
    row = "swag-style-custom-port"
    yield from _open(compat_stack, credentials, sensitive_registry, tls_cert_dir, row, trusted=True)


# A site on port 443 is addressed as https://localhost with no port. Only the TCP port mapping differs from a
# real deployment here, and the file's ``Host $host`` never sees it, so the tests connect to the published port
# and send the headers a browser on port 443 would.
_STANDARD_PORT_HEADERS = {"Host": "localhost", "Origin": "https://localhost"}


def test_swag_style_standard_port_sign_in_and_state_change(
    swag_style: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    with flows.http_client() as client:
        response = flows.sign_in_response(
            client, swag_style.base_url, credentials, extra_headers=_STANDARD_PORT_HEADERS
        )
        assert response.status_code in (302, 303), f"sign-in answered {response.status_code}"
        assert "secure" in flows.session_cookie_flags(response, sensitive_registry)
        cookie = response.cookies.get(flows.SESSION_COOKIE)
        assert cookie, "no session cookie was set"
        sensitive_registry.register(cookie)
        saved = client.post(
            f"{swag_style.base_url}/settings/security",
            data={"auth_method": "Forms"},
            headers={
                **_STANDARD_PORT_HEADERS,
                "Sec-Fetch-Site": "same-origin",
                "Cookie": f"{flows.SESSION_COOKIE}={cookie}",
            },
        )
    assert saved.status_code == 303, f"saving security settings answered {saved.status_code}"


def test_swag_style_standard_port_cross_site_post_is_refused(swag_style: RowEnv, credentials: Credentials) -> None:
    with flows.http_client() as client:
        response = flows.sign_in_response(
            client,
            swag_style.base_url,
            credentials,
            extra_headers={**_STANDARD_PORT_HEADERS, "Origin": "https://attacker.example"},
        )
    assert response.status_code == 403


def test_swag_style_default_file_on_a_nonstandard_port_browser_sign_in_behavior(
    page: Page, swag_style: RowEnv, credentials: Credentials
) -> None:
    """Negative case: ``Host $host`` drops the port, so on a port other than 443 the browser's own Origin carries
    the port while the application sees a Host without it. The form stays on the page's own origin (/login), but
    its POST is refused with 403 and the person stays signed out; a direct POST with the browser's Origin is
    refused with 403 too."""
    env = swag_style
    page.goto(f"{env.base_url}/login")
    assert page.get_attribute("form", "action") == "/login"
    page.fill("#username", credentials.username)
    page.fill("#password", credentials.password)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.click("button[type=submit]")
    assert info.value.status == 403, info.value.status
    assert not _browser_cookies(page)
    with flows.http_client() as client:
        refused = flows.sign_in_response(client, env.base_url, credentials)
    assert refused.status_code == 403


def test_swag_style_limiter_counts_each_client_separately(swag_style: RowEnv, net_client) -> None:
    """The first wrong sign-in in this environment. The runner sends the headers of a browser on port 443 (the
    published port would otherwise be refused before it counts); the second client reaches the standard port on
    the network. Same sequence as ``flows.check_limiter_buckets(expect_shared=False)``."""
    plan = flows.expected_limiter_sequence(expect_shared=False)
    client_args = ["--url", _LOGIN_FROM_NETWORK, "--mode", "forms", "--count", "1", "--insecure"]

    def second_client() -> int:
        result = net_client.run(swag_style.net, client_args)
        assert result.get("errors") == 0, result
        (status,) = result["statuses"]
        return int(status)

    assert [second_client() for _ in plan.client_first] == list(plan.client_first)
    with flows.http_client() as client:
        answers = [
            flows.wrong_sign_in(client, swag_style.base_url, extra_headers=_STANDARD_PORT_HEADERS).status_code
            for _ in plan.runner
        ]
    assert answers == list(plan.runner), answers
    assert [second_client() for _ in plan.client_last] == list(plan.client_last)


# --- row swag-style-custom-port: the shipped file for any other port (Host $http_host) -------------------


def test_swag_custom_port_browser_login_save_logout(
    page: Page, swag_custom_port: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_browser_flow(page, swag_custom_port, credentials, sensitive_registry)


def test_swag_custom_port_cookie_is_secure(
    page: Page, swag_custom_port: RowEnv, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    flows.check_row_secure_cookie(swag_custom_port, credentials, sensitive_registry, expect_secure=True)
    flows.browser_sign_in(page, swag_custom_port.base_url, credentials, sensitive_registry)
    cookies = _browser_cookies(page)
    assert cookies, "the browser holds no session cookie after signing in"
    assert all(c["secure"] is True for c in cookies)


def test_swag_custom_port_cross_site_post_is_refused(swag_custom_port: RowEnv, credentials: Credentials) -> None:
    flows.check_cross_site_refused(swag_custom_port, credentials)


def test_swag_custom_port_slash_redirect_stays_on_the_public_address(swag_custom_port: RowEnv) -> None:
    flows.check_slash_redirect(swag_custom_port)


def test_swag_custom_port_limiter_counts_each_client_separately(swag_custom_port: RowEnv, net_client) -> None:
    flows.check_limiter_buckets(swag_custom_port, net_client, client_url=_LOGIN_FROM_NETWORK, expect_shared=False)
