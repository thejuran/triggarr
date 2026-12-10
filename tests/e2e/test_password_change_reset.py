"""Browser password change and password reset, for a fresh account and a pre-v2.15 account.

Both flows are checked the way a person experiences them: the form is submitted, the person signs out or
arrives in a new browser, the old password is refused and the new one reaches the dashboard.
"""

from __future__ import annotations

import re
import secrets

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.conftest import Credentials, SensitiveRegistry, TriggarrContainer, read_reset_token

pytestmark = pytest.mark.credential_pages


@pytest.fixture(params=["fresh", "legacy"])
def account(request: pytest.FixtureRequest) -> tuple[TriggarrContainer, Credentials]:
    """The container and sign-in details of a fresh v2.15 account or one whose hash predates v2.15."""
    if request.param == "fresh":
        return request.getfixturevalue("admin_container"), request.getfixturevalue("credentials")
    return request.getfixturevalue("legacy_container"), request.getfixturevalue("legacy_credentials")


def _register_session_cookie(page: Page, registry: SensitiveRegistry) -> None:
    for cookie in page.context.cookies():
        if cookie["name"] == "triggarr_session":
            registry.register(cookie["value"])


def _sign_in(page: Page, url: str, username: str, password: str) -> None:
    page.goto(f"{url}/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("button[type=submit]")


def _assert_refused(browser: Browser, url: str, username: str, password: str) -> None:
    context = browser.new_context()
    try:
        page = context.new_page()
        _sign_in(page, url, username, password)
        expect(page.get_by_text("Invalid username or password")).to_be_visible()
        expect(page).to_have_url(re.compile(r"/login$"))
        assert not any(cookie["name"] == "triggarr_session" for cookie in context.cookies())
    finally:
        context.close()


def _assert_accepted(browser: Browser, url: str, username: str, password: str, registry: SensitiveRegistry) -> None:
    context = browser.new_context()
    try:
        page = context.new_page()
        _sign_in(page, url, username, password)
        expect(page).to_have_title("Dashboard - Triggarr")
        _register_session_cookie(page, registry)
    finally:
        context.close()


def test_password_change(
    page: Page,
    browser: Browser,
    account: tuple[TriggarrContainer, Credentials],
    sensitive_registry: SensitiveRegistry,
) -> None:
    """A signed-in person changes their password; the old one stops working and the new one works."""
    container, creds = account
    new_password = secrets.token_urlsafe(18)
    sensitive_registry.register(new_password)

    _sign_in(page, container.url, creds.username, creds.password)
    expect(page).to_have_title("Dashboard - Triggarr")
    _register_session_cookie(page, sensitive_registry)

    page.goto(f"{container.url}/settings")
    form = page.locator("#password-section")
    form.locator("input[name=current_password]").fill(creds.password)
    form.locator("input[name=new_password]").fill(new_password)
    form.locator("input[name=confirm_password]").fill(new_password)
    form.get_by_role("button", name="Change Password").click()
    expect(form.get_by_text("Password updated")).to_be_visible()
    _register_session_cookie(page, sensitive_registry)

    page.get_by_role("button", name="Logout").click()
    expect(page).to_have_url(re.compile(r"/login$"))

    _assert_refused(browser, container.url, creds.username, creds.password)
    _assert_accepted(browser, container.url, creds.username, new_password, sensitive_registry)


def test_password_reset(
    page: Page,
    browser: Browser,
    account: tuple[TriggarrContainer, Credentials],
    sensitive_registry: SensitiveRegistry,
) -> None:
    """A person who forgot their password resets it with the token from the config folder."""
    container, creds = account
    new_password = secrets.token_urlsafe(18)
    sensitive_registry.register(new_password)

    page.goto(f"{container.url}/reset/request")
    page.get_by_role("button", name="Request Reset Token").click()
    # The token is also written to the container log on purpose, so register it the moment it exists,
    # before any later step can fail and save that log as evidence.
    try:
        expect(page.get_by_role("link", name="Enter reset token")).to_be_visible()
    finally:
        token = read_reset_token(container.name, sensitive_registry)

    page.goto(f"{container.url}/reset/confirm")
    page.fill("#token", token)
    page.fill("#new_password", new_password)
    page.fill("#confirm_password", new_password)
    page.get_by_role("button", name="Reset Password").click()
    expect(page.get_by_text("Invalid or expired reset token")).to_have_count(0)
    page.wait_for_load_state()
    _register_session_cookie(page, sensitive_registry)

    _assert_refused(browser, container.url, creds.username, creds.password)
    _assert_accepted(browser, container.url, creds.username, new_password, sensitive_registry)
