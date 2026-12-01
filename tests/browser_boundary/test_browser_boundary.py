"""What real browser engines send and enforce against the real server (verdict rows R1, R1b, R5, R6a)."""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.browser_boundary.conftest import OtherSite, Target, sign_in

# (engine, test name) -> one sentence describing a genuinely different observed behavior (D-06).
# Only that engine's assertion expects the observed value; the verdict row then stays "needs deployment evidence".
ENGINE_DEVIATIONS: dict[tuple[str, str], str] = {}

_VIOLATION_HOOK = """
window.__violations = [];
document.addEventListener('securitypolicyviolation', e => window.__violations.push(e.violatedDirective));
"""


def _watch_responses(page: Any) -> list[tuple[str, str, int]]:
    seen: list[tuple[str, str, int]] = []
    page.on("response", lambda r: seen.append((r.request.method, r.url, r.status)))
    return seen


def _cross_site_post(page: Any, target: Target, other: OtherSite, path: str) -> tuple[dict[str, Any], int]:
    seen = _watch_responses(page)
    page.goto(f"{other.url}{path}")
    record = target.wait_for("POST", "/login")
    page.wait_for_load_state("load")
    statuses = [s for m, u, s in seen if m == "POST" and u.startswith(target.url)]
    assert statuses, "browser received no response to the cross-site POST"
    return record, statuses[0]


def test_r1_cross_site_post_carries_origin_and_is_rejected(page, target, other_site):
    """R1: a cross-site form POST carries Origin and the server answers 403."""
    record, status = _cross_site_post(page, target, other_site, "/post-form")
    assert record["headers"].get("origin") == other_site.url
    assert status == 403


def test_r1_origin_present_even_without_referrer(page, target, other_site):
    """R1: with the Referer suppressed the engine still sends Origin (serialized as "null"); the server rejects it."""
    record, status = _cross_site_post(page, target, other_site, "/post-form-no-referrer")
    assert record["headers"].get("origin") == "null"
    assert "referer" not in record["headers"]
    assert status == 403


def test_r1b_cross_site_post_has_sec_fetch_site_cross_site(page, target, other_site):
    """R1b: observed Sec-Fetch-Site on the cross-site POST is cross-site, for both page variants."""
    record, _ = _cross_site_post(page, target, other_site, "/post-form")
    assert record["headers"].get("sec-fetch-site") == "cross-site"
    target.clear()
    record, _ = _cross_site_post(page, target, other_site, "/post-form-no-referrer")
    assert record["headers"].get("sec-fetch-site") == "cross-site"


def test_same_origin_baseline_sign_in_and_htmx(page, target):
    """R1b baseline: same-site sign-in and an htmx request are same-origin and succeed."""
    sign_in(page, target)
    login = target.find("POST", "/login")[0]
    assert login["headers"].get("sec-fetch-site") == "same-origin"
    assert login["headers"].get("origin") == target.url
    page.goto(f"{target.url}/")
    pill = target.wait_for("GET", "/partials/connection-pill")
    assert pill["headers"].get("sec-fetch-site") == "same-origin"
    assert pill["headers"].get("hx-request") == "true"
    response = page.request.get(f"{target.url}/partials/connection-pill")
    assert response.status == 200


def test_r5_session_cookie_flags_and_samesite_lax(page, target, other_site):
    """R5: HttpOnly, SameSite=Lax, not Secure over HTTP; withheld cross-site POST, sent on top-level GET."""
    sign_in(page, target)
    cookies = {c["name"]: c for c in page.context.cookies()}
    session = cookies["triggarr_session"]
    assert session["httpOnly"] is True
    assert session["sameSite"] == "Lax"
    assert session["secure"] is False

    target.clear()
    record, status = _cross_site_post(page, target, other_site, "/post-form")
    assert "triggarr_session" not in record["headers"].get("cookie", "")
    assert status == 403

    target.clear()
    page.goto(f"{other_site.url}/link")
    page.click("#go")
    record = target.wait_for("GET", "/")
    assert "triggarr_session" in record["headers"].get("cookie", "")


def test_r6a_csp_blocks_unnonced_inline_script(page, target):
    """R6a: no violations on real pages; an un-nonced inline script is blocked and reported."""
    page.add_init_script(_VIOLATION_HOOK)
    page.goto(f"{target.url}/login")
    assert page.evaluate("window.__violations") == []
    sign_in(page, target)
    for path in ("/", "/settings"):
        response = page.goto(f"{target.url}{path}")
        assert response is not None and response.status == 200, path
        page.wait_for_load_state("load")
        assert page.evaluate("window.__violations") == [], path
    page.evaluate(
        "window.__ran = false; window.__violations = [];"
        "const s = document.createElement('script'); s.textContent = 'window.__ran = true';"
        "document.body.appendChild(s);"
    )
    page.wait_for_function("window.__violations.length > 0")
    violations = page.evaluate("window.__violations")
    assert violations and all(v.startswith("script-src") for v in violations)
    assert page.evaluate("window.__ran") is False


def test_r6a_page_cannot_be_framed_by_another_site(page, target, other_site):
    """R6a framing: the login form does not render inside a frame on another site."""
    page.goto(f"{other_site.url}/frame")
    target.wait_for("GET", "/login")
    # A blocked frame has no usable document in some engines, so only a bounded wait is safe here.
    with pytest.raises(PlaywrightTimeoutError):
        page.frame_locator("#f").locator("#password").wait_for(state="attached", timeout=2000)
