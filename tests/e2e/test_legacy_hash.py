"""Browser sign-in and sign-out from a settings file written by the released v2.14.0 image."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import Credentials, SensitiveRegistry, TriggarrContainer

pytestmark = pytest.mark.credential_pages


def test_legacy_hash_login_and_logout(
    page: Page,
    legacy_container: TriggarrContainer,
    legacy_credentials: Credentials,
    sensitive_registry: SensitiveRegistry,
) -> None:
    """The pre-v2.15 account signs in to the dashboard and signs out to /login with no session left."""
    page.goto(f"{legacy_container.url}/login")
    page.fill("#username", legacy_credentials.username)
    page.fill("#password", legacy_credentials.password)
    page.click("button[type=submit]")

    expect(page).to_have_title("Dashboard - Triggarr")
    for cookie in page.context.cookies():
        if cookie["name"] == "triggarr_session":
            sensitive_registry.register(cookie["value"])

    page.get_by_role("button", name="Logout").click()

    expect(page).to_have_url(re.compile(r"/login$"))
    assert not any(cookie["name"] == "triggarr_session" for cookie in page.context.cookies())
