"""Shared test fixtures and factory functions for Triggarr tests."""

from __future__ import annotations

import os

import pytest

from triggarr.models.config import GeneralConfig, InstanceConfig, Settings
from triggarr.state import TriggarrState, _default_state
from triggarr.web.middleware import AuthMiddleware
from triggarr.web.rate_limit import reset_boundary_state
from triggarr.web.routes import _reset_rate_limiter

# The browser suite under tests/e2e runs only in the browser-e2e CI job,
# against a live container of the exact shipped image (TRIGGARR_E2E_IMAGE).
# When that env var is unset -- the default unit-test run -- tests/e2e is
# excluded from collection entirely rather than silently skipped, so a
# run of `pytest tests/e2e` without it collects nothing and pytest exits
# non-zero (D-12: no silent skip).
collect_ignore: list[str] = [] if os.environ.get("TRIGGARR_E2E_IMAGE") else ["e2e"]

# The three-engine suite under tests/browser_boundary runs only through the evidence runner (the
# browser-boundary CI job, `python -m tests.browser_boundary.run_engines`) or with TRIGGARR_BROWSER_BOUNDARY
# set. Otherwise it is excluded from collection rather than skipped, so it can never look like a pass (D-06).
if not os.environ.get("TRIGGARR_BROWSER_BOUNDARY"):
    collect_ignore.append("browser_boundary")

# The compatibility suite under tests/compat runs the shipped image behind real reverse proxies, so like
# tests/e2e it needs TRIGGARR_E2E_IMAGE. Without it the directory is excluded from collection rather than
# skipped, so a default run can never look as if the matrix passed (D-12: no silent skip).
if not os.environ.get("TRIGGARR_E2E_IMAGE"):
    collect_ignore.append("compat")


@pytest.fixture(autouse=True)
def _reset_disabled_warned():
    """Reset AuthMiddleware._disabled_warned_at before each test to avoid order-dependent failures."""
    AuthMiddleware._disabled_warned_at = 0.0
    yield
    AuthMiddleware._disabled_warned_at = 0.0


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    """Reset rate limiter state before each test to prevent order dependency."""
    _reset_rate_limiter()
    yield
    _reset_rate_limiter()


@pytest.fixture(autouse=True)
def _reset_boundary_state():
    """Reset the Basic limiter and warning throttles before and after each test."""
    reset_boundary_state()
    yield
    reset_boundary_state()


def make_settings(
    radarr_url: str = "http://radarr:7878",
    radarr_enabled: bool = True,
    radarr_api_key: str = "radarr-test-key",
    sonarr_url: str = "http://sonarr:8989",
    sonarr_enabled: bool = True,
    sonarr_api_key: str = "sonarr-test-key",
    lidarr_url: str = "http://lidarr:8686",
    lidarr_enabled: bool = True,
    lidarr_api_key: str = "lidarr-test-key",
    search_missing_count: int = 5,
    search_cutoff_count: int = 5,
    search_interval: int = 30,
    general: GeneralConfig | None = None,
) -> Settings:
    """Build a Settings instance with sensible test defaults.

    Accepts keyword overrides for any field.  Default: all apps enabled
    with service-name URLs and dummy API keys.  Uses dict-based radarr/sonarr/lidarr
    with a "Default" instance name.
    """
    return Settings(
        general=general or GeneralConfig(),
        radarr={"Default": InstanceConfig(
            url=radarr_url,
            api_key=radarr_api_key,
            enabled=radarr_enabled,
            search_missing_count=search_missing_count,
            search_cutoff_count=search_cutoff_count,
            search_interval=search_interval,
        )},
        sonarr={"Default": InstanceConfig(
            url=sonarr_url,
            api_key=sonarr_api_key,
            enabled=sonarr_enabled,
            search_missing_count=search_missing_count,
            search_cutoff_count=search_cutoff_count,
            search_interval=search_interval,
        )},
        lidarr={"Default": InstanceConfig(
            url=lidarr_url,
            api_key=lidarr_api_key,
            enabled=lidarr_enabled,
            search_missing_count=search_missing_count,
            search_cutoff_count=search_cutoff_count,
            search_interval=search_interval,
        )},
    )


def default_state(settings: Settings | None = None) -> TriggarrState:
    """Return a fresh default application state.

    Re-exports ``_default_state()`` from ``triggarr.state`` so test files
    do not need to import internal helpers directly.

    Args:
        settings: Optional Settings instance.  When provided, the returned
            state contains per-instance entries for every configured instance.
    """
    return _default_state(settings)
