"""Checks shared by every compatibility row.

Plain functions that take the page, the environment, the credentials and the registry as arguments. The
environment is anything with ``base_url``, ``app`` and ``net`` (a ``RowEnv``, or a ``DirectEnv`` for the row
with no proxy). ``verify=False`` is used only here, against the one-day throwaway certificate of the proxies.
Playwright and the harness types are imported for type checking only, so this module imports in the default
unit run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit

import httpx

from tests.harness import checks, stack

if TYPE_CHECKING:
    from playwright.sync_api import Page

    from tests.compat.envs import CompatApp, EnvNet
    from tests.e2e.conftest import ApiKey, Credentials, SensitiveRegistry

SIGN_IN_LIMIT = 10
# A wrong sign-in that is counted re-renders the sign-in page with an error (200); a refused one is 429.
COUNTED = 200
REFUSED = 429
SESSION_COOKIE = "triggarr_session"
WRONG_USERNAME = "nobody"
WRONG_PASSWORD = "wrong-password"
_BLOCKED_LOG_LINE = "cross_site_request_blocked"
_KEY_IN_HTML = re.compile(r'value="([0-9a-f]{32})"')
# A protected read and a state-changing request that saves the Forms setting unchanged.
KEY_READ_PATH = "/partials/stats-row"
KEY_WRITE_PATH = "/settings/security"
KEY_WRITE_FORM = {"auth_method": "Forms"}


@dataclass(frozen=True)
class DirectEnv:
    """The environment of the row with no proxy: the application's own address."""

    app: CompatApp
    base_url: str
    net: EnvNet


def direct_env(app: CompatApp) -> DirectEnv:
    return DirectEnv(app=app, base_url=app.direct_url, net=app.net)


@dataclass(frozen=True)
class LimiterPlan:
    """Expected status codes, in the order they are sent: the second client's first attempt, the runner's
    attempts, then the second client's last attempt."""

    client_first: tuple[int, ...]
    runner: tuple[int, ...]
    client_last: tuple[int, ...]


def expected_limiter_sequence(expect_shared: bool, limit: int = SIGN_IN_LIMIT) -> LimiterPlan:
    """The answers to wrong sign-ins when the two parties have separate allowances or one shared allowance.

    Separate: each party has ``limit`` attempts, so the runner's attempt ``limit + 1`` is its first refusal and
    the second client is still allowed. Shared: the second client's first attempt spends one of the shared
    ``limit``, so the runner is refused one attempt earlier and the second client is refused afterwards.
    """
    if expect_shared:
        return LimiterPlan(
            client_first=(COUNTED,), runner=(COUNTED,) * (limit - 1) + (REFUSED,), client_last=(REFUSED,)
        )
    return LimiterPlan(client_first=(COUNTED,), runner=(COUNTED,) * limit + (REFUSED,), client_last=(COUNTED,))


def http_client() -> httpx.Client:
    """A client for a proxy's throwaway certificate: no verification, no redirects, 10 s timeout."""
    return httpx.Client(verify=False, follow_redirects=False, timeout=10.0)  # noqa: S501 - throwaway certificate


def _origin_of(base_url: str) -> str:
    parts = urlsplit(base_url)
    return f"{parts.scheme}://{parts.netloc}"


def _browser_headers(base_url: str, extra_headers: dict[str, str | None] | None) -> dict[str, str]:
    headers: dict[str, str | None] = {"Origin": _origin_of(base_url), "Sec-Fetch-Site": "same-origin"}
    headers.update(extra_headers or {})
    return {name: value for name, value in headers.items() if value is not None}


def sign_in_response(
    client: httpx.Client,
    base_url: str,
    creds: Credentials,
    *,
    extra_headers: dict[str, str | None] | None = None,
) -> httpx.Response:
    """Sign in the way a browser does (same-origin ``Origin`` and ``Sec-Fetch-Site``). A header given as ``None``
    in ``extra_headers`` is left out."""
    return client.post(
        f"{base_url}/login",
        data={"username": creds.username, "password": creds.password},
        headers=_browser_headers(base_url, extra_headers),
    )


def wrong_sign_in(
    client: httpx.Client, base_url: str, *, extra_headers: dict[str, str | None] | None = None
) -> httpx.Response:
    """One wrong sign-in with the fixed wrong username and password."""
    return client.post(
        f"{base_url}/login",
        data={"username": WRONG_USERNAME, "password": WRONG_PASSWORD},
        headers=_browser_headers(base_url, extra_headers),
    )


def session_cookie_flags(response: httpx.Response, registry: SensitiveRegistry) -> frozenset[str]:
    """The session cookie's attributes, lower-cased and without its value (which is registered, never kept)."""
    for header in response.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        if name.strip() != SESSION_COOKIE:
            continue
        value, _, attributes = rest.partition(";")
        registry.register(value)
        return frozenset(part.strip().lower() for part in attributes.split(";") if part.strip())
    raise AssertionError(f"the response did not set {SESSION_COOKIE} (status {response.status_code})")


def _register_browser_cookies(page: Page, registry: SensitiveRegistry) -> None:
    for cookie in page.context.cookies():
        if cookie["name"] == SESSION_COOKIE:
            registry.register(cookie["value"])


_TRACE_KEEP = 8
_ERROR_PAGE_TEXT_MAX = 200


def describe_browser_failure(url: str, error_page_text: str | None, trace: list[str]) -> str:
    """One-line account of where a browser step ended, for a failure message.

    Only Chromium's own error page text is quoted (it names the network error or the HTTP status); the text of an
    application page never is, because it can be a credential page. The trace holds methods, statuses and paths only.
    """
    parts = [f"browser ended on {urlsplit(url).scheme}://{urlsplit(url).netloc}{urlsplit(url).path}"]
    if error_page_text is not None:
        parts.append("error page: " + " ".join(error_page_text.split())[:_ERROR_PAGE_TEXT_MAX])
    parts.append("last requests: " + ("; ".join(trace[-_TRACE_KEEP:]) or "none"))
    return " | ".join(parts)


def _watch_requests(page: Page) -> list[str]:
    trace: list[str] = []
    page.on("response", lambda r: trace.append(f"{r.request.method} {urlsplit(r.url).path} -> {r.status}"))
    page.on(
        "requestfailed",
        lambda r: trace.append(f"{r.method} {urlsplit(r.url).path} failed: {r.failure}"),
    )
    return trace


def browser_sign_in(page: Page, base_url: str, creds: Credentials, registry: SensitiveRegistry) -> None:
    from playwright.sync_api import expect

    trace = _watch_requests(page)
    page.goto(f"{base_url}/login")
    page.fill("#username", creds.username)
    page.fill("#password", creds.password)
    page.click("button[type=submit]")
    try:
        expect(page).to_have_title("Dashboard - Triggarr")
    except AssertionError as exc:
        error_page_text = page.inner_text("body") if page.url.startswith("chrome-error://") else None
        raise AssertionError(f"{exc}\n{describe_browser_failure(page.url, error_page_text, trace)}") from None
    _register_browser_cookies(page, registry)


def browser_save_settings_unchanged(page: Page, base_url: str) -> int:
    """Open Settings and save the form unchanged; return the status of the ``POST /settings`` response."""
    from playwright.sync_api import expect

    page.goto(f"{base_url}/settings")
    expect(page.locator("form#settings-form")).to_be_visible()

    def is_settings_post(response) -> bool:
        return response.request.method == "POST" and urlsplit(response.url).path.rstrip("/").endswith("/settings")

    with page.expect_response(is_settings_post) as response_info:
        page.get_by_role("button", name="Save Settings").click()
    status = response_info.value.status
    expect(page).to_have_url(f"{base_url}/settings")
    return status


def browser_sign_out(page: Page, base_url: str) -> None:
    from playwright.sync_api import expect

    page.get_by_role("button", name="Logout").click()
    expect(page).to_have_url(f"{base_url}/login")
    assert not any(cookie["name"] == SESSION_COOKIE for cookie in page.context.cookies())


def app_log_count(container_name: str, needle: str) -> int:
    """How many times ``needle`` appears in the container's log."""
    return stack.container_logs(container_name).count(needle)


def check_row_browser_flow(page: Page, env, creds: Credentials, registry: SensitiveRegistry) -> None:
    """Sign in, open Settings, save it unchanged, sign out; the app must not have refused anything as cross-site."""
    browser_sign_in(page, env.base_url, creds, registry)
    status = browser_save_settings_unchanged(page, env.base_url)
    assert status == 303, f"saving Settings unchanged answered {status}, expected the redirect back to Settings"
    browser_sign_out(page, env.base_url)
    blocked = app_log_count(env.app.name, _BLOCKED_LOG_LINE)
    assert blocked == 0, f"the application logged {blocked} {_BLOCKED_LOG_LINE} line(s) during a normal browser flow"


def check_row_secure_cookie(env, creds: Credentials, registry: SensitiveRegistry, *, expect_secure: bool) -> None:
    with http_client() as client:
        response = sign_in_response(client, env.base_url, creds)
    assert response.status_code in (302, 303), f"sign-in answered {response.status_code}"
    flags = session_cookie_flags(response, registry)
    for required in ("httponly", "samesite=lax", "path=/"):
        assert required in flags, f"session cookie attributes {sorted(flags)} lack {required}"
    assert ("secure" in flags) is expect_secure, (
        f"session cookie attributes {sorted(flags)}: Secure expected {expect_secure}"
    )


def _only_status(result: dict) -> int:
    assert result.get("errors") == 0, f"the second client could not reach the application: {result}"
    statuses = result["statuses"]
    assert len(statuses) == 1, f"expected one answer from the second client, got {statuses}"
    return int(next(iter(statuses)))


def check_limiter_buckets(env, net_client, *, client_url: str, expect_shared: bool) -> None:
    """Send the planned wrong sign-ins from the second client and from the host, and compare every answer.

    ``client_url`` is the sign-in address the second client uses on the environment's network. Run it in an
    environment where no wrong sign-in has been sent yet, or the counts start part-way.
    """
    plan = expected_limiter_sequence(expect_shared)
    client_args = ["--url", client_url, "--mode", "forms", "--count", "1"]
    if client_url.startswith("https://"):
        client_args.append("--insecure")

    def second_client() -> int:
        return _only_status(net_client.run(env.net, client_args))

    for position, expected in enumerate(plan.client_first, 1):
        got = second_client()
        assert got == expected, f"second client's first attempt {position}: expected {expected}, got {got}"
    with http_client() as client:
        for position, expected in enumerate(plan.runner, 1):
            got = wrong_sign_in(client, env.base_url).status_code
            assert got == expected, (
                f"runner attempt {position} of {len(plan.runner)}: expected {expected}, got {got} "
                f"({'shared' if expect_shared else 'separate'} allowance expected)"
            )
    for position, expected in enumerate(plan.client_last, 1):
        got = second_client()
        assert got == expected, f"second client's last attempt {position}: expected {expected}, got {got}"


def check_slash_redirect(env) -> None:
    """``GET <base>/login/`` redirects to ``<base>/login``, resolved against the address that was requested."""
    with http_client() as client:
        response = client.get(f"{env.base_url}/login/")
    assert 300 <= response.status_code < 400, f"/login/ answered {response.status_code}, expected a redirect"
    location = response.headers.get("location")
    assert location, "the redirect has no Location"
    resolved = urljoin(str(response.request.url), location)
    assert resolved == f"{env.base_url}/login", f"/login/ redirects to {resolved}, expected {env.base_url}/login"


def check_cross_site_refused(env, creds: Credentials) -> None:
    """A sign-in from another origin, and one marked cross-site with no origin, are both refused with 403."""
    with http_client() as client:
        foreign_origin = sign_in_response(client, env.base_url, creds, extra_headers={"Origin": "https://attacker.example"})
        assert foreign_origin.status_code == 403, f"foreign Origin answered {foreign_origin.status_code}"
        cross_site = sign_in_response(
            client, env.base_url, creds, extra_headers={"Origin": None, "Sec-Fetch-Site": "cross-site"}
        )
        assert cross_site.status_code == 403, f"Sec-Fetch-Site cross-site answered {cross_site.status_code}"


def new_api_key(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> ApiKey:
    """Regenerate the key through the product on the application's own address and return it wrapped.

    The key is registered before anything else can see it, and the wrapper keeps it out of failure reports.
    """
    from tests.e2e.conftest import ApiKey

    cookie = checks.login(app.direct_url, creds.username, creds.password)
    registry.register(cookie)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{app.direct_url}/settings/api-key/regenerate", headers={"Cookie": f"{SESSION_COOKIE}={cookie}"}
        )
    assert response.status_code == 200, f"regenerating the key answered {response.status_code}"
    match = _KEY_IN_HTML.search(response.text)
    assert match, "the regenerated key was not shown in the answer"
    key = match.group(1)
    registry.register(key)
    return ApiKey(key)


def wrong_api_key(key: ApiKey) -> ApiKey:
    """A key of the right shape that is certainly not ``key``, chosen without comparing values in an assert."""
    from tests.e2e.conftest import ApiKey

    return ApiKey(("1" if key.value.startswith("0") else "0") * 32)
