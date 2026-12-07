"""Web UI routes for Triggarr dashboard and settings.

Provides the main dashboard page with htmx-polling app cards and search log,
a config editor with masked API keys and hot-reload, a search-now trigger,
and partial endpoints for htmx fragment updates.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import hashlib
import html
import json
import os
import re
import secrets
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite
import httpx
import jinja2
import pydantic
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from loguru import logger
from pydantic import SecretStr

from triggarr.attribution import get_attribution_disclosure
from triggarr.auth import (
    COOKIE_MAX_AGE,
    PasswordCheckAborted,
    generate_api_key,
    generate_reset_token,
    generate_session_secret,
    hash_password_async,
    sign_session,
    validate_session,
    verify_password_async,
)
from triggarr.changelog import read_changelog
from triggarr.clients.base import ArrClient, Tag
from triggarr.clients.lidarr import LidarrClient
from triggarr.clients.radarr import RadarrClient
from triggarr.clients.sonarr import SonarrClient
from triggarr.config import _atomic_toml_write, _settings_to_dict, load_settings, new_instance_id
from triggarr.db import (
    close_out_removed_instance_searches,
    get_dashboard_stats,
    get_recent_searches,
    get_search_history,
    is_connection_retired,
    replace_retired_connection,
)
from triggarr.log_buffer import log_buffer
from triggarr.logging import setup_logging
from triggarr.models.config import APP_TYPES, AuthConfig, InstanceConfig
from triggarr.models.config import Settings as SettingsModel
from triggarr.search.engine import (
    _sanitize_exc,
    refresh_lidarr_counts,
    refresh_radarr_counts,
    refresh_sonarr_counts,
)
from triggarr.search.outcome import cycle_view
from triggarr.search.scheduler import (
    _TAG_CACHE_TTL_SECONDS,
    _cached_tags_cover_config,
    _revalidate_queued_instance,
    _run_one_cycle,
    make_search_job,
)
from triggarr.startup import collect_secrets
from triggarr.state import _default_instance_state, save_state
from triggarr.version import get_display_version
from triggarr.web import credential_basis
from triggarr.web.disconnect import watch_client_disconnect
from triggarr.web.rate_limit import AttemptLimiter, AttemptReservation
from triggarr.web.security import https_page_seen_as_http, is_secure_request
from triggarr.web.urls import app_path
from triggarr.web.validation import safe_float, safe_int, safe_log_level, validate_arr_url, validate_instance_name

_PKG_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = _PKG_DIR / "templates"
STATIC_DIR = _PKG_DIR / "static"

_jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=True,
)


def _csp_nonce_processor(request: Request) -> dict[str, str]:
    """SEC-01 D-02: Expose the per-request CSP nonce to Jinja templates as {{ csp_nonce }}.

    The middleware (SecurityHeadersMiddleware in triggarr/web/middleware.py) sets
    request.state.csp_nonce BEFORE call_next. The empty-string default protects
    against renders where the middleware did not run (e.g. error pages rendered
    before middleware mounts) — `<script nonce="">` would be inert, which is the
    correct fail-closed behavior.

    MUST be sync def per FastAPI docs (async context_processors are unsupported).
    """
    return {"csp_nonce": getattr(request.state, "csp_nonce", "")}


templates = Jinja2Templates(env=_jinja_env, context_processors=[_csp_nonce_processor])
templates.env.globals["triggarr_version"] = get_display_version()
# Shared mutable dict for update info. The scheduler lifespan assigns this
# same object to app.state.update_info so both sides share it without
# the scheduler needing to import from routes.
update_info: dict = {}
templates.env.globals["update_info"] = update_info
# Shared mutable dict for auth display state. Plan 03's route handlers populate it
# from settings on startup and after config changes. Templates use auth_state.active
# for conditional logout link visibility (D-11).
auth_state: dict = {"active": False}
templates.env.globals["auth_state"] = auth_state
# In-app addresses in pages are paths on the page's own origin (see triggarr/web/urls.py).
templates.env.globals["app_path"] = app_path


def _runtime_config_dir(request: Request) -> Path:
    """Return the active runtime config directory for route-level sidecar files."""
    return Path(request.app.state.config_path).parent


def _sync_auth_state(settings: SettingsModel) -> None:
    """Update auth_state dict for template conditional rendering (D-11)."""
    auth_state["active"] = settings.auth.method in ("Forms", "Basic") and not settings.auth.needs_setup
    auth_state["method"] = settings.auth.method


def _relative_time_filter(iso_timestamp: str) -> str:
    """Jinja2 filter: ISO timestamp string -> 'Just now' / '3m ago' style."""
    if not iso_timestamp:
        return ""
    try:
        dt = datetime.fromisoformat(iso_timestamp)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
    except (ValueError, TypeError):
        return iso_timestamp[:19].replace("T", " ")
    return _relative_time(dt, short_threshold=True)


def _relative_time(dt: datetime | None, *, short_threshold: bool = False) -> str:
    """Format a datetime as a short relative string (e.g. '2s ago', '1m ago').

    When *short_threshold* is True, deltas under 10 seconds return 'Just now'.
    """
    if dt is None:
        return "never"
    delta = datetime.now(UTC) - dt
    seconds = int(delta.total_seconds())
    if seconds < 0 or (short_threshold and seconds < 10):
        return "Just now"
    if seconds < 60:
        return f"{seconds}s ago"
    elif seconds < 3600:
        return f"{seconds // 60}m ago"
    elif seconds < 86400:
        return f"{seconds // 3600}h ago"
    else:
        return f"{seconds // 86400}d ago"


templates.env.filters["relative_time"] = _relative_time_filter


def _exact_time_filter(iso_timestamp: str | None) -> str:
    """Jinja2 filter: ISO timestamp string -> exact 'YYYY-MM-DD HH:MM:SS UTC' hover tooltip."""
    if not iso_timestamp:
        return ""
    try:
        dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        dt = dt.astimezone(UTC)
    except (ValueError, TypeError):
        return iso_timestamp[:19].replace("T", " ")
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


templates.env.filters["exact_time"] = _exact_time_filter
router = APIRouter()

SEARCH_RATE_LIMIT_SECONDS = 10
RESET_REQUEST_RATE_LIMIT_SECONDS = 60  # Prevent log/file flooding (~1 mint/min)
RESET_CONFIRM_RATE_LIMIT_SECONDS = 5   # Throttle token-guessing attempts

# D-01: the in-app log viewer's rendering of a reset-token mint. Retrieval
# instructions only -- never a token value, never a "[hidden]"/"[REDACTED]" marker.
RESET_MINT_VIEWER_MESSAGE = (
    "Password reset requested. Retrieve the token from the server logs "
    "(Docker: docker logs) or reset-token.txt in the config directory."
)



def _sanitize_card_id(raw: str) -> str:
    """Sanitize a string for use as an HTML id / CSS selector target.

    Replaces any character that is not alphanumeric, hyphen, or underscore
    with a hyphen.  This prevents CSS selector injection when instance names
    contain dots, hashes, spaces, or other special characters.

    Args:
        raw: Raw string (e.g. "radarr-My.Instance#1").

    Returns:
        Sanitized string safe for use as an HTML id attribute.
    """
    return re.sub(r"[^a-zA-Z0-9_-]", "-", raw)


def _format_duration(seconds: float | None) -> str:
    """Format a duration in seconds as a human-readable string.

    Args:
        seconds: Duration in seconds, or None if no data.

    Returns:
        "---" if None, "< 1m" if < 60, "{X}m" if < 3600, "{X}h {Y}m" otherwise.
    """
    if seconds is None:
        return "---"
    if seconds < 60:
        return "< 1m"
    minutes = int(seconds // 60)
    if seconds < 3600:
        return f"{minutes}m"
    hours = minutes // 60
    remaining_minutes = minutes % 60
    return f"{hours}h {remaining_minutes}m"


def _safe_next_url(next_param: str | None, root_path: str = "") -> str:
    """Validate ?next= param, rejecting open redirects. Returns safe URL or the app root.

    Rejects absolute URLs (http/https), protocol-relative URLs (//),
    backslash URLs, and paths not starting with '/'. Checks both raw and
    percent-decoded forms to prevent bypass via URL encoding.

    When the app is served under a sub-path (``root_path``), the value must also equal the
    sub-path or continue with ``/`` after it, and must not contain a ``..`` path segment in its
    raw, once-decoded or twice-decoded form; otherwise the fallback is ``<root_path>/``. With an
    empty ``root_path`` the fallback is ``/`` and no extra rule applies.
    """
    from urllib.parse import unquote

    root_path = root_path.rstrip("/")
    fallback = f"{root_path}/"
    if not next_param:
        return fallback
    # Check both raw and decoded forms to prevent percent-encoding bypass
    decoded = unquote(next_param)
    fully_decoded = unquote(decoded)
    for value in (next_param, decoded, fully_decoded):
        if value.startswith(("http://", "https://", "//")):
            return fallback
        if "\\" in value:
            return fallback
        if "\x00" in value:
            return fallback
    if not next_param.startswith("/"):
        return fallback
    if root_path:
        if next_param != root_path and not next_param.startswith(root_path + "/"):
            return fallback
        # Judge only the path: split off the query/fragment at the RAW '?'/'#' only -- an encoded
        # %23/%3F is still a path character in the real URL, so splitting a decoded value there
        # would hide the ".." segments after it. In the decoded forms, '?' and '#' also end a
        # segment, so "..#x" and "..?x" are still treated as a ".." segment.
        path = re.split(r"[?#]", next_param, maxsplit=1)[0]
        for value in (path, unquote(path), unquote(unquote(path))):
            if ".." in re.split(r"[/?#]", value):
                return fallback
    return next_param


@router.get("/health")
async def health() -> JSONResponse:
    """Health check endpoint for uptime monitors."""
    return JSONResponse({"status": "ok"})


# Queues whose card denominator is a stamped scoped count -- mirrors the
# engine's _stamp_scoped_counts call sites. Radarr/Lidarr cutoff denominators
# are the raw cutoff_count, which is never stamped.
_STAMPED_SCOPED_FIELDS: dict[str, tuple[str, ...]] = {
    "radarr": ("missing",),
    "sonarr": ("missing", "cutoff"),
    "lidarr": ("missing",),
}


def _scoped_count_unknown(
    app_state: dict,
    *,
    configured_tags: dict[str, str | None] | None = None,
    stamped_fields: tuple[str, ...] = ("missing", "cutoff"),
) -> dict[str, bool]:
    """Decide whether missing/cutoff progress counts must show as unknown (Phase 79 D-05/OQ1).

    A tag-scoped queue whose tag is unresolved must never show the unscoped
    whole-library count. Legacy (pre-upgrade) scoped counts carry no provenance
    stamp and may have been computed fail-open, so they are not trusted; a kept
    count is trusted only when it was computed under the same tag that is now
    unresolved.

    When ``configured_tags`` is given (the card route passes the instance's
    current config), a queue in ``stamped_fields`` with a configured tag --
    resolved or not -- shows its saved scoped count only if it is stamped with
    that tag and is a number; the check runs before any unresolved marker, so
    a stale marker for a previous tag never vouches for the new one. A count
    computed under a previous tag, a legacy unstamped count, or a count cleared
    by a refresh data fault stays unknown (never the raw whole-library
    fallback) until a cycle or refresh recomputes it.

    Everything read here comes from persisted state.json (possibly legacy or
    tampered) and is validated before use -- never trusted by shape.
    """
    unresolved: dict[str, str] = {}
    raw_unresolved = app_state.get("unresolved_tag_scopes")
    if isinstance(raw_unresolved, dict):
        for field in ("missing", "cutoff"):
            tag_name = raw_unresolved.get(field)
            if isinstance(tag_name, str) and tag_name:
                unresolved[field] = tag_name

    # Legacy/pre-first-cycle state has no unresolved_tag_scopes marker yet --
    # fall back to tag_warnings, but let the engine marker win when both exist.
    raw_warnings = app_state.get("tag_warnings")
    if isinstance(raw_warnings, list):
        for warning in raw_warnings:
            if not isinstance(warning, dict):
                continue
            field = warning.get("field")
            tag_name = warning.get("tag")
            if field in ("missing", "cutoff") and isinstance(tag_name, str) and tag_name:
                unresolved.setdefault(field, tag_name)

    raw_stamps = app_state.get("scoped_count_tags")
    stamps = raw_stamps if isinstance(raw_stamps, dict) else {}

    missing_scoped_value = app_state.get("missing_searchable")
    if missing_scoped_value is None:
        missing_scoped_value = app_state.get("missing_eligible")
    cutoff_scoped_value = app_state.get("cutoff_searchable")
    scoped_values = {"missing": missing_scoped_value, "cutoff": cutoff_scoped_value}

    result: dict[str, bool] = {}
    for field in ("missing", "cutoff"):
        configured = configured_tags.get(field) if configured_tags else None
        if configured and field in stamped_fields:
            # The current config decides first: an unresolved marker or warning
            # left by an earlier cycle may still name a previous tag.
            trusted = stamps.get(field) == configured and isinstance(scoped_values[field], int)
        elif field in unresolved:
            trusted = stamps.get(field) == unresolved[field] and isinstance(scoped_values[field], int)
        else:
            trusted = True
        result[field] = not trusted
    return result


def _build_app_context(request: Request, app_name: str, instance_name: str | None = None) -> dict | None:
    """Build a template context dict for a single app instance.

    Args:
        request: The incoming FastAPI request (used to access app.state).
        app_name: One of "radarr" or "sonarr".
        instance_name: Specific instance name. If None, uses first enabled.

    Returns:
        Dict with name, instance, last_run, next_run, missing_cursor, cutoff_cursor
        (missing_cursor/cutoff_cursor reflect searched-log length, i.e. within-pass
        progress numerator), or None if app/instance is not enabled.
    """
    settings = request.app.state.settings
    enabled = settings.get_enabled_instances(app_name)
    if not enabled:
        return None

    if instance_name is None:
        instance_name = next(iter(enabled))
    elif instance_name not in enabled:
        return None

    state = request.app.state.triggarr_state
    app_state = state.get(app_name, {}).get(instance_name, {})

    # Determine next_run from scheduler job (per-instance job ID)
    next_run = None
    scheduler = request.app.state.scheduler
    job = scheduler.get_job(f"{app_name}_{instance_name}_search")
    if job and job.next_run_time:
        next_run = job.next_run_time.isoformat()

    # 78-04 / D-06: staleness moved from last_success to last_checked; R-05: the
    # confirmed-search time is last_successful_search, which never falls back to
    # the legacy last_success value.
    last_success = app_state.get("last_success")
    last_checked = app_state.get("last_run")
    last_checked_stale = False  # D-06: never amber on "Never" or an unparseable timestamp
    if last_checked is not None:
        try:
            lc_dt = datetime.fromisoformat(last_checked.replace("Z", "+00:00"))
            instance_cfg = enabled[instance_name]
            threshold = timedelta(minutes=instance_cfg.search_interval * 2)
            last_checked_stale = (datetime.now(UTC) - lc_dt) > threshold
        except (ValueError, TypeError):
            last_checked_stale = False

    last_cycle = app_state.get("last_cycle")
    instance_cfg = enabled[instance_name]
    scope_unknown = _scoped_count_unknown(
        app_state,
        configured_tags={"missing": instance_cfg.missing_tag or None, "cutoff": instance_cfg.cutoff_tag or None},
        stamped_fields=_STAMPED_SCOPED_FIELDS.get(app_name, ()),
    )

    return {
        "name": app_name,
        "instance": instance_name,
        "card_id": _sanitize_card_id(f"{app_name}-{instance_name}"),
        "last_run": app_state.get("last_run"),
        "last_success": last_success,
        "last_checked": last_checked,
        "last_checked_stale": last_checked_stale,
        "last_cycle": cycle_view(last_cycle, app_name.capitalize()),
        "legacy_last_success": last_cycle is None and last_success is not None,
        "last_successful_search": app_state.get("last_successful_search"),
        "app_label": app_name.capitalize(),
        "next_run": next_run,
        "missing_cursor": len(app_state.get("missing_searched", [])),
        "cutoff_cursor": len(app_state.get("cutoff_searched", [])),
        "missing_pass": app_state.get("missing_pass", 0),
        "cutoff_pass": app_state.get("cutoff_pass", 0),
        "connected": app_state.get("connected"),
        "unreachable_since": app_state.get("unreachable_since"),
        "missing_count": app_state.get("missing_count"),
        "missing_eligible": app_state.get("missing_eligible"),
        "missing_monitored": app_state.get("missing_monitored"),
        "missing_searchable": app_state.get("missing_searchable"),
        "cutoff_count": app_state.get("cutoff_count"),
        "cutoff_searchable": app_state.get("cutoff_searchable"),
        "total_items": app_state.get("total_items"),
        "skip_unreleased": settings.general.skip_unreleased,
        "tag_warnings": app_state.get("tag_warnings", []),
        "missing_scope_unknown": scope_unknown["missing"],
        "cutoff_scope_unknown": scope_unknown["cutoff"],
    }


def _build_health_summary(request: Request) -> dict:
    """Compute health summary counts from enabled instances in triggarr_state.

    Args:
        request: The incoming FastAPI request (used to access app.state).

    Returns:
        Dict with connected, disconnected, pending, and total counts.
    """
    settings = request.app.state.settings
    state = request.app.state.triggarr_state
    connected = 0
    disconnected = 0
    pending = 0

    for app_name in APP_TYPES:
        for inst_name in settings.get_enabled_instances(app_name):
            ist = state.get(app_name, {}).get(inst_name, {})
            conn = ist.get("connected")
            if conn is True:
                connected += 1
            elif conn is False:
                disconnected += 1
            else:
                pending += 1

    return {
        "connected": connected,
        "disconnected": disconnected,
        "pending": pending,
        "total": connected + disconnected + pending,
    }


def _build_all_instances(settings: SettingsModel) -> list[dict]:
    """Build a list of enabled instances for dropdown filters.

    Args:
        settings: Application settings.

    Returns:
        List of dicts with value and label keys for each enabled instance.
    """
    instances: list[dict] = []
    for app_name in APP_TYPES:
        for inst_name in settings.get_enabled_instances(app_name):
            instances.append({
                "value": f"{app_name}/{inst_name}",
                "label": f"{app_name.title()} / {inst_name}",
            })
    return instances


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    """Render the dashboard page with per-instance status cards and search log."""
    apps: list[dict] = []
    settings = request.app.state.settings
    for app_name in APP_TYPES:
        for inst_name in settings.get_enabled_instances(app_name):
            ctx = _build_app_context(request, app_name, inst_name)
            if ctx is not None:
                apps.append(ctx)

    log_entries = log_buffer.get_recent(30)
    stats = await get_dashboard_stats(request.app.state.db)
    time_to_grab = _format_duration(stats["avg_time_to_grab_seconds"])
    health = _build_health_summary(request)
    all_instances = _build_all_instances(settings)
    disclosure = await get_attribution_disclosure(request.app.state.db, view_app=None)

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "apps": apps,
            "log_entries": log_entries,
            "stats": stats,
            "time_to_grab": time_to_grab,
            "health": health,
            "all_instances": all_instances,
            "selected_instance": "",
            "instance_app_type": None,
            "disclosure": disclosure,
            "show_migration_banner": (_runtime_config_dir(request) / ".migrated").exists(),
            "radarr_enabled": bool(settings.get_enabled_instances("radarr")),
            "sonarr_enabled": bool(settings.get_enabled_instances("sonarr")),
            "lidarr_enabled": bool(settings.get_enabled_instances("lidarr")),
        },
    )


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    """Render the settings page with all instances per app type and masked API keys."""
    settings = request.app.state.settings
    apps: dict[str, dict] = {}
    for name in APP_TYPES:
        instances = getattr(settings, name)
        apps[name] = {}
        for inst_name, cfg in instances.items():
            apps[name][inst_name] = {
                "url": cfg.url,
                "has_api_key": bool(cfg.api_key),
                "enabled": cfg.enabled,
                "search_interval": cfg.search_interval,
                "search_missing_count": cfg.search_missing_count,
                "search_cutoff_count": cfg.search_cutoff_count,
                "missing_tag": cfg.missing_tag,
                "cutoff_tag": cfg.cutoff_tag,
            }
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "apps": apps,
            "log_level": settings.general.log_level,
            "hard_max_per_cycle": settings.general.hard_max_per_cycle,
            "max_history_rows": settings.general.max_history_rows,
            "request_timeout": settings.general.request_timeout,
            "page_size": settings.general.page_size,
            "tracking_window_minutes": settings.general.tracking_window_minutes,
            "tracking_delay_seconds": settings.general.tracking_delay_seconds,
            "max_consecutive_failures": settings.general.max_consecutive_failures,
            "shutdown_drain_timeout": settings.general.shutdown_drain_timeout,
            "skip_unreleased": settings.general.skip_unreleased,
            "auth_method": settings.auth.method,
            "auth_is_disabled": settings.auth.is_disabled,
            "auth_api_key_set": bool(settings.auth.api_key),
            "auth_username": settings.auth.username,
            "instance_list_token": _instance_list_token(settings),
            "stale_save_refused": request.query_params.get("stale") == "1",
            "invalid_save_refused": request.query_params.get("rejected") == "1",
        },
    )


@router.get("/history", response_class=HTMLResponse)
async def history_page(request: Request) -> HTMLResponse:
    """Render the search history page with full filtering and pagination."""
    result = await get_search_history(request.app.state.db)
    return templates.TemplateResponse(
        request=request,
        name="history.html",
        context={
            "result": result,
            "active_apps": [],
            "active_queues": [],
            "active_outcomes": [],
            "active_instances": [],
            "search_text": "",
        },
    )


def _split_filter_param(value: str | None) -> list[str] | None:
    """Split a comma-separated query param into a list, or None if empty.

    Args:
        value: Raw query param string (e.g. "Radarr,Sonarr").

    Returns:
        List of non-empty strings, or None if value is absent/empty.
    """
    if not value:
        return None
    parts = [p.strip() for p in value.split(",") if p.strip()]
    return parts or None


@router.get("/partials/history-results", response_class=HTMLResponse)
async def partial_history_results(request: Request) -> HTMLResponse:
    """Return the history results partial with filter and pagination support."""
    params = request.query_params
    page = safe_int(params.get("page"), default=1, minimum=1, maximum=10_000)
    app_filter = _split_filter_param(params.get("app"))
    queue_filter = _split_filter_param(params.get("queue"))
    outcome_filter = _split_filter_param(params.get("outcome"))
    instance_filter = _split_filter_param(params.get("instance"))
    if instance_filter:
        instance_filter = instance_filter[:10]
        # Strip trailing slashes and reject empty/whitespace-only values
        instance_filter = [v.rstrip("/") for v in instance_filter if v.rstrip("/")]
        if not instance_filter:
            instance_filter = None
    search_text = (params.get("search", "") or "")[:200]

    result = await get_search_history(
        request.app.state.db,
        page=page,
        app_filter=app_filter,
        queue_filter=queue_filter,
        outcome_filter=outcome_filter,
        instance_filter=instance_filter,
        search_text=search_text,
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/history_results.html",
        context={
            "result": result,
            "active_apps": app_filter or [],
            "active_queues": queue_filter or [],
            "active_outcomes": outcome_filter or [],
            "active_instances": instance_filter or [],
            "search_text": search_text,
        },
    )


INSTANCE_LIST_FIELD = "instance_list_token"


def _instance_list_token(settings: SettingsModel) -> str:
    """Fingerprint of which instances exist (app, name, stable id), not their settings.

    The settings page embeds it; Save Settings refuses a form whose fingerprint
    no longer matches, so a tab loaded before an instance was added or removed
    elsewhere cannot silently delete or resurrect it (F2, owner decision
    2026-11-29: reject stale saves).
    """
    listing = {app: sorted([name, cfg.id] for name, cfg in getattr(settings, app).items()) for app in APP_TYPES}
    return hashlib.sha256(json.dumps(listing, sort_keys=True).encode()).hexdigest()


def _settings_from_form(form, current_settings: SettingsModel) -> SettingsModel | None:
    """Build and validate the new settings from the settings form.

    ``current_settings`` must be the live settings read under search_lock (the
    caller has already refused a form whose instance-list fingerprint no longer
    matches them). Per app: when the form carries no instance fields for that
    app, all of its instances are kept unchanged; otherwise the instances the
    form names are the app's new instance list, so an existing instance the
    form omits is removed.

    Returns None, after logging why, when the save must be refused: the form
    names an instance that does not exist, an instance URL is invalid, or the
    assembled settings fail validation.
    """
    # Build new config dict from form data
    new_config: dict = {
        "general": {
            "log_level": safe_log_level(form.get("log_level")),
            "hard_max_per_cycle": safe_int(form.get("hard_max_per_cycle"), 0, 0, 1000),
            "max_history_rows": safe_int(form.get("max_history_rows"), 1000, 0, 100_000),
            "request_timeout": safe_int(form.get("request_timeout"), 30, 5, 300),
            "page_size": safe_int(form.get("page_size"), 50, 10, 500),
            "tracking_window_minutes": safe_int(form.get("tracking_window_minutes"), 60, 5, 1440),
            "tracking_delay_seconds": current_settings.general.tracking_delay_seconds,
            "max_consecutive_failures": safe_int(form.get("max_consecutive_failures"), 5, 1, 100),
            "shutdown_drain_timeout": safe_float(form.get("shutdown_drain_timeout"), 60.0, 1.0, 3600.0),
            "skip_unreleased": form.get("skip_unreleased") == "on",
        },
        # The settings form never submits [auth]; carry the live section over.
        # (Settings.from_values does not merge the config file back in, so
        # nothing else would fill it.)
        "auth": current_settings.auth,
    }

    # Parse multi-instance form fields using {app}__{instance}__{field} convention.
    # The app comes off the left and the field off the right: neither contains
    # "__", but an instance name may end in "_" (e.g. "Movies_" renders as
    # "radarr__Movies___url"), which a left-to-right split would misread.
    parsed_instances: dict[str, dict[str, dict[str, str]]] = {app: {} for app in APP_TYPES}
    for key in form:
        head, sep, field = key.rpartition("__")
        app_name, sep2, inst_name = head.partition("__")
        if sep and sep2 and app_name in parsed_instances:
            parsed_instances[app_name].setdefault(inst_name, {})[field] = form[key]

    for name in APP_TYPES:
        current_instances = getattr(current_settings, name)
        new_config[name] = {}

        if parsed_instances[name]:
            # Multi-instance form data present -- parse all instances
            for inst_name, fields in parsed_instances[name].items():
                current_cfg = current_instances.get(inst_name)
                if current_cfg is None:
                    # The settings page only shows existing instances; new ones
                    # come from Add Instance and its name checks (owner decision
                    # 2026-11-29). The name is not logged: it is request input.
                    logger.warning(
                        "{name}: settings save refused -- the form names an instance that does not exist",
                        name=name.title(),
                    )
                    return None

                url = fields.get("url", "").strip()
                valid, err = validate_arr_url(url)
                if not valid:
                    logger.warning("{name}/{inst}: URL rejected -- {err}", name=name.title(), inst=inst_name, err=err)
                    return None

                submitted_key = fields.get("api_key", "").strip()
                # Preserve API key when field is empty (keep SecretStr for validation)
                if not submitted_key:
                    submitted_key = current_cfg.api_key

                new_config[name][inst_name] = {
                    "id": current_cfg.id,
                    "url": url,
                    "api_key": submitted_key,
                    "enabled": fields.get("enabled") == "on",
                    "search_interval": safe_int(fields.get("search_interval"), 30, 1, 1440),
                    "search_missing_count": safe_int(fields.get("search_missing_count"), 5, 0, 100),
                    "search_cutoff_count": safe_int(fields.get("search_cutoff_count"), 5, 0, 100),
                    "missing_tag": fields.get("missing_tag", "").strip(),
                    "cutoff_tag": fields.get("cutoff_tag", "").strip(),
                }
        else:
            # No multi-instance form data -- preserve all existing instances unchanged.
            # The validated objects themselves, so no field can be forgotten here.
            new_config[name] = dict(current_instances)

    # Validate BEFORE writing to disk (QUAL-02)
    try:
        return SettingsModel.from_values(new_config)
    except pydantic.ValidationError as exc:
        logger.warning("Invalid settings rejected: {exc}", exc=exc)
        return None


@router.post("/settings")
async def save_settings(request: Request) -> RedirectResponse:
    """Save settings from form data: write TOML, reload, update scheduler."""
    form = await request.form()
    config_path = request.app.state.config_path
    state_path = request.app.state.state_path
    scheduler = request.app.state.scheduler

    # Acquire search_lock to prevent races with in-flight search jobs during mutation.
    # The current-settings read and the new config built from it happen inside the
    # lock (not before it), so a save that waited on a concurrent removal or addition
    # cannot write back that request's stale pre-lock snapshot.
    # Collect stale clients to close AFTER releasing the lock (avoid holding lock during TCP teardown).
    clients_to_close: list = []
    close_out_cancelled: asyncio.CancelledError | None = None
    async with request.app.state.search_lock:
        # The credential that admitted this request may have been replaced while it waited for the lock
        # (a password change holds it). A revoked credential must not repoint an instance: a blank key
        # field keeps the saved key, which later searches would send to the new address (94 FIX5 WR-01).
        if not credential_basis.still_current(request):
            return credential_basis.refused(request)
        current_settings = request.app.state.settings
        # Checked under the lock, against the settings this save would replace:
        # a form rendered before an instance was added or removed elsewhere is
        # refused whole (owner decision 2026-11-29). A form with no token -- for
        # example a tab loaded before this check existed -- is stale too.
        # Compared as bytes: a hand-edited token may hold any characters, and
        # compare_digest refuses non-ASCII str arguments with a TypeError.
        submitted_token = form.get(INSTANCE_LIST_FIELD)
        if not isinstance(submitted_token, str):
            logger.warning("Settings save refused: the form carries no instance-list fingerprint")
            return RedirectResponse(url=app_path(request, "settings_page") + "?stale=1", status_code=303)
        if not secrets.compare_digest(submitted_token.encode(), _instance_list_token(current_settings).encode()):
            logger.warning("Settings save refused: the instance list changed since the settings page was loaded")
            return RedirectResponse(url=app_path(request, "settings_page") + "?stale=1", status_code=303)
        new_settings = _settings_from_form(form, current_settings)
        if new_settings is None:
            return RedirectResponse(url=app_path(request, "settings_page") + "?rejected=1", status_code=303)

        # Config is valid -- serialize from validated model (SecretStr extraction in _settings_to_dict)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, _settings_to_dict(new_settings)
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = new_settings
        _sync_auth_state(new_settings)

        # Refresh log redaction with new secrets (QUAL-05).
        # WR-04: do NOT name this `secrets` -- it shadows the stdlib
        # `secrets` module imported at module top. `_new_secrets` matches
        # the convention used in 4 other endpoints (lines 1108, 1358,
        # 1392, 1416).
        _new_secrets = collect_secrets(new_settings)
        setup_logging(new_settings.general.log_level, _new_secrets)

        # Handle scheduler updates for each app's instances
        for name in APP_TYPES:
            new_instances = getattr(new_settings, name)
            old_instances = getattr(current_settings, name)
            clients_dict = getattr(request.app.state, f"{name}_clients", {})
            client_class = {"radarr": RadarrClient, "sonarr": SonarrClient, "lidarr": LidarrClient}[name]

            # Remove clients for removed/disabled instances (close deferred)
            for inst_name in list(clients_dict.keys()):
                new_cfg = new_instances.get(inst_name)
                if new_cfg is None or not new_cfg.enabled:
                    job_id = f"{name}_{inst_name}_search"
                    if scheduler.get_job(job_id):
                        scheduler.remove_job(job_id)
                    client = clients_dict.pop(inst_name, None)
                    if client:
                        clients_to_close.append(client)
                    # RES-03 (Codex finding B): an instance removed via form
                    # omission (new_cfg is None) or disabled would otherwise
                    # leave a stale tag_cache key. Pop it here so a later
                    # instance reusing this name within the TTL never receives
                    # the old instance's cached tags.
                    request.app.state.tag_cache.pop((name, inst_name), None)

            # Update/create clients for enabled instances
            for inst_name, new_cfg in new_instances.items():
                if not new_cfg.enabled:
                    continue
                job_id = f"{name}_{inst_name}_search"
                old_cfg = old_instances.get(inst_name)

                # Check if client needs recreation
                url_changed = old_cfg is None or new_cfg.url != old_cfg.url
                key_changed = old_cfg is None or new_cfg.api_key != old_cfg.api_key

                if url_changed or key_changed or inst_name not in clients_dict:
                    old_client = clients_dict.pop(inst_name, None)
                    if old_client:
                        clients_to_close.append(old_client)
                    clients_dict[inst_name] = client_class(
                        base_url=new_cfg.url,
                        api_key=new_cfg.api_key,
                        timeout=new_settings.general.request_timeout,
                        page_size=new_settings.general.page_size,
                    )

                existing_job = scheduler.get_job(job_id)
                if existing_job:
                    scheduler.reschedule_job(
                        job_id,
                        trigger="interval",
                        minutes=new_cfg.search_interval,
                    )
                else:
                    job_fn = make_search_job(request.app, name, inst_name, state_path)
                    scheduler.add_job(
                        job_fn,
                        "interval",
                        minutes=new_cfg.search_interval,
                        id=job_id,
                        next_run_time=datetime.now(UTC),
                    )
                    logger.info(
                        "Enabled {name}/{inst} search every {interval}m",
                        name=name.title(),
                        inst=inst_name,
                        interval=new_cfg.search_interval,
                    )

            # Ensure state entry exists for newly enabled instances (BUG-03)
            triggarr_state = request.app.state.triggarr_state
            triggarr_state.setdefault(name, {})
            for inst_name, new_cfg in new_instances.items():
                if new_cfg.enabled and inst_name not in triggarr_state[name]:
                    triggarr_state[name][inst_name] = _default_instance_state()

            setattr(request.app.state, f"{name}_clients", clients_dict)

        # RES-03 (D-08): targeted tag-cache invalidation for instances whose
        # cache-relevant config changed (url/api_key/missing_tag/cutoff_tag).
        # Runs inside the existing search_lock; uses current_settings (the
        # pre-update snapshot) vs new_settings. New instances (old_cfg is None)
        # have no entry yet (A1), so they are skipped. Form-removed/disabled
        # instances are handled by the removal loop above (finding B).
        for name in APP_TYPES:
            new_instances = getattr(new_settings, name)
            old_instances = getattr(current_settings, name)
            for inst_name, new_cfg in new_instances.items():
                old_cfg = old_instances.get(inst_name)
                if old_cfg is None:
                    continue  # new instance — no cache entry to invalidate
                cache_relevant_changed = (
                    new_cfg.url != old_cfg.url
                    or new_cfg.api_key != old_cfg.api_key
                    or new_cfg.missing_tag != old_cfg.missing_tag
                    or new_cfg.cutoff_tag != old_cfg.cutoff_tag
                )
                if cache_relevant_changed:
                    request.app.state.tag_cache.pop((name, inst_name), None)

        # Persist state with any new instance entries
        await asyncio.get_running_loop().run_in_executor(
            None, save_state, request.app.state.triggarr_state, state_path
        )

        # Save Settings removes an instance that is missing from the form. The
        # removal is already written to disk at this point (same rule as
        # remove_instance), so the pending searches of every stable ID that left
        # the configuration get their final outcome now. Compared by stable ID,
        # not by name: an instance that is only disabled keeps its ID and its
        # pending searches. This is the last step inside the lock, after state
        # persistence, so this awaited step can never skip it. The log sinks
        # were rebuilt from the new settings above and no longer know the
        # removed instance's API key, so a failure line never carries exception
        # text. A failure or interruption here is repaired by the startup check.
        # A scheduled job or manual search that was already waiting on
        # search_lock for a removed instance re-checks, once it holds the
        # lock, that the instance is still configured and enabled with the
        # same stable ID and the same client, and does nothing otherwise
        # (_revalidate_queued_instance).
        removed_instances: list[tuple[str, str, str]] = []
        for name in APP_TYPES:
            remaining_ids = {cfg.id for cfg in getattr(new_settings, name).values() if cfg.id}
            for inst_name, old_cfg in getattr(current_settings, name).items():
                if old_cfg.id and old_cfg.id not in remaining_ids:
                    removed_instances.append((name, inst_name, old_cfg.id))
        for name, inst_name, stable_id in removed_instances:
            try:
                # Read app.state.db anew for every call: after a replacement the
                # next close-out must use the replacement.
                await close_out_removed_instance_searches(
                    request.app.state.db,
                    app=name.title(),
                    instance_stable_id=stable_id,
                    instance_id=inst_name,
                )
            except asyncio.CancelledError as exc:
                # Hold it: state is already persisted and the stale clients
                # below must still be closed. The remaining close-outs are left
                # to the startup check.
                if close_out_cancelled is None:
                    close_out_cancelled = exc
            except Exception as exc:  # error boundary for post-commit cleanup
                logger.error(
                    "Removed {app}/{inst} via Save Settings but closing out its pending searches failed: {exc}",
                    app=name,
                    inst=inst_name,
                    exc=_sanitize_exc(exc),
                )
            else:
                continue
            # The close-out failed or was interrupted: replace a retired
            # connection before anything else touches the database.
            replace_cancel = await _replace_retired_db(request.app)
            if close_out_cancelled is None:
                close_out_cancelled = replace_cancel
            if close_out_cancelled is not None or is_connection_retired(request.app.state.db):
                break  # no further close-out can succeed; the startup check closes what is left

    # Close stale clients outside the lock (TCP teardown doesn't need lock protection)
    if close_out_cancelled is None:
        for c in clients_to_close:
            await c.close()
    else:
        # Every close finishes even though the cancellation is re-delivered.
        for c in clients_to_close:
            close_error, _ = await _close_removed_client(c)
            if close_error is not None:
                logger.error(
                    "Closing a replaced connection failed after Save Settings was cancelled: {exc}",
                    exc=_sanitize_exc(close_error),
                )
        raise close_out_cancelled

    return RedirectResponse(url=app_path(request, "settings_page"), status_code=303)


@router.get("/api/tags/{app_name}/{instance_name}", response_class=HTMLResponse)
async def tag_autocomplete(request: Request, app_name: str, instance_name: str) -> HTMLResponse:
    """Return HTML option elements for tag autocomplete from an *arr instance.

    Used by datalist inputs in the settings form via htmx hx-get on focus.
    Returns empty HTML if the app/instance is invalid or client unavailable,
    or if the upstream response is malformed (non-list body or bad JSON).
    """
    if app_name not in APP_TYPES:
        return HTMLResponse("")
    if len(instance_name) > 64:
        return HTMLResponse("")

    clients = getattr(request.app.state, f"{app_name}_clients", {})
    client = clients.get(instance_name)
    if client is None:
        return HTMLResponse("")

    try:
        tags = await client.get_tags()
        options = "".join(f'<option value="{html.escape(tag.label)}">' for tag in tags)
        return HTMLResponse(options)
    except (httpx.HTTPError, pydantic.ValidationError, ValueError):
        # ValueError covers get_json_list's non-list / malformed-JSON raise (D-03);
        # json.JSONDecodeError is a ValueError subclass, so it is covered too.
        return HTMLResponse("")


@router.post("/api/instance/add", response_model=None)
async def add_instance(request: Request) -> HTMLResponse | RedirectResponse:
    """Add a new instance for an app type with default settings.

    Validates the instance name, enforces the max-5-per-app limit,
    and rejects duplicate names.  On success, writes updated config
    to TOML and redirects to the settings page.
    """
    form = await request.form()
    app_name = form.get("app_name", "").strip()
    instance_name = form.get("instance_name", "").strip()

    if app_name not in APP_TYPES:
        return HTMLResponse("Invalid app type", status_code=400)

    valid, err = validate_instance_name(instance_name)
    if not valid:
        return HTMLResponse(err, status_code=400)

    # Acquire search_lock to prevent races with in-flight search jobs. The
    # settings read, the duplicate/limit checks, the build and the validation
    # all happen inside the lock (not before it): a request that waited here
    # while another one changed settings (e.g. a removal still writing the
    # file) must build from the settings current now, not from a stale
    # pre-lock snapshot that would bring a removed instance back.
    async with request.app.state.search_lock:
        settings = request.app.state.settings
        instances = getattr(settings, app_name)

        if instance_name in instances:
            return HTMLResponse(f"Instance '{html.escape(instance_name)}' already exists", status_code=400)
        if len(instances) >= 5:
            return HTMLResponse("Maximum 5 instances per app type", status_code=400)

        # Build new config dict, add instance, and validate before writing
        # to disk or mutating live state
        config_path = request.app.state.config_path
        config_dict = _settings_to_dict(settings)
        config_dict[app_name][instance_name] = InstanceConfig().model_dump()
        config_dict[app_name][instance_name]["api_key"] = ""
        config_dict[app_name][instance_name]["id"] = new_instance_id()
        try:
            new_settings = SettingsModel.from_values(config_dict)
        except pydantic.ValidationError as exc:
            logger.warning("Invalid settings rejected on add_instance: {exc}", exc=exc)
            return HTMLResponse("Validation error: invalid configuration", status_code=400)

        # Serialize from validated model to guarantee SecretStr extraction
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, _settings_to_dict(new_settings)
        )
        request.app.state.settings = new_settings

        # Create state entry for the new instance
        triggarr_state = request.app.state.triggarr_state
        triggarr_state.setdefault(app_name, {})
        triggarr_state[app_name][instance_name] = _default_instance_state()

    return RedirectResponse(url=app_path(request, "settings_page"), status_code=303)


def _removal_failed_response(request: Request, instance_name: str) -> HTMLResponse:
    """Build the fixed D-05 response for a failed instance removal.

    The body never includes the exception, the config path or the
    exception type (T-87-01) -- only the escaped instance name (T-87-02).

    htmx 2.0.8's default responseHandling never swaps a 4xx/5xx response
    body regardless of hx-target, so the htmx path must return 200 to
    reach the row slot (87-02); a direct POST gets an honest non-2xx.
    Neither path sets HX-Redirect, so no full-page body swap happens here
    (no stale CSP nonce, SEC-01).
    """
    message = (
        f"'{html.escape(instance_name)}' was not removed: the settings file could not be saved. "
        "Nothing was changed. Check the Triggarr log for details."
    )
    if request.headers.get("HX-Request") == "true":
        return HTMLResponse(message, status_code=200)
    return HTMLResponse(message, status_code=500)


async def _await_claimed_write(
    outcome: concurrent.futures.Future[None],
) -> tuple[Exception | None, asyncio.CancelledError | None]:
    """Wait for a settings write that a worker has already started.

    The write cannot be called off once it is running, so this waits for it
    to finish even if the request is cancelled meanwhile (the event loop
    keeps turning: only this request waits). Returns the write's own error
    (None when it succeeded) and the first cancellation received while
    waiting, which the caller re-raises once the file and live state agree.
    """
    waiter = asyncio.wrap_future(outcome)
    cancelled: asyncio.CancelledError | None = None
    while not waiter.done():
        try:
            await asyncio.shield(waiter)
        except asyncio.CancelledError as exc:
            if cancelled is None:
                cancelled = exc
        except Exception:
            pass  # the write's own error: read from waiter below and returned
    error = waiter.exception()
    if error is not None and not isinstance(error, Exception):
        raise error
    return error, cancelled


async def _close_removed_client(client: ArrClient) -> tuple[Exception | None, asyncio.CancelledError | None]:
    """Close a removed instance's client, finishing even if the request is cancelled.

    The removal is already committed when this runs, so the close must not be
    abandoned. Under Starlette's BaseHTTPMiddleware the request runs inside
    anyio cancel scopes, which re-deliver a cancellation at every await until
    the request returns, so a plain ``await client.close()`` after an
    absorbed cancellation would itself be cancelled and leak the connection.
    The close runs as its own task and is waited for through a shield, the
    same way _await_claimed_write waits for the write. Returns the close's
    own error (None only when it succeeded) and the first cancellation
    received while waiting, which the caller re-raises. If the close task
    itself was cancelled before it finished (e.g. a shutdown cancelling all
    tasks), that is returned as an error too, so the caller logs it instead
    of treating a close that never completed as a successful one.
    """
    closing = asyncio.ensure_future(client.close())
    cancelled: asyncio.CancelledError | None = None
    while not closing.done():
        try:
            await asyncio.shield(closing)
        except asyncio.CancelledError as exc:
            if cancelled is None:
                cancelled = exc
        except Exception:
            pass  # the close's own error: read from closing below and returned
    if closing.cancelled():
        return RuntimeError("the close was cancelled before it finished"), cancelled
    error = closing.exception()
    if error is not None and not isinstance(error, Exception):
        raise error
    return error, cancelled


async def _replace_retired_db(app: FastAPI) -> asyncio.CancelledError | None:
    """Swap a clean connection into ``app.state.db`` when the current one was retired.

    A close-out whose rollback could not be verified leaves the shared
    connection retired: closed, and unable to commit anything again. The
    caller must hold ``search_lock``. Routes and background jobs read
    ``app.state.db`` when they run, and they wait on that lock, so replacing
    the connection before the lock is released means none of them can run on
    the retired one. In the normal case the connection is healthy and this
    returns at once without awaiting anything.

    The replacement is opened as its own task and waited for through a shield,
    like _close_removed_client, so a cancellation received meanwhile cannot
    abandon a half-opened connection; the first one is returned for the caller
    to re-raise. A failure to replace is logged (exception type only) and
    otherwise ignored: the retired connection stays in place, every later
    database call on it fails instead of committing, and a restart recovers.
    """
    if not is_connection_retired(app.state.db):
        return None
    opening = asyncio.ensure_future(replace_retired_connection(app.state.db))
    cancelled: asyncio.CancelledError | None = None
    while not opening.done():
        try:
            await asyncio.shield(opening)
        except asyncio.CancelledError as exc:
            if cancelled is None:
                cancelled = exc
        except Exception:
            pass  # the open's own error: read from opening below
    if opening.cancelled():
        error: BaseException | None = RuntimeError("opening the replacement was cancelled")
    else:
        error = opening.exception()
    if error is None:
        app.state.db = opening.result()
    elif isinstance(error, Exception):
        logger.error(
            "The database connection was retired after a failed rollback and could not be replaced: {exc}; "
            "database access fails until Triggarr is restarted",
            exc=_sanitize_exc(error),
        )
    else:
        raise error
    return cancelled


@router.post("/api/instance/remove/{app_name}/{instance_name}", response_model=None)
async def remove_instance(request: Request, app_name: str, instance_name: str) -> HTMLResponse | RedirectResponse:
    """Remove an instance from an app type.

    Reads the current settings and re-checks that the instance still exists
    under search_lock (D-02), so a concurrent removal of the same instance
    cannot resurrect it from a stale snapshot. Builds the post-removal
    settings, writes it to disk, and only after the write succeeds swaps
    live settings in and cleans up the scheduler job, client connection,
    state entry and tag cache, then closes out the instance's pending searches.
    """
    if app_name not in APP_TYPES:
        return HTMLResponse("Invalid app type", status_code=400)
    if len(instance_name) > 64:
        return HTMLResponse("Instance name too long", status_code=400)

    # Acquire search_lock to prevent races with in-flight search jobs. The
    # settings read and existence check happen inside the lock (not before
    # it) so a concurrent request cannot act on a stale pre-lock snapshot.
    async with request.app.state.search_lock:
        settings = request.app.state.settings
        instances = getattr(settings, app_name)

        if instance_name not in instances:
            if request.headers.get("HX-Request") == "true":
                # Already removed elsewhere (another tab, or the concurrent
                # request this in-lock check exists for). htmx never swaps a
                # 4xx body, so answer exactly like a successful removal: a
                # full navigation that drops the stale row (and binds the new
                # CSP nonce, SEC-01). Nothing is echoed back.
                return HTMLResponse("", headers={"HX-Redirect": app_path(request, "settings_page")})
            return HTMLResponse(f"Instance '{html.escape(instance_name)}' not found", status_code=400)

        # Read from server-side settings before the instance is dropped; never
        # taken from the request.
        removed_stable_id = instances[instance_name].id

        # Build the post-removal settings without touching live state yet.
        # No re-validation via SettingsModel.from_values is needed here
        # (unlike add_instance): removing a key cannot create invalid config.
        updated_instances = dict(instances)
        del updated_instances[instance_name]
        new_settings = settings.model_copy(update={app_name: updated_instances})

        # Every failure up to and including the write is handled here: live
        # state has not been touched yet, so the instance is simply kept and
        # the user gets the fixed D-05 response. Each path logs exactly one
        # error-level entry, here in the route, naming the app, the instance
        # and the reason (D-07).
        config_path = request.app.state.config_path
        try:
            config_dict = _settings_to_dict(new_settings)
        except Exception as exc:  # error boundary: nothing live has been changed yet
            logger.error(
                "Could not build the settings data while removing {app}/{inst}; "
                "instance kept: {exc_type}: {exc}",
                app=app_name,
                inst=instance_name,
                exc_type=type(exc).__name__,
                exc=exc,
            )
            return _removal_failed_response(request, instance_name)

        # Write updated config to TOML (offloaded to thread -- blocking I/O).
        # The code below logs the one contextual error for every way the
        # write can fail -- OSError from the writer, any other exception from
        # inside it, or run_in_executor itself raising -- so the writer's own
        # generic lines are suppressed (log_failure=False).
        #
        # Cancelling the request is handled the same way: if the write has
        # not been claimed it is called off and the cancellation propagates
        # with nothing changed; if it has, the route waits for it and, when
        # it succeeded, still applies the removal to live state below before
        # re-raising the cancellation, so the file and the running app agree.
        #
        # run_in_executor raising does NOT mean the write was never queued.
        # When the OS refuses a new thread ("can't start new thread") the
        # thread pool has already queued the job, and a worker would run it
        # later -- after the user was told nothing changed. So the job goes
        # through _write_unless_abandoned: once this route has given up on
        # the write, the job does nothing. write_gate makes that decision
        # atomic. It is only ever held for a flag check or flip, never
        # across the write, so taking it here cannot stall the event loop.
        # Either the handler sets write_abandoned first and the job returns
        # without writing, or the job sets write_claimed first and the
        # handler knows the write is running or finished and waits for its
        # real result (write_outcome) instead of guessing.
        write_gate = threading.Lock()
        write_abandoned = False
        write_claimed = False
        write_outcome: concurrent.futures.Future[None] = concurrent.futures.Future()

        def _write_unless_abandoned() -> None:
            nonlocal write_claimed
            with write_gate:
                if write_abandoned:
                    return
                write_claimed = True
                # Mark the outcome as running so a cancelled waiter cannot
                # cancel it out from under set_result/set_exception below.
                write_outcome.set_running_or_notify_cancel()
            try:
                _atomic_toml_write(config_path, config_dict, log_failure=False)
            except BaseException as exc:  # recorded for the route, then re-raised unchanged
                write_outcome.set_exception(exc)
                raise
            write_outcome.set_result(None)

        write_error: Exception | None = None
        cancelled: asyncio.CancelledError | None = None
        try:
            await asyncio.get_running_loop().run_in_executor(None, _write_unless_abandoned)
        except (Exception, asyncio.CancelledError) as exc:  # error boundary: nothing live has been changed yet
            with write_gate:
                write_abandoned = True
                write_already_claimed = write_claimed
            if isinstance(exc, asyncio.CancelledError):
                if not write_already_claimed:
                    # Called off before any worker took it: nothing was
                    # written and nothing live was changed.
                    raise
                cancelled = exc
            else:
                write_error = exc
            if write_already_claimed:
                # A worker took the job before it could be called off: the
                # write is running or has finished, and its result decides.
                # (When the writer itself raised, this is that same error.)
                job_error, late_cancel = await _await_claimed_write(write_outcome)
                if cancelled is None:
                    cancelled = late_cancel
                write_error = job_error
                if job_error is None and not isinstance(exc, asyncio.CancelledError):
                    logger.warning(
                        "Settings file {path} was saved while removing {app}/{inst}, "
                        "although starting the write reported: {exc_type}: {exc}",
                        path=config_path,
                        app=app_name,
                        inst=instance_name,
                        exc_type=type(exc).__name__,
                        exc=exc,
                    )
        if write_error is not None:
            logger.error(
                "Could not save settings file {path} while removing {app}/{inst}; "
                "instance kept: {exc_type}: {exc}",
                path=config_path,
                app=app_name,
                inst=instance_name,
                exc_type=type(write_error).__name__,
                exc=write_error,
            )
            if cancelled is not None:
                raise cancelled
            return _removal_failed_response(request, instance_name)

        # Once the write has succeeded the removal is real (D-15): every
        # remaining tidy-up step below runs regardless of whether an
        # earlier one failed, and each failure is logged independently so
        # one failing step never leaves another step's cleanup undone
        # (D-16). The user still sees the normal success response.
        request.app.state.settings = new_settings

        # Clean up scheduler job (isolated: a failure here must not skip
        # the client/state/tag-cache cleanup below).
        scheduler = request.app.state.scheduler
        job_id = f"{app_name}_{instance_name}_search"
        try:
            if scheduler.get_job(job_id):
                scheduler.remove_job(job_id)
        except Exception as exc:  # error boundary for post-commit cleanup (D-15, D-16)
            logger.error(
                "Removed {app}/{inst} but its scheduler job could not be removed: {exc_type}: {exc}",
                app=app_name,
                inst=instance_name,
                exc_type=type(exc).__name__,
                exc=exc,
            )

        # Pop client from dict (close deferred to after lock release). Plain
        # dict operations -- they cannot raise, so they always run.
        clients_dict = getattr(request.app.state, f"{app_name}_clients", {})
        client = clients_dict.pop(instance_name, None)

        # Clean up state entry
        triggarr_state = request.app.state.triggarr_state
        if app_name in triggarr_state:
            triggarr_state[app_name].pop(instance_name, None)

        # RES-03 (Pitfall 5): clear the tag cache entry for the removed instance.
        request.app.state.tag_cache.pop((app_name, instance_name), None)

        # Give the removed instance's pending searches their final outcome.
        # This runs only after the settings write succeeded, makes no call to
        # the server being removed and no final grab check, and is the last
        # step inside the lock: the synchronous tidy-up above can never be
        # skipped by a cancellation, and no tracking or search cycle (both
        # hold search_lock) can run between the removal and this close-out.
        # The database function finishes and verifies its rollback before it
        # lets a failure or cancellation through, so the lock is still held
        # until the connection is outside any transaction, or retired and
        # replaced below. A close-out that failed or was interrupted is
        # repaired by the startup check. A scheduled job or manual search that
        # was already waiting on search_lock for this instance re-checks, once
        # it holds the lock, that the instance is still configured and enabled
        # with the same stable ID and the same client, and does nothing
        # otherwise (_revalidate_queued_instance).
        if not removed_stable_id:
            logger.warning(
                "Removed {app}/{inst} but it has no stable ID; its pending searches were not closed out",
                app=app_name,
                inst=instance_name,
            )
        else:
            try:
                await close_out_removed_instance_searches(
                    request.app.state.db,
                    app=app_name.title(),
                    instance_stable_id=removed_stable_id,
                    instance_id=instance_name,
                )
            except asyncio.CancelledError as exc:
                if cancelled is None:
                    cancelled = exc
            except Exception as exc:  # error boundary for post-commit cleanup (D-15, D-16)
                # Only the exception type is logged: its text can hold a URL
                # with credentials or the removed instance's API key, which the
                # log sink no longer knows.
                logger.error(
                    "Removed {app}/{inst} but closing out its pending searches failed: {exc}",
                    app=app_name,
                    inst=instance_name,
                    exc=_sanitize_exc(exc),
                )
            # A close-out whose rollback could not be verified leaves the
            # connection retired; replace it before the lock is released so
            # nothing waiting on the lock runs on it. In the normal case this
            # is a synchronous check.
            replace_cancel = await _replace_retired_db(request.app)
            if cancelled is None:
                cancelled = replace_cancel

    # Close stale client outside the lock (TCP teardown doesn't need lock
    # protection). Its failure is logged, not raised: a close failure must not
    # stop the user from seeing the normal success response (D-15, D-16).
    # The close completes even if the request is cancelled meanwhile; that
    # cancellation is then re-raised below like one received during the write.
    if client:
        close_error, close_cancel = await _close_removed_client(client)
        if cancelled is None:
            cancelled = close_cancel
        if close_error is not None:
            logger.error(
                "Removed {app}/{inst} but closing its connection failed: {exc_type}: {exc}",
                app=app_name,
                inst=instance_name,
                exc_type=type(close_error).__name__,
                exc=close_error,
            )

    if cancelled is not None:
        # The request was cancelled while the write ran; the removal has now
        # been applied to live state as well, so let the cancellation through.
        raise cancelled

    settings_url = app_path(request, "settings_page")
    if request.headers.get("HX-Request") == "true":
        # SEC-01 / codex M0: avoid HTMX body-swap inheriting old CSP nonce.
        # HX-Redirect forces a full browser navigation so the new document
        # binds to the new CSP header's nonce value.
        return HTMLResponse("", headers={"HX-Redirect": settings_url})
    return RedirectResponse(url=settings_url, status_code=303)


@router.post("/api/search-now/{app_name}/{instance_name}", response_class=HTMLResponse)
async def search_now(request: Request, app_name: str, instance_name: str) -> HTMLResponse:
    """Trigger an immediate search cycle for a specific instance and return updated card."""
    if len(instance_name) > 64:
        return HTMLResponse("Instance name too long", status_code=400)
    if app_name not in APP_TYPES:
        return HTMLResponse("Invalid app", status_code=400)

    clients = getattr(request.app.state, f"{app_name}_clients", {})
    enabled = request.app.state.settings.get_enabled_instances(app_name)
    if instance_name not in enabled or instance_name not in clients:
        return HTMLResponse("Instance not enabled", status_code=400)
    client = clients[instance_name]
    instance_config = enabled[instance_name]

    # Optimistic rate limit check BEFORE lock (fast-fail for obvious cases)
    rate_key = f"{app_name}_{instance_name}"
    now = time.monotonic()
    last = request.app.state.last_search_time.get(rate_key, 0.0)
    if now - last < SEARCH_RATE_LIMIT_SECONDS:
        logger.info("{name}/{inst}: Manual search rate-limited", name=app_name.title(), inst=instance_name)
        return HTMLResponse("Rate limited -- try again shortly", status_code=429)

    async with request.app.state.search_lock:
        # The client and configuration above were read before waiting for the
        # lock. The instance can be removed, or removed and created again
        # under the same name, while this request waits. Searching then would
        # go through the removed instance's client and record pending searches
        # under its stable ID, so selecting rows by stable ID alone does not
        # stop it. Checked before the rate limiter is stamped.
        live_config = _revalidate_queued_instance(
            request.app, app_name, instance_name, expected_stable_id=instance_config.id, expected_client=client
        )
        if live_config is None:
            logger.info(
                "{name}/{inst}: Manual search skipped -- the instance was removed or changed while the request waited",
                name=app_name.title(),
                inst=instance_name,
            )
            return HTMLResponse("Instance not enabled", status_code=400)
        instance_config = live_config

        # Re-check inside lock to prevent concurrent bypass (DRSEC-03)
        now = time.monotonic()
        last = request.app.state.last_search_time.get(rate_key, 0.0)
        if now - last < SEARCH_RATE_LIMIT_SECONDS:
            logger.info(
                "{name}/{inst}: Manual search rate-limited (after lock)",
                name=app_name.title(), inst=instance_name,
            )
            return HTMLResponse("Rate limited -- try again shortly", status_code=429)
        request.app.state.last_search_time[rate_key] = now

        # RES-03: manual searches read/populate the tag cache exactly like
        # scheduled cycles (same resolver shape as make_search_job's job()
        # closure). Without this, every manual search would re-fetch tags and
        # bypass RES-03. The resolver does NOT catch exceptions, so a failed
        # get_tags() propagates to the cycle fn's guard and is never cached.
        cache_key = (app_name, instance_name)

        async def _get_tags_cached() -> list[Tag]:
            cache = request.app.state.tag_cache
            entry = cache.get(cache_key)
            if entry is not None:
                cached_tags, fetched_at = entry
                if time.monotonic() - fetched_at < _TAG_CACHE_TTL_SECONDS and _cached_tags_cover_config(
                    cached_tags, instance_config
                ):
                    return cached_tags
            fresh_tags = await client.get_tags()
            cache[cache_key] = (fresh_tags, time.monotonic())
            return fresh_tags

        # SAFETY-03: route through _run_one_cycle so manual searches share
        # the same failure-counter increment/reset + persistence semantics as
        # scheduled cycles. This lock is already held; _run_one_cycle must NOT
        # acquire it again (single asyncio.Lock; double-acquire deadlocks).
        try:
            await _run_one_cycle(
                request.app,
                app_name,
                instance_name,
                client,
                instance_config,
                request.app.state.state_path,
                _get_tags_cached,
            )
            logger.info("{name}/{inst}: Manual search triggered", name=app_name.title(), inst=instance_name)
        except (httpx.HTTPError, pydantic.ValidationError, aiosqlite.Error, OSError) as exc:
            # CR-01: same sanitization split applied in scheduler's
            # `_on_job_error` / tracking branch — httpx/pydantic exceptions
            # may carry `?apikey=` query strings on legacy *arr installs;
            # aiosqlite/OSError messages do not carry secrets. The exception
            # is logged and swallowed here so the handler always falls through
            # to the TemplateResponse (RESEARCH Pitfall 3: always 200 + card).
            logger.error(
                "{name}/{inst}: Manual search failed -- {exc}",
                name=app_name.title(),
                inst=instance_name,
                exc=(
                    _sanitize_exc(exc)
                    if isinstance(exc, httpx.HTTPError | pydantic.ValidationError)
                    else str(exc)
                ),
            )

    # Return updated card partial
    app_data = _build_app_context(request, app_name, instance_name)
    return templates.TemplateResponse(
        request=request,
        name="partials/app_card.html",
        context={"app": app_data},
    )


@router.post("/api/refresh-counts/{app_name}/{instance_name}", response_class=HTMLResponse)
async def refresh_counts(request: Request, app_name: str, instance_name: str) -> HTMLResponse:
    """Trigger a count-only refresh for a specific instance and return updated card.

    Mirrors search_now field-for-field (guards, rate-limit, lock, tag-cache resolver,
    always-200 card response) minus the search call and failure-counter/last_run semantics.
    Uses sibling last_refresh_time dict so a refresh does not rate-limit a search (D-08).
    The helper return value is DISCARDED; the card is built from the in-place ist mutation.
    Always returns 200 + card even when the helper returns None (fetch OR data fault).
    """
    if len(instance_name) > 64:
        return HTMLResponse("Instance name too long", status_code=400)
    if app_name not in APP_TYPES:
        return HTMLResponse("Invalid app", status_code=400)

    clients = getattr(request.app.state, f"{app_name}_clients", {})
    enabled = request.app.state.settings.get_enabled_instances(app_name)
    if instance_name not in enabled or instance_name not in clients:
        return HTMLResponse("Instance not enabled", status_code=400)
    client = clients[instance_name]
    instance_config = enabled[instance_name]

    # Optimistic rate limit check BEFORE lock (fast-fail for obvious cases)
    rate_key = f"{app_name}_{instance_name}"
    now = time.monotonic()
    last = request.app.state.last_refresh_time.get(rate_key, 0.0)
    if now - last < SEARCH_RATE_LIMIT_SECONDS:
        logger.info("{name}/{inst}: Count refresh rate-limited", name=app_name.title(), inst=instance_name)
        return HTMLResponse("Rate limited -- try again shortly", status_code=429)

    async with request.app.state.search_lock:
        # Re-check inside lock to prevent concurrent bypass (DRSEC-03)
        now = time.monotonic()
        last = request.app.state.last_refresh_time.get(rate_key, 0.0)
        if now - last < SEARCH_RATE_LIMIT_SECONDS:
            logger.info(
                "{name}/{inst}: Count refresh rate-limited (after lock)",
                name=app_name.title(), inst=instance_name,
            )
            return HTMLResponse("Rate limited -- try again shortly", status_code=429)
        request.app.state.last_refresh_time[rate_key] = now

        # RES-03 parity: count refreshes read/populate the tag cache exactly like
        # scheduled cycles and manual searches (same resolver shape as search_now).
        cache_key = (app_name, instance_name)

        async def _get_tags_cached() -> list[Tag]:
            cache = request.app.state.tag_cache
            entry = cache.get(cache_key)
            if entry is not None:
                cached_tags, fetched_at = entry
                if time.monotonic() - fetched_at < _TAG_CACHE_TTL_SECONDS and _cached_tags_cover_config(
                    cached_tags, instance_config
                ):
                    return cached_tags
            fresh_tags = await client.get_tags()
            cache[cache_key] = (fresh_tags, time.monotonic())
            return fresh_tags

        # D-06: call per-app helper directly — NEVER route through _run_one_cycle.
        # D-05: no search_failures touch, no last_run/last_success stamp.
        # Codex rewrite-2: await as a BARE statement — return value discarded.
        # The helper mutates state[app_name][instance_name] in place; the card is
        # built from that mutated ist UNCONDITIONALLY after the try/except so that
        # a helper None return (fetch failure OR rewrite-3 data fault) still yields
        # 200 + the disconnected card rather than a 500.
        refresh_fns = {
            "radarr": refresh_radarr_counts,
            "sonarr": refresh_sonarr_counts,
            "lidarr": refresh_lidarr_counts,
        }
        try:
            await refresh_fns[app_name](
                client,
                request.app.state.triggarr_state,
                instance_name,
                instance_config,
                request.app.state.settings,
                get_tags_fn=_get_tags_cached,
            )
            logger.info("{name}/{inst}: Count refresh triggered", name=app_name.title(), inst=instance_name)
        except (httpx.HTTPError, pydantic.ValidationError, aiosqlite.Error, OSError) as exc:
            # Same sanitization split as search_now: httpx/pydantic may carry
            # ?apikey= query strings; aiosqlite/OSError messages do not.
            # Catch tuple stays exactly as-is (no AttributeError/KeyError/TypeError) —
            # the rewrite-3 helper handles those internally and returns None; widening
            # the tuple here would mask future helper regressions.
            logger.error(
                "{name}/{inst}: Count refresh failed -- {exc}",
                name=app_name.title(),
                inst=instance_name,
                exc=(
                    _sanitize_exc(exc)
                    if isinstance(exc, httpx.HTTPError | pydantic.ValidationError)
                    else str(exc)
                ),
            )

    # Return updated card partial — built UNCONDITIONALLY from the in-place ist
    # mutation (which the helper has already applied, whether it returned a tuple
    # or None). Always 200 + card; never 500. (Mirrors search_now's always-200.)
    app_data = _build_app_context(request, app_name, instance_name)
    return templates.TemplateResponse(
        request=request,
        name="partials/app_card.html",
        context={"app": app_data},
    )


@router.get("/partials/app-card/{app_name}/{instance_name}", response_class=HTMLResponse)
async def partial_app_card(request: Request, app_name: str, instance_name: str) -> HTMLResponse:
    """Return an HTML fragment for a single app instance status card (htmx partial)."""
    if len(instance_name) > 64:
        return HTMLResponse("Instance name too long", status_code=400)
    app_data = _build_app_context(request, app_name, instance_name)
    if app_data is None:
        return HTMLResponse("")

    return templates.TemplateResponse(
        request=request,
        name="partials/app_card.html",
        context={"app": app_data},
    )


@router.get("/partials/activity-rail", response_class=HTMLResponse)
async def partial_activity_rail(request: Request) -> HTMLResponse:
    """Return an HTML fragment for the activity rail timeline (htmx partial)."""
    search_log = await get_recent_searches(request.app.state.db)
    return templates.TemplateResponse(
        request=request,
        name="partials/activity_rail.html",
        context={"search_log": search_log},
    )


@router.get("/partials/health-summary", response_class=HTMLResponse)
async def partial_health_summary(request: Request) -> HTMLResponse:
    """Return an HTML fragment for the health summary (htmx partial)."""
    health = _build_health_summary(request)
    # Track last health check time for "Last sync" display
    last_check = getattr(request.app.state, "last_health_check", None)
    last_sync = _relative_time(last_check)
    request.app.state.last_health_check = datetime.now(UTC)
    return templates.TemplateResponse(
        request=request,
        name="partials/health_summary.html",
        context={"health": health, "last_sync": last_sync},
    )


@router.get("/partials/connection-pill", response_class=HTMLResponse)
async def partial_connection_pill(request: Request) -> HTMLResponse:
    """Return an HTML fragment for the header connection status pill (htmx partial)."""
    health = _build_health_summary(request)
    return templates.TemplateResponse(
        request=request,
        name="partials/connection_pill.html",
        context={"health": health},
    )


@router.get("/partials/stats-row", response_class=HTMLResponse)
async def partial_stats_row(request: Request) -> HTMLResponse:
    """Return an HTML fragment for the dashboard stats row (htmx partial).

    Accepts optional ?instance=app/name query param to scope stats to a
    specific instance. Also builds all_instances list for dropdown filter.
    """
    instance_param = request.query_params.get("instance")
    if instance_param and len(instance_param) > 128:
        return HTMLResponse("Invalid instance parameter", status_code=400)
    settings = request.app.state.settings
    instance_id: str | None = None
    instance_app_type: str | None = None
    cfg: InstanceConfig | None = None

    if instance_param:
        if "/" in instance_param:
            app_type, inst_name = instance_param.split("/", 1)
            if app_type not in APP_TYPES:
                return HTMLResponse("Invalid instance parameter", status_code=400)
            enabled = settings.get_enabled_instances(app_type)
            if inst_name not in enabled:
                return HTMLResponse("Invalid instance parameter", status_code=400)
            instance_id = inst_name
            instance_app_type = app_type
            cfg = enabled[inst_name]
        else:
            instance_id = instance_param
            # Determine app type by checking which app has this instance
            for app_name in APP_TYPES:
                enabled = settings.get_enabled_instances(app_name)
                if instance_id in enabled:
                    instance_app_type = app_name
                    cfg = enabled[instance_id]
                    break

        # A stable ID is required to scope stats and disclosure by the same
        # identity (T-81-23, T-81-27b); it is looked up from settings, never
        # taken from the request. This cannot happen after the startup
        # backfill and add_instance, but a missing one must never fall back
        # to name-only stats (which could match an unassociated row).
        if cfg is None or not cfg.id:
            return HTMLResponse("Invalid instance parameter", status_code=400)

    if instance_app_type is not None and cfg is not None:
        app_title = instance_app_type.title()
        stats = await get_dashboard_stats(request.app.state.db, app=app_title, instance_stable_id=cfg.id)
    else:
        stats = await get_dashboard_stats(request.app.state.db, instance_id=instance_id)

    time_to_grab = _format_duration(stats["avg_time_to_grab_seconds"])
    all_instances = _build_all_instances(settings)
    sonarr_stable_id = cfg.id if instance_app_type == "sonarr" and cfg is not None else None
    disclosure = await get_attribution_disclosure(
        request.app.state.db, view_app=instance_app_type, sonarr_stable_id=sonarr_stable_id,
    )
    return templates.TemplateResponse(
        request=request,
        name="partials/stats_row.html",
        context={
            "stats": stats,
            "time_to_grab": time_to_grab,
            "all_instances": all_instances,
            "selected_instance": instance_param or "",
            "instance_app_type": instance_app_type,
            "disclosure": disclosure,
            "radarr_enabled": bool(settings.get_enabled_instances("radarr")),
            "sonarr_enabled": bool(settings.get_enabled_instances("sonarr")),
            "lidarr_enabled": bool(settings.get_enabled_instances("lidarr")),
        },
    )


@router.get("/partials/log-viewer", response_class=HTMLResponse)
async def partial_log_viewer(request: Request, level: str = "") -> HTMLResponse:
    """Return an HTML fragment for the application log viewer (htmx partial)."""
    _VALID_LEVELS = {"ERROR", "WARNING", "INFO", "DEBUG"}
    log_entries = log_buffer.get_recent(30)
    # Server-side level filter (per D-06, T-51-01)
    if level.upper() in _VALID_LEVELS:
        level = level.upper()
        log_entries = [e for e in log_entries if e.level == level]
    else:
        level = ""
    return templates.TemplateResponse(
        request=request,
        name="partials/log_viewer.html",
        context={"log_entries": log_entries, "selected_level": level},
    )


@router.delete("/api/dismiss-migration", response_class=HTMLResponse)
async def dismiss_migration(request: Request) -> HTMLResponse:
    """Dismiss the migration banner by deleting the .migrated marker file.

    Returns empty HTML so hx-swap="outerHTML" removes the banner element.
    Succeeds even if .migrated does not exist (missing_ok=True).
    Rejects non-htmx requests with 403 to prevent CSRF.
    """
    if not request.headers.get("HX-Request"):
        return HTMLResponse("Forbidden", status_code=403)
    (_runtime_config_dir(request) / ".migrated").unlink(missing_ok=True)
    return HTMLResponse("")


@router.get("/changelog", response_class=HTMLResponse)
async def changelog(request: Request) -> HTMLResponse:
    """Return rendered changelog HTML for the modal.

    When called with ``?latest=true``, returns only the most recent
    version section.  Otherwise returns the full changelog.
    """
    latest_only = request.query_params.get("latest", "").lower() == "true"
    html_content = read_changelog(latest_only=latest_only)
    return HTMLResponse(html_content)


# --- Auth routes ---


@router.get("/setup", response_class=HTMLResponse, response_model=None)
async def setup_page(request: Request) -> HTMLResponse | RedirectResponse:
    """Render the first-run setup page, or redirect to login if already configured.

    When auth is already configured (needs_setup=False), redirects to /login
    with ?setup=done so the login page can show a helpful message instead of
    returning a bare 404 that gives the user no guidance.
    """
    auth = request.app.state.settings.auth
    if not auth.needs_setup:
        return RedirectResponse(url=app_path(request, "login_page") + "?setup=done", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={"setup_complete": False, "errors": {}, "username": "admin"},
    )


@router.post("/setup", response_model=None)
async def setup_post(request: Request) -> HTMLResponse | RedirectResponse:
    """Process first-run setup: validate credentials, persist config, auto-login.

    If auth is already configured (race condition or stale form submission),
    redirects to /login instead of returning a bare 404.
    """
    auth = request.app.state.settings.auth
    if not auth.needs_setup:
        return RedirectResponse(url=app_path(request, "login_page") + "?setup=done", status_code=302)

    form = await request.form()
    username = form.get("username", "").strip()
    password = form.get("password", "")
    confirm = form.get("confirm_password", "")

    errors: dict[str, str] = {}
    if not username:
        errors["username"] = "Username is required"
    if not password:
        errors["password"] = "Password is required"
    elif password != confirm:
        errors["confirm_password"] = "Passwords do not match"

    if errors:
        return templates.TemplateResponse(
            request=request,
            name="setup.html",
            context={"setup_complete": False, "errors": errors, "username": username},
        )

    # Create credentials
    password_hash = await hash_password_async(password)
    api_key = generate_api_key()
    session_secret = generate_session_secret()

    new_auth = AuthConfig(
        method="Forms",
        username=username,
        password_hash=SecretStr(password_hash),
        api_key=SecretStr(api_key),
        session_secret=SecretStr(session_secret),
    )

    # Persist to TOML -- merge auth with existing config
    config_path = request.app.state.config_path
    async with request.app.state.search_lock:
        # Re-check inside lock to prevent race condition (Pitfall 5)
        current_settings = request.app.state.settings
        if not current_settings.auth.needs_setup:
            return RedirectResponse(url=app_path(request, "login_page") + "?setup=done", status_code=302)

        # Build new settings with auth configured
        updated = current_settings.model_copy(update={"auth": new_auth})
        config_dict = _settings_to_dict(updated)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, config_dict
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = load_settings(config_path)

    # Update auth_state for nav bar logout visibility
    _sync_auth_state(request.app.state.settings)

    # Refresh redacting sink so new credentials are never logged in cleartext
    _new_secrets = collect_secrets(request.app.state.settings)
    setup_logging(request.app.state.settings.general.log_level, _new_secrets)

    # Auto-login: set session cookie (D-01)
    session_value = sign_session(username, session_secret)
    response = templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={"setup_complete": True, "api_key": api_key, "username": username},
    )
    response.set_cookie(
        "triggarr_session",
        session_value,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
    )
    logger.info("Setup completed")
    return response


@router.get("/login", response_class=HTMLResponse, response_model=None)
async def login_page(request: Request) -> HTMLResponse | RedirectResponse:
    """Render login form, or redirect to dashboard if already authenticated (D-06)."""
    auth = request.app.state.settings.auth

    # Sync auth_state on page load (handles app restart without explicit sync)
    _sync_auth_state(request.app.state.settings)

    # D-06: already authenticated -> redirect to dashboard
    cookie = request.cookies.get("triggarr_session")
    username = validate_session(cookie, auth.session_secret.get_secret_value())
    if username:
        return RedirectResponse(url=app_path(request, "dashboard"), status_code=302)

    raw_next = request.query_params.get("next", "")
    next_url = _safe_next_url(raw_next, request.scope.get("root_path", "")) if raw_next else ""

    # Show info message when redirected from /setup (setup already completed)
    info = None
    if request.query_params.get("setup") == "done":
        info = "Account setup has already been completed. Please sign in."

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None, "info": info, "username": "", "next_url": next_url, "needs_setup": auth.needs_setup},
    )


# ---------------------------------------------------------------------------
# Login rate limiter (SHIELD-003 / D-01, D-02, D-03)
# ---------------------------------------------------------------------------

# Thread safety: safe under single-worker asyncio (GIL + cooperative scheduling).
# If multiple workers are used, rate limiting should move to shared storage (e.g., Redis).
# The logic lives in triggarr/web/rate_limit.py; these helpers delegate to one instance.
_MAX_TRACKED_IPS = 10_000
_MAX_ATTEMPTS = 10
_WINDOW_SECONDS = 300
_login_limiter = AttemptLimiter(
    max_attempts=_MAX_ATTEMPTS,
    window_seconds=_WINDOW_SECONDS,
    max_tracked_ips=_MAX_TRACKED_IPS,
)
# Same dict object as the limiter's state, kept under its old name.
_login_failures = _login_limiter.failures


def _check_rate_limit(ip: str) -> tuple[bool, int]:
    """Check if IP is rate-limited. Prunes expired entries as a side effect.

    Returns (is_limited, retry_after_seconds).
    """
    return _login_limiter.check(ip)


def _record_failure(ip: str) -> None:
    """Record a failed login attempt for rate limiting."""
    _login_limiter.record_failure(ip)


def _reserve_attempt(ip: str) -> tuple[AttemptReservation | None, int]:
    """Take one unit of allowance atomically before the password check starts (RLIM-01).

    Returns (reservation, 0), or (None, retry_after_seconds) when refused.
    """
    return _login_limiter.reserve(ip)


def _release_attempt(reservation: AttemptReservation) -> None:
    """Give back a reserved unit. Call only after a successful sign-in, at most once."""
    _login_limiter.release(reservation)


def _reset_rate_limiter() -> None:
    """Clear all rate limit state. Used by test fixtures."""
    _login_limiter.reset()


@router.post("/login", response_model=None)
async def login_post(request: Request) -> HTMLResponse | RedirectResponse | Response:
    """Authenticate credentials, set session cookie, redirect to ?next= or dashboard."""
    auth = request.app.state.settings.auth
    form = await request.form()
    username = form.get("username", "").strip()
    password = form.get("password", "")
    next_url = form.get("next", "")

    # Each attempt takes one unit of the allowance on arrival, before its password check starts,
    # so simultaneous guesses cannot all pass the check first (RLIM-01). The unit counts from
    # arrival and is only given back by a successful sign-in (D-04).
    # NOTE: client.host is resolved from X-Forwarded-For by uvicorn when proxy_headers=True.
    # If TRUSTED_PROXY_IPS=*, rate limiting can be bypassed by spoofing X-Forwarded-For.
    # In that configuration, rate limiting should be applied at the reverse proxy layer.
    client_ip = request.client.host if request.client else "unknown"
    reservation, retry_after = _reserve_attempt(client_ip)
    if reservation is None:
        minutes = (retry_after + 59) // 60  # round up to nearest minute
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": f"Too many login attempts, try again in {minutes} minute{'s' if minutes != 1 else ''}",
                "info": None,
                "username": username,
                "next_url": _safe_next_url(next_url, request.scope.get("root_path", "")) if next_url else "",
                "needs_setup": auth.needs_setup,
            },
            status_code=429,
        )
        resp.headers["Retry-After"] = str(retry_after)
        return resp

    # Verify credentials. Empty fields and a wrong username never reach bcrypt or start a watch.
    credentials_ok = False
    client_gone = False
    check_aborted = False
    # compare_digest raises TypeError for non-ASCII str arguments, so compare bytes.
    if username and password and secrets.compare_digest(username.encode(), auth.username.encode()):
        async with watch_client_disconnect(request.receive) as watch:
            try:
                credentials_ok = await verify_password_async(
                    password, auth.password_hash.get_secret_value(), abort_if=watch.client_gone
                )
            except PasswordCheckAborted:
                check_aborted = True
            client_gone = watch.client_gone()

    if check_aborted:
        # The client left while this login waited for a hash slot: no password check was run. The
        # attempt stays counted and nothing is given back.
        logger.info("Login check skipped: client disconnected while waiting for a hash slot; attempt stays counted")
        return Response(status_code=400)

    if credentials_ok and client_gone:
        # The client disconnected before the check finished: nobody receives this response. The
        # attempt stays counted, no unit is given back and no session is issued. 400 keeps an
        # access log from showing a redirect for an attempt that is counted as failed.
        logger.info("Login result not delivered: client disconnected before the check finished; attempt stays counted")
        return Response(status_code=400)

    live_auth = request.app.state.settings.auth
    if credentials_ok and not credential_basis.same_sign_in(auth, live_auth):
        # A password change or reset replaced the credentials while this check ran (Phase 95 Codex F001): a
        # cookie signed with the old secret is already invalid and could overwrite a fresh one. No cookie is
        # set and the attempt stays counted, as for any sign-in that does not succeed.
        logger.warning("Login refused: sign-in details changed while the password was checked; attempt stays counted")
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": "Your sign-in details changed while you were signing in. Sign in again.",
                "info": None,
                "username": "",
                "next_url": _safe_next_url(next_url, request.scope.get("root_path", "")) if next_url else "",
                "needs_setup": live_auth.needs_setup,
            },
            status_code=409,
        )

    if credentials_ok:
        # Gives back only this attempt's own unit, and only when the result is being delivered
        # to a client that is still connected; other failures and reservations are untouched.
        _release_attempt(reservation)
        # Success: set session cookie and redirect
        session_value = sign_session(username, auth.session_secret.get_secret_value())
        if next_url:
            redirect_url = _safe_next_url(next_url, request.scope.get("root_path", ""))
        else:
            redirect_url = app_path(request, "dashboard")
        response = RedirectResponse(url=redirect_url, status_code=303)
        response.set_cookie(
            "triggarr_session",
            session_value,
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
        )
        logger.info("Login successful")
        if https_page_seen_as_http(request):
            logger.warning(
                "insecure_session_cookie -- this sign-in came from an https:// page but reached Triggarr as plain "
                "http, so the session cookie is not marked Secure and all users behind the proxy share one sign-in "
                "limit. Add your reverse proxy's address to TRUSTED_PROXY_IPS"
            )
        return response

    # Failure: the unit reserved on arrival stays in the window as this attempt's recorded failure
    logger.warning("Login failed: invalid credentials")
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "error": "Invalid username or password",
            "info": None,
            "username": username,
            "next_url": _safe_next_url(next_url, request.scope.get("root_path", "")) if next_url else "",
            "needs_setup": auth.needs_setup,
        },
    )


@router.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    """Clear session cookie and redirect to login page (D-09)."""
    response = RedirectResponse(url=app_path(request, "login_page"), status_code=303)
    response.delete_cookie(
        "triggarr_session",
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
    )
    logger.info("User logged out")
    return response


# ---------------------------------------------------------------------------
# Security settings endpoints (57-01)
# ---------------------------------------------------------------------------

_ALLOWED_AUTH_METHODS = {"Forms", "Basic", "External"}


@router.post("/settings/password")
async def change_password(request: Request) -> HTMLResponse:
    """Change user password with current-password verification."""
    form = await request.form()
    current_password = str(form.get("current_password", ""))
    new_password = str(form.get("new_password", ""))
    confirm_password = str(form.get("confirm_password", ""))

    errors: dict[str, str] = {}

    if not current_password:
        errors["current_password"] = "Current password is required"
    if not new_password:
        errors["new_password"] = "New password is required"
    elif new_password != confirm_password:
        errors["confirm_password"] = "Passwords do not match"

    if errors:
        return templates.TemplateResponse(
            request=request,
            name="partials/security_password.html",
            context={"errors": errors},
        )

    config_path = request.app.state.config_path
    async with request.app.state.search_lock:
        # Verify current password inside lock to prevent TOCTOU race (WR-01)
        current_settings = request.app.state.settings
        if not await verify_password_async(current_password, current_settings.auth.password_hash.get_secret_value()):
            logger.warning("Password change failed: incorrect current password")
            return templates.TemplateResponse(
                request=request,
                name="partials/security_password.html",
                context={"errors": {"current_password": "Current password is incorrect"}},
            )

        # Hash and persist -- catch bcrypt 72-byte limit
        try:
            new_hash = await hash_password_async(new_password)
        except ValueError:
            return templates.TemplateResponse(
                request=request,
                name="partials/security_password.html",
                context={"errors": {"new_password": "Password must be 72 characters or fewer"}},
            )
        # Rotate the session secret so every cookie signed with the old secret is
        # invalidated immediately (validate_session fails everywhere). This logs out
        # all other devices on password change, matching standard expectations for
        # the "I changed my password because a session may be compromised" case.
        new_session_secret = generate_session_secret()
        new_auth = current_settings.auth.model_copy(
            update={
                "password_hash": SecretStr(new_hash),
                "session_secret": SecretStr(new_session_secret),
            }
        )
        updated = current_settings.model_copy(update={"auth": new_auth})
        config_dict = _settings_to_dict(updated)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, config_dict
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = load_settings(config_path)

    _sync_auth_state(request.app.state.settings)
    _new_secrets = collect_secrets(request.app.state.settings)
    setup_logging(request.app.state.settings.general.log_level, _new_secrets)

    # D-05: return fresh partial with empty password inputs (no value= attributes)
    response = templates.TemplateResponse(
        request=request,
        name="partials/security_password.html",
        context={"success": "Password updated"},
    )
    # Re-issue the acting user's cookie under the rotated secret so this session
    # survives the rotation while all other sessions are evicted. Cookie attributes
    # mirror login_post (D-01) for consistency.
    refreshed_username = request.app.state.settings.auth.username
    if refreshed_username:
        response.set_cookie(
            "triggarr_session",
            sign_session(refreshed_username, new_session_secret),
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
        )
    logger.info("Password changed; session secret rotated, other sessions invalidated")
    return response


@router.post("/settings/security")
async def save_security(request: Request) -> RedirectResponse:
    """Save auth method selection. Rejects Disabled and unknown values (T-57-02, D-13)."""
    form = await request.form()
    auth_method = str(form.get("auth_method", ""))

    if auth_method not in _ALLOWED_AUTH_METHODS:
        # Reject invalid/disabled method -- redirect without change
        return RedirectResponse(url=app_path(request, "settings_page"), status_code=303)

    config_path = request.app.state.config_path
    async with request.app.state.search_lock:
        # The credential that admitted this request may have been replaced while it waited for the lock
        # (a password change holds it); a revoked credential must not move sign-in elsewhere.
        if not credential_basis.still_current(request):
            return credential_basis.refused(request)
        current_settings = request.app.state.settings
        new_auth = current_settings.auth.model_copy(update={"method": auth_method})
        updated = current_settings.model_copy(update={"auth": new_auth})
        config_dict = _settings_to_dict(updated)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, config_dict
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = load_settings(config_path)

    _sync_auth_state(request.app.state.settings)
    _new_secrets = collect_secrets(request.app.state.settings)
    setup_logging(request.app.state.settings.general.log_level, _new_secrets)

    return RedirectResponse(url=app_path(request, "settings_page"), status_code=303)


@router.post("/settings/api-key/regenerate")
async def regenerate_api_key_endpoint(request: Request) -> HTMLResponse:
    """Generate a new API key and return the revealed partial."""
    new_key = generate_api_key()

    config_path = request.app.state.config_path
    async with request.app.state.search_lock:
        # The credential that admitted this request may have been replaced while it waited for the lock
        # (a password change holds it); a revoked credential must not be issued a new API key.
        if not credential_basis.still_current(request):
            return credential_basis.refused(request)
        current_settings = request.app.state.settings
        new_auth = current_settings.auth.model_copy(update={"api_key": SecretStr(new_key)})
        updated = current_settings.model_copy(update={"auth": new_auth})
        config_dict = _settings_to_dict(updated)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, config_dict
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = load_settings(config_path)

    _sync_auth_state(request.app.state.settings)
    _new_secrets = collect_secrets(request.app.state.settings)
    setup_logging(request.app.state.settings.general.log_level, _new_secrets)

    return templates.TemplateResponse(
        request=request,
        name="partials/security_apikey.html",
        context={"api_key": new_key, "revealed": True, "success": "Key regenerated"},
    )


# ---------------------------------------------------------------------------
# Phase 72 — Password Reset Request Path (D-02, D-03, D-14, D-15, D-16, D-17)
# ---------------------------------------------------------------------------


def _write_reset_token_file(path: Path, token: str) -> None:
    """Write the reset token to an atomic 0600 file (synchronous; dispatch via run_in_executor).

    Mirrors _atomic_toml_write (config.py:95-163) with one deliberate deviation for M1:
    the 0600 permission is set on the OPEN temp fd BEFORE os.replace, so the renamed file
    is already 0600 and no post-rename os.chmod is needed (avoids a FileNotFoundError
    crash-path if the write failed, defeating the D-17 non-fatal guarantee).

    On OSError before rename: log at error (path + exception ONLY — never the token value,
    per Pitfall 1) and unlink the temp file. Do NOT re-raise (D-17: in-memory token is the
    authority AND the token is already in the warning log).

    On OSError after rename (dir fsync): log at warning and proceed — file is there.
    """
    dir_fd = None
    renamed = False
    fd_owned = False  # True once os.fdopen has taken ownership of fd (must not close manually after)
    # M1: mkstemp itself can raise OSError (ENOSPC / EACCES / ENOENT on the config dir).
    # It MUST be inside the try so that failure is caught and the function returns without
    # re-raising (D-17: file write is non-fatal — the token is already in the warning log).
    fd = None
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        # M1: set 0600 on the temp fd BEFORE writing or replacing, so the final file
        # is already 0600 after os.replace with no post-rename chmod window.
        os.fchmod(fd, 0o600)
        # os.fdopen takes ownership of fd; set fd_owned BEFORE the with-block so that
        # any OSError raised inside the with-block does not trigger a double-close.
        fd_owned = True
        with os.fdopen(fd, "w") as f:
            f.write(token)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        renamed = True
        dir_fd = os.open(path.parent, os.O_RDONLY)
        os.fsync(dir_fd)
    except OSError as exc:
        if renamed:
            # File is at the final path; only the dir fsync failed — proceed.
            logger.warning(
                "Reset token file written but directory fsync failed: {path} - {exc}",
                path=path,
                exc=exc,
            )
        else:
            # File was NOT renamed — log sanitized error (never the token value, Pitfall 1).
            logger.error(
                "Reset token file write failed: {path} - {exc}",
                path=path,
                exc=exc,
            )
            if fd is not None and not fd_owned:
                # os.fdopen never took ownership — close the raw fd to avoid a leak.
                # (fd is None when mkstemp itself failed — nothing to close.)
                with contextlib.suppress(OSError):
                    os.close(fd)
            if tmp_path is not None:
                # tmp_path is None when mkstemp failed before creating the temp file.
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
                except OSError as cleanup_exc:
                    logger.error(
                        "Failed to clean up temp file during reset token write: {tmp} - {exc}",
                        tmp=tmp_path,
                        exc=cleanup_exc,
                    )
            # D-17: do NOT re-raise — in-memory token is the authority; file write is non-fatal.
    finally:
        if dir_fd is not None:
            os.close(dir_fd)


@router.get("/reset/request", response_class=HTMLResponse)
async def reset_request_page(request: Request) -> HTMLResponse:
    """Render the password reset request form (unauthenticated — exempt via M2 predicate)."""
    return templates.TemplateResponse(
        request=request,
        name="reset.html",
        context={"step": "request"},
    )


@router.get("/reset/confirm", response_class=HTMLResponse)
async def reset_confirm_page(request: Request) -> HTMLResponse:
    """Render the password reset confirm form (unauthenticated — exempt via the exact-or-/reset/
    predicate in AuthMiddleware: path.startswith('/reset/'). NOT exempt via EXEMPT_PREFIXES —
    '/reset' is NOT in that tuple — so /resetXYZ paths stay gated. No middleware.py change needed.
    """
    return templates.TemplateResponse(
        request=request,
        name="reset.html",
        context={"step": "confirm"},
    )


@router.post("/reset/request")
async def reset_request_post(request: Request) -> HTMLResponse:
    """Mint a CSPRNG reset token and write it to the operator-only sinks (log + 0600 file).

    Rate-limit: RESET_REQUEST_RATE_LIMIT_SECONDS (60s), optimistic + locked double-check
    mirroring search_now (D-14, D-15).

    H1 live-token guard: while a live (unexpired) token already exists, this is a no-op —
    the existing tuple is unchanged, no file is rewritten, and the same neutral confirmation
    is returned. Minting (supersession) applies ONLY when no live token exists.

    Token value appears exactly once, at mint, in two operator-only sinks:
      1. A warning-level log line (docker logs) — DELIBERATELY includes the token (D-02 + RESEARCH #4).
      2. A 0600 reset-token.txt in the config volume.
    The token NEVER appears in any HTTP response body, header, or template context.
    The in-app web log viewer (GET /partials/log-viewer) receives only the fixed
    RESET_MINT_VIEWER_MESSAGE retrieval-instructions sentence, never the token (D-01).
    """
    # Optimistic rate-limit check BEFORE lock (fast-fail for obvious cases — D-15)
    rate_key = "request"
    now = time.monotonic()
    last = request.app.state.last_reset_time.get(rate_key, 0.0)
    if now - last < RESET_REQUEST_RATE_LIMIT_SECONDS:
        return HTMLResponse("Rate limited -- try again shortly", status_code=429)

    async with request.app.state.search_lock:
        # Re-check inside lock to prevent concurrent bypass (D-15, mirrors DRSEC-03)
        now = time.monotonic()
        last = request.app.state.last_reset_time.get(rate_key, 0.0)
        if now - last < RESET_REQUEST_RATE_LIMIT_SECONDS:
            return HTMLResponse("Rate limited -- try again shortly", status_code=429)
        request.app.state.last_reset_time[rate_key] = now

        # H1 live-token guard: if a valid unexpired token already exists, this request
        # is a no-op (unauthenticated-supersession-DoS mitigation per D-05 H1 refinement).
        # A remote attacker hitting /reset/request every 60s cannot perpetually invalidate
        # a legitimate operator's in-progress token.
        stored = request.app.state.reset_token
        if stored is not None and time.monotonic() < stored[1]:
            # Live token exists — do NOT mint, do NOT reset TTL, do NOT rewrite file.
            return templates.TemplateResponse(
                request=request,
                name="reset.html",
                context={
                    "step": "request",
                    "message": (
                        "If recovery is available, a reset token has been written to the "
                        "application logs and the config volume. "
                        "Check 'docker logs' or reset-token.txt in the config directory."
                    ),
                },
            )

        # No live token — mint a fresh one (D-05; overwrites any expired/absent prior token).
        token = generate_reset_token()
        request.app.state.reset_token = (token, time.monotonic() + 900)

    # M3: emit the mint warning AFTER releasing search_lock — the Loguru sink does a blocking
    # write/flush, and holding the global search_lock across it would briefly stall the
    # scheduler. The token local is already captured and app.state.reset_token is already set
    # inside the lock, so the log line is unaffected by the release.
    # D-02 + RESEARCH #4: the warning log line INCLUDES the token value — it is the deliberate
    # operator-only recovery channel. The reset token is intentionally NOT added to
    # collect_secrets / the redacting sink (unlike session_secret/password_hash), so the
    # operator can read it from 'docker logs'. The token MUST NOT appear in any HTTP response.
    # This is the ONLY log line that will ever contain the token value.
    # D-17: log line FIRST, THEN file write — so a file-write failure still leaves the token
    # recoverable from the log.
    # D-01/D-03: the in-app web log viewer receives ONLY RESET_MINT_VIEWER_MESSAGE via the
    # bound viewer_message key -- create_buffer_sink (triggarr/logging.py) reads that bound
    # value instead of this record's real message, so the token structurally never enters
    # log_buffer. This holds for every lifecycle state (live, consumed, expired, replaced).
    # Never scrub log_buffer after the fact -- the token must never be written there at all.
    logger.bind(viewer_message=RESET_MINT_VIEWER_MESSAGE).warning(
        "Password reset token minted. Read from 'docker logs' or reset-token.txt: {token}",
        token=token,
    )

    # File write outside the lock (run_in_executor is non-blocking; file write does not
    # touch search_lock). OSError is handled inside _write_reset_token_file and is NOT
    # re-raised (D-17: in-memory token is the authority; file write failure is non-fatal).
    # L1 (benign): a concurrent /reset/confirm can consume + unlink the token before this
    # executor write lands, recreating a stale reset-token.txt. In-memory state is the
    # authority and the file is 0600, so the stale file authorizes nothing — acceptable.
    token_path = _runtime_config_dir(request) / "reset-token.txt"
    await asyncio.get_running_loop().run_in_executor(
        None, _write_reset_token_file, token_path, token
    )

    # Neutral confirmation — MUST NOT include the token value in the context (Pitfall 5).
    return templates.TemplateResponse(
        request=request,
        name="reset.html",
        context={
            "step": "request",
            "message": (
                "If recovery is available, a reset token has been written to the "
                "application logs and the config volume. "
                "Check 'docker logs' or reset-token.txt in the config directory."
            ),
        },
    )


@router.post("/reset/confirm")
async def reset_confirm_post(request: Request) -> HTMLResponse:
    """Apply a password reset — token-validated apply path mirroring change_password (D-08..D-13).

    Possession of the reset token IS authorization (D-01 — no identity check). On a valid
    unexpired token and matching new password:
      - Rehashes with bcrypt, rotates session_secret (invalidates all pre-reset cookies — D-12).
      - Persists atomically with 0600 perms and reloads settings (D-10).
      - Refreshes the redacting Loguru sink (D-11).
      - Clears in-memory token and deletes reset-token.txt (D-07, D-19).
      - Auto-logs-in the user with a fresh cookie under the NEW secret, 303 to dashboard (D-13).

    All failure modes (bad/expired/used token, password problems, rate-limit) leave state
    untouched (D-06, D-09, D-15). The token value NEVER appears in any confirm-time log
    line or response (D-02). Token comparison is INSIDE search_lock (D-08, TOCTOU guard).
    Single lock acquisition — no nested lock re-acquire (M3, mirrors routes.py:928-931).
    """
    form = await request.form()
    token = str(form.get("token", ""))
    new_password = str(form.get("new_password", ""))
    confirm_password = str(form.get("confirm_password", ""))

    # Optimistic rate-limit check BEFORE lock (fast-fail — D-15; mirrors search_now pattern).
    # Rate key is per-IP so a remote actor cannot exhaust the single global slot and block
    # the legitimate operator from completing their reset (remote recovery-flow DoS).
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"confirm_{client_ip}"
    now = time.monotonic()
    last = request.app.state.last_reset_time.get(rate_key, 0.0)
    if now - last < RESET_CONFIRM_RATE_LIMIT_SECONDS:
        return HTMLResponse("Rate limited -- try again shortly", status_code=429)

    config_path = request.app.state.config_path
    # ONE lock acquisition for the entire confirm path (M3: single asyncio.Lock; double-acquire
    # deadlocks — mirrors routes.py:928-931 discipline). The in-lock rate re-check + stamp,
    # password field validation, token validation, and the full apply block all execute within
    # this single `async with`.
    async with request.app.state.search_lock:
        # In-lock rate re-check to prevent concurrent bypass (D-15, mirrors DRSEC-03).
        # The stamp is set HERE before field/token validation so that any confirm attempt
        # (including those returning field errors) counts against the rate window — preventing
        # rapid cycling through field-error paths to bypass the throttle.
        now = time.monotonic()
        last = request.app.state.last_reset_time.get(rate_key, 0.0)
        if now - last < RESET_CONFIRM_RATE_LIMIT_SECONDS:
            return HTMLResponse("Rate limited -- try again shortly", status_code=429)
        request.app.state.last_reset_time[rate_key] = now

        # Password field validation (D-09, D-20) inside lock so rate-limit stamp is always set.
        # Mirror change_password lines 1412-1426: per-field errors dict with no state change.
        errors: dict[str, str] = {}
        if not new_password:
            errors["new_password"] = "New password is required"
        elif new_password != confirm_password:
            errors["confirm_password"] = "Passwords do not match"

        if errors:
            return templates.TemplateResponse(
                request=request,
                name="reset.html",
                context={"step": "confirm", "errors": errors},
            )

        # Token validation INSIDE lock (D-08 TOCTOU guard — Pitfall 3).
        # Replaces change_password's current-password verify (D-01: token IS authorization).
        # Any failure → generic message, NO state change, NO detail distinguishing
        # wrong-vs-expired-vs-superseded (D-06, T-72-enum).
        current_settings = request.app.state.settings
        stored = request.app.state.reset_token
        if (
            stored is None
            or time.monotonic() >= stored[1]
            or not secrets.compare_digest(token, stored[0])
        ):
            return templates.TemplateResponse(
                request=request,
                name="reset.html",
                context={"step": "confirm", "error": "Invalid or expired reset token"},
            )

        # Valid token — proceed with apply in change_password's exact order (D-10).
        # Hash new password; catch bcrypt 72-byte limit (D-09).
        try:
            new_hash = await hash_password_async(new_password)
        except ValueError:
            return templates.TemplateResponse(
                request=request,
                name="reset.html",
                context={"step": "confirm", "errors": {"new_password": "Password must be 72 characters or fewer"}},
            )

        # Rotate the session secret so every cookie signed with the old secret is
        # invalidated immediately (D-12). Captured as a local — used for cookie signing
        # AFTER load_settings (Pitfall 2 / ordering F: captured local == reloaded value,
        # proven via the H2 read-back assertion below).
        new_session_secret = generate_session_secret()
        new_auth = current_settings.auth.model_copy(
            update={
                "password_hash": SecretStr(new_hash),
                "session_secret": SecretStr(new_session_secret),
            }
        )
        updated = current_settings.model_copy(update={"auth": new_auth})
        config_dict = _settings_to_dict(updated)
        await asyncio.get_running_loop().run_in_executor(
            None, _atomic_toml_write, config_path, config_dict
        )
        os.chmod(config_path, 0o600)
        request.app.state.settings = load_settings(config_path)

        # H2 read-back guard: the captured new_session_secret local MUST equal the value
        # now in app.state.settings (proves cookie-signed-with-persisted-secret invariant
        # rather than assuming it — Pitfall 2 / ordering F). If they differ something has gone
        # wrong with the write/reload cycle and the cookie would fail on the very next request.
        # Uses an explicit RuntimeError (not assert) so the guard survives python -O / PYTHONOPTIMIZE.
        reloaded_secret = request.app.state.settings.auth.session_secret.get_secret_value()
        if reloaded_secret != new_session_secret:
            raise RuntimeError(
                "H2 invariant violated: reloaded session_secret differs from captured local; "
                "the auto-login cookie would be signed with a secret that does not match the "
                "persisted value."
            )

        # Single-use cleanup (D-07): clear in-memory token and delete the token file.
        request.app.state.reset_token = None
        try:
            (_runtime_config_dir(request) / "reset-token.txt").unlink(missing_ok=True)
        except OSError as exc:
            # D-19: deletion failure is non-fatal — the reset already succeeded (hash written,
            # secret rotated, in-memory token cleared). The leftover file holds an already-consumed
            # token that no longer validates. Log sanitized (no token value) and proceed.
            logger.warning(
                "Failed to delete reset token file: {exc}",
                exc=exc,
            )

    # Post-lock refresh chain (D-11) — mirrors change_password lines 1468-1470.
    # collect_secrets feeds session_secret + password_hash to the redacting sink;
    # it does NOT collect the reset token (by design — the token is the deliberate log channel).
    _sync_auth_state(request.app.state.settings)
    _new_secrets = collect_secrets(request.app.state.settings)
    setup_logging(request.app.state.settings.general.log_level, _new_secrets)

    # Auto-login (D-13): fresh cookie under the NEW secret + 303 to dashboard.
    # Sign with the captured new_session_secret LOCAL (proven == reloaded secret via H2 above —
    # never re-read from app.state for the signing call; Pitfall 2 / ordering F).
    refreshed_username = request.app.state.settings.auth.username
    if not refreshed_username:
        # External-auth / partial config: username is absent post-reset.
        # The reset itself succeeded (hash written, secret rotated); skip auto-login
        # to avoid ValueError from sign_session (which requires a non-empty username).
        logger.info(
            "Password reset applied; session secret rotated. "
            "Auto-login skipped: no username configured."
        )
        return RedirectResponse(url=app_path(request, "login_page"), status_code=303)
    response = RedirectResponse(url=app_path(request, "dashboard"), status_code=303)
    response.set_cookie(
        "triggarr_session",
        sign_session(refreshed_username, new_session_secret),
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
    )
    logger.info("Password reset applied; session secret rotated, other sessions invalidated")
    return response
