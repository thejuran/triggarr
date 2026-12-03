# 95-03 hand-off after Task 2

HANDOFF: tasks 1 and 2 committed
HANDOFF_HEAD: 72b3050c8bd9e5c54c5e67aa8b1b71caa848abc0

Commits made by this plan so far:

- 62c272be test(95-03): compat package rules
- 2e79ab00 feat(95-03): compat package and pinned proxy images
- f93c6eed test(95-03): environments are isolated and torn down in order
- 72b3050c feat(95-03): isolated compat environments and capture-safe fixtures

Notes for the executor that runs Task 3:

- `tests/compat/envs.py` also exposes `open_net(compat)` (network plus stand-in) and `open_app_on(compat, net, ...)`; `open_app` composes them. Both accept an optional `on_container` callback.
- Failure logs: `tests/compat/conftest.py` wraps the imported `pytest_runtest_makereport` and appends redacted container logs (last 200 lines) to a failing report, from environments alive at that moment.
- `docs/reverse-proxy/` does not exist yet; it is only needed by proxy rows (later plans), not the direct row.
- Fast checks and the full default suite (4733 passed, 1 skipped) were green at the head above. No Docker-backed run has happened yet, as no test module exists in tests/compat.

RESUMED: 2026-12-02 22:11, fresh executor
