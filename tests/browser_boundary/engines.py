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

# Every engine must contribute at least this many passing results.
MIN_TESTS_PER_ENGINE: int = 6

# Engine name -> the Phase 95 check that will settle it,
# e.g. "COMPAT-01 (browser flows on the built image, run in webkit)".
ENGINES_WITHOUT_CI_EVIDENCE: dict[str, str] = {}
