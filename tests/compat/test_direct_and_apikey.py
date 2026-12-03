"""Non-browser clients on the shipped image: API key, Basic, and the scheduler during a sign-in burst.

These clients are deliberately not browser-style: they send no Origin, no Referer and no fetch metadata. Every
test here renders or sends credentials, so the whole module is marked credential_pages. The API key is read
through the product, registered with the sensitive-value registry at once, and never printed or asserted by
value.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import httpx
import pytest

from tests.compat import flows
from tests.compat.envs import CompatApp, CompatSession, open_app
from tests.e2e.conftest import Credentials, SensitiveRegistry
from tests.harness import checks

pytestmark = pytest.mark.credential_pages

_KEY_IN_HTML = re.compile(r'value="([0-9a-f]{32})"')
_STATE_CHANGE = {"auth_method": "Forms"}


def _cookie_header(cookie: str) -> dict[str, str]:
    return {"Cookie": f"{flows.SESSION_COOKIE}={cookie}"}


def _sign_in(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> str:
    cookie = checks.login(app.direct_url, creds.username, creds.password)
    registry.register(cookie)
    return cookie


def _new_api_key(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> str:
    """Regenerate the key through the product and return it, registered before anything else can see it."""
    cookie = _sign_in(app, creds, registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(f"{app.direct_url}/settings/api-key/regenerate", headers=_cookie_header(cookie))
    assert response.status_code == 200, f"regenerating the key answered {response.status_code}"
    match = _KEY_IN_HTML.search(response.text)
    assert match, "the regenerated key was not shown in the answer"
    key = match.group(1)
    registry.register(key)
    return key


def _switch_to_basic(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> None:
    """Switch the application to Basic through the product and confirm the challenge is in force."""
    cookie = _sign_in(app, creds, registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{app.direct_url}/settings/security", data={"auth_method": "Basic"}, headers=_cookie_header(cookie)
        )
        assert response.status_code == 303, f"switching to Basic answered {response.status_code}"
        challenge = client.get(f"{app.direct_url}/")
    assert challenge.status_code == 401
    assert challenge.headers.get("www-authenticate", "").startswith("Basic"), "Basic mode is not in force"


@pytest.fixture(scope="module")
def key_app(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> Iterator[CompatApp]:
    with open_app(compat_stack, credentials, sensitive_registry, trusted=False) as app:
        yield app


@pytest.fixture(scope="module")
def api_key(key_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry) -> str:
    return _new_api_key(key_app, credentials, sensitive_registry)


@pytest.fixture(scope="module")
def basic_app(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> Iterator[CompatApp]:
    with open_app(compat_stack, credentials, sensitive_registry, trusted=False) as app:
        _switch_to_basic(app, credentials, sensitive_registry)
        yield app


def test_api_key_read_without_origin_or_referer(key_app: CompatApp, api_key: str) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.get(f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": api_key})
    assert response.status_code == 200, f"a valid key answered {response.status_code}"


def test_api_key_state_change_without_origin_or_referer(key_app: CompatApp, api_key: str) -> None:
    """A state-changing request with only the key (no cookie, Origin or Referer) is accepted."""
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{key_app.direct_url}/settings/security", data=_STATE_CHANGE, headers={"X-Api-Key": api_key}
        )
    assert response.status_code == 303, f"a valid key on a state-changing request answered {response.status_code}"
    assert response.headers.get("location", "").endswith("/settings"), response.headers.get("location")
    blocked = flows.app_log_count(key_app.name, "cross_site_request_blocked")
    assert blocked == 0, f"the application logged {blocked} cross_site_request_blocked line(s) for a key client"


def test_wrong_api_key_is_not_accepted(key_app: CompatApp, api_key: str) -> None:
    """A wrong key is refused: 401 to a client, a redirect to the sign-in page for a browser-style Accept."""
    wrong = ("0" if not api_key.startswith("0") else "1") * 32
    assert wrong != api_key
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        as_client = client.get(f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": wrong})
        as_browser = client.get(
            f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": wrong, "Accept": "text/html"}
        )
        state_change = client.post(
            f"{key_app.direct_url}/settings/security", data=_STATE_CHANGE, headers={"X-Api-Key": wrong}
        )
    assert as_client.status_code == 401, f"a wrong key answered {as_client.status_code}"
    assert as_browser.status_code == 302, f"a wrong key with a browser Accept answered {as_browser.status_code}"
    assert as_browser.headers.get("location", "").startswith("/login?next="), as_browser.headers.get("location")
    assert state_change.status_code == 401, f"a wrong key on a state change answered {state_change.status_code}"


def test_basic_valid_credentials_get_200(
    basic_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.get(f"{basic_app.direct_url}/", auth=(credentials.username, credentials.password))
    assert response.status_code == 200, f"valid Basic credentials answered {response.status_code}"
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{flows.SESSION_COOKIE}="):
            sensitive_registry.register(header.partition("=")[2].partition(";")[0])


def test_basic_invalid_credentials_get_401_with_challenge(basic_app: CompatApp, credentials: Credentials) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        wrong = client.get(f"{basic_app.direct_url}/", auth=(credentials.username, flows.WRONG_PASSWORD))
        missing = client.get(f"{basic_app.direct_url}/")
    for name, response in (("a wrong password", wrong), ("no credentials", missing)):
        assert response.status_code == 401, f"{name} answered {response.status_code}"
        assert response.headers.get("www-authenticate", "").startswith("Basic"), f"{name}: no Basic challenge"


def test_basic_state_change_without_origin_or_referer(
    basic_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Valid Basic credentials on a state-changing request, with no Origin or Referer, are accepted."""
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{basic_app.direct_url}/settings/security",
            data={"auth_method": "Basic"},
            auth=(credentials.username, credentials.password),
        )
    assert response.status_code == 303, f"a state change with valid Basic credentials answered {response.status_code}"
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{flows.SESSION_COOKIE}="):
            sensitive_registry.register(header.partition("=")[2].partition(";")[0])
    blocked = flows.app_log_count(basic_app.name, "cross_site_request_blocked")
    assert blocked == 0, f"the application logged {blocked} cross_site_request_blocked line(s) for a Basic client"


def test_basic_limit_is_in_force(
    app_factory, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Ten wrong Basic attempts with the configured account name are 401; the eleventh is refused with 429."""
    app = app_factory.start(trusted=False)
    _switch_to_basic(app, credentials, sensitive_registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        answers = [
            client.get(f"{app.direct_url}/", auth=(credentials.username, flows.WRONG_PASSWORD)).status_code
            for _ in range(flows.SIGN_IN_LIMIT + 1)
        ]
    assert answers == [401] * flows.SIGN_IN_LIMIT + [429], answers
