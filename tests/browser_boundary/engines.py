"""Which browser engines the boundary suite covers, and the committed record of any that cannot run in CI.

D-06 fallback (owner decision OD-3). The suite must produce evidence from every engine in ``ENGINES``.
If an engine genuinely cannot run in CI, it is added to ``ENGINES_WITHOUT_CI_EVIDENCE`` together with the
Phase 95 check that will settle it. The job then passes without that engine, and every verdict row that
depends on browsers stays at "needs deployment evidence" naming that check. The entry is removed again as
soon as the engine runs. An engine that cannot run and is not recorded fails the job; so does a recorded
engine that can run again.

This module imports nothing from Playwright so ordinary tests can import it.
"""

from __future__ import annotations

ENGINES: tuple[str, ...] = ("chromium", "firefox", "webkit")

# Every one of these tests must pass in every engine that runs; a count of passes is not enough, because
# a filtered-out test would leave the count looking complete (Greptile 4764909830).
# tests/test_browser_boundary_runner.py checks this list against the suite's test functions.
EXPECTED_TESTS: tuple[str, ...] = (
    "test_r1_cross_site_post_carries_origin_and_is_rejected",
    "test_r1_origin_present_even_without_referrer",
    "test_r1b_cross_site_post_has_sec_fetch_site_cross_site",
    "test_same_origin_baseline_sign_in_and_htmx",
    "test_r5_session_cookie_flags_and_samesite_lax",
    "test_r6a_csp_blocks_unnonced_inline_script",
    "test_r6a_page_cannot_be_framed_by_another_site",
)

# Engine name -> the Phase 95 check that will settle it,
# e.g. "COMPAT-01 (browser flows on the built image, run in webkit)".
ENGINES_WITHOUT_CI_EVIDENCE: dict[str, str] = {}
