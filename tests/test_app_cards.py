"""Phase 61 App Cards tests.

Locks CARD-01 through CARD-04: app-type colored borders, sectioned layout
with header/body/footer, recessed sub-cards, connection pills with borders,
full-width Search Now with app-colored hover, and unreachable error message.
"""

from __future__ import annotations

import asyncio
import html
from unittest.mock import AsyncMock, MagicMock

import aiosqlite
import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from tests.conftest import make_settings
from triggarr.db import init_db, insert_search_entry
from triggarr.log_buffer import log_buffer
from triggarr.models.config import GeneralConfig
from triggarr.web.routes import STATIC_DIR, _scoped_count_unknown, router


@pytest.fixture
async def test_app(tmp_path):
    """Build a minimal FastAPI app with mocked state for card testing."""
    log_buffer.clear()
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(router)

    db_path = tmp_path / "test.db"
    async with aiosqlite.connect(db_path) as db:
        await init_db(db, db_path)
        await insert_search_entry(db, "Radarr", "missing", "Test Movie")
        app.state.db = db

        app.state.triggarr_state = {
            "radarr": {
                "Default": {
                    "last_run": "2026-04-13T14:32:10Z",
                    "connected": True,
                    "unreachable_since": None,
                    "missing_count": 42,
                    "cutoff_count": 7,
                    "total_items": 100,
                    "missing_pass": 0,
                    "cutoff_pass": 0,
                },
            },
            "sonarr": {
                "Default": {
                    "last_run": None,
                    "connected": None,
                    "unreachable_since": None,
                    "missing_count": None,
                    "cutoff_count": None,
                },
            },
            "lidarr": {
                "Default": {
                    "last_run": None,
                    "connected": None,
                    "unreachable_since": None,
                    "missing_count": None,
                    "cutoff_count": None,
                },
            },
            "search_log": [],
        }

        app.state.settings = make_settings(
            radarr_url="http://radarr:7878",
            radarr_api_key="test-radarr-key",
            radarr_enabled=True,
            sonarr_url="http://sonarr:8989",
            sonarr_api_key="test-sonarr-key",
            sonarr_enabled=True,
            general=GeneralConfig(skip_unreleased=True, tracking_delay_seconds=90),
        )

        mock_scheduler = MagicMock()
        mock_job = MagicMock()
        mock_job.next_run_time = None
        mock_scheduler.get_job.return_value = mock_job
        app.state.scheduler = mock_scheduler

        radarr_client = MagicMock()
        radarr_client.close = AsyncMock()
        sonarr_client = MagicMock()
        sonarr_client.close = AsyncMock()
        lidarr_client = MagicMock()
        lidarr_client.close = AsyncMock()
        app.state.radarr_clients = {"Default": radarr_client}
        app.state.sonarr_clients = {"Default": sonarr_client}
        app.state.lidarr_clients = {"Default": lidarr_client}

        app.state.config_path = tmp_path / "triggarr.toml"
        app.state.state_path = tmp_path / "state.json"
        app.state.search_lock = asyncio.Lock()
        app.state.last_search_time = {}
        app.state.last_health_check = None

        yield app


@pytest.fixture
def client(test_app):
    """Create a TestClient for the test app."""
    return TestClient(test_app)


# ---------------------------------------------------------------------------
# CARD-01: App-type colored left borders
# ---------------------------------------------------------------------------


def test_connected_pill_unified_shape(client, test_app):
    """Connected state shows green pill with rounded shape and border (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    pill = "rounded text-[10px] font-bold uppercase tracking-wider"
    assert pill in response.text
    assert "bg-triggarr-primary/10 text-triggarr-primary" in response.text
    assert "Connected" in response.text
    assert "border border-triggarr-primary/20" in response.text


def test_unreachable_pill_unified_shape(client, test_app):
    """Unreachable state shows red pill with rounded shape and border (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    pill = "rounded text-[10px] font-bold uppercase tracking-wider"
    assert pill in response.text
    assert "bg-triggarr-danger/10 text-triggarr-danger" in response.text
    assert "Unreachable" in response.text
    assert "border border-triggarr-danger/20" in response.text


def test_waiting_pill_unified_shape(client, test_app):
    """Waiting state shows muted pill with rounded shape (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = None
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    pill = "rounded text-[10px] font-bold uppercase tracking-wider"
    assert pill in response.text
    assert "bg-triggarr-border/40 text-triggarr-muted" in response.text
    assert "Waiting..." in response.text


# ---------------------------------------------------------------------------
# CARD-02: Schedule row with Last Run / Next Run
# ---------------------------------------------------------------------------


def test_schedule_row_present(client, test_app):
    """Schedule row shows Last checked and Next Run with font-mono (CARD-02, 78-04/D-04).

    The schedule row uses mb-1 (not mb-4) since the Last successful search row
    below it provides the visual separation; that row itself carries mb-4. The
    exact clock time now lives in the hover-tooltip title (D-05), not inline.
    """
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_run"] = "2026-04-13T14:32:10Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last checked" in response.text
    assert "font-mono text-triggarr-muted mb-1 flex justify-between" in response.text
    assert "14:32:10" in response.text, "Exact time must appear in the title tooltip"


def test_schedule_row_unreachable_no_schedule(client, test_app):
    """When unreachable, schedule row is not shown (body replaced with error message)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last checked" not in response.text
    assert "API connection failed." in response.text


# ---------------------------------------------------------------------------
# CARD-03: Pass pill badges
# ---------------------------------------------------------------------------


def test_pass_pill_displayed(client, test_app):
    """Pass pill badge shows when pass > 0 (CARD-03)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_pass"] = 2
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "pass 2" in response.text
    assert "text-[10px] bg-triggarr-border/60" in response.text


def test_pass_pill_hidden_when_zero(client, test_app):
    """Pass pill badge hidden when pass is 0 (CARD-03)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_pass"] = 0
    test_app.state.triggarr_state["radarr"]["Default"]["cutoff_pass"] = 0
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "pass 0" not in response.text
    assert "bg-triggarr-border/60" not in response.text


# ---------------------------------------------------------------------------
# CARD-04: Hover elevation
# ---------------------------------------------------------------------------


def test_card_has_hover_classes(client, test_app):
    """All cards have card-hover and shadow-sm classes (CARD-04)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "card-hover" in response.text
    assert "shadow-sm" in response.text


# ---------------------------------------------------------------------------
# CARD-05: Danger stripes on unreachable cards
# ---------------------------------------------------------------------------


def test_unreachable_card_danger_stripes(client, test_app):
    """Unreachable cards show danger stripes (CARD-05)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "danger-stripes" in response.text


def test_connected_card_no_danger_stripes(client, test_app):
    """Connected cards do not show danger stripes (CARD-05)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "danger-stripes" not in response.text


def test_unreachable_card_shows_error_not_stats(client, test_app):
    """Unreachable cards show error message instead of stats grid."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "API connection failed." in response.text
    assert "Missing" not in response.text  # stats grid not shown for unreachable


# ---------------------------------------------------------------------------
# CARD-06: Retry button on unreachable, Search Now on connected
# ---------------------------------------------------------------------------


def test_unreachable_card_retry_button(client, test_app):
    """Unreachable cards show Retry Connection button (CARD-06)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Retry Connection" in response.text
    assert "bg-triggarr-card hover:bg-triggarr-elevated" in response.text
    assert "ph ph-arrows-clockwise" in response.text
    assert "Search Now" not in response.text


def test_connected_card_search_now_button(client, test_app):
    """Connected cards show Search Now button with Phosphor icon (CARD-06)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Search Now" in response.text
    assert "ph ph-magnifying-glass" in response.text
    assert "bg-triggarr-elevated" in response.text
    assert "group-hover:text-triggarr-radarr" in response.text
    assert "Retry Connection" not in response.text


# ---------------------------------------------------------------------------
# CARD-07: Connection pill border styles (replaces dot-pulse)
# ---------------------------------------------------------------------------


def test_connected_pill_has_border(client, test_app):
    """Connected pill has border and tracking-wider text (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "border border-triggarr-primary/20" in response.text
    assert "tracking-wider" in response.text


def test_unreachable_pill_has_danger_border(client, test_app):
    """Unreachable pill has danger-colored border (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "border border-triggarr-danger/20" in response.text


# ---------------------------------------------------------------------------
# CARD-01: App-type border colors
# ---------------------------------------------------------------------------


def test_app_card_radarr_border_color(client, test_app):
    """Radarr app card has orange left border (CARD-01)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "border-l-triggarr-radarr" in response.text
    assert "border-l-triggarr-green" not in response.text  # no longer green for connected


def test_app_card_unreachable_border_color(client, test_app):
    """Unreachable app card has red left border regardless of app type (CARD-01)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "border-l-triggarr-danger" in response.text


# ---------------------------------------------------------------------------
# CARD-02: Header border-bottom separator
# ---------------------------------------------------------------------------


def test_card_header_border_bottom(client, test_app):
    """App card header has border-bottom separator (CARD-02)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "p-4 border-b border-triggarr-border/50" in response.text
    assert "text-[15px]" in response.text  # title font size


# ---------------------------------------------------------------------------
# CARD-03: Recessed sub-cards
# ---------------------------------------------------------------------------


def test_recessed_subcards(client, test_app):
    """Missing and Cutoff stats are in recessed sub-cards (CARD-03)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "bg-triggarr-bg/50 border border-triggarr-border/50 rounded p-2.5" in response.text
    assert "text-lg font-bold text-triggarr-text" in response.text
    assert "text-[10px] text-triggarr-muted uppercase tracking-wider" in response.text


# ---------------------------------------------------------------------------
# CARD-04: Search Now app-colored hover
# ---------------------------------------------------------------------------


def test_search_button_app_colored_hover(client, test_app):
    """Search Now button has app-colored hover on icon (CARD-04)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "group-hover:text-triggarr-radarr" in response.text
    assert "ph ph-magnifying-glass" in response.text
    assert "bg-triggarr-elevated" in response.text


# ---------------------------------------------------------------------------
# Unreachable body error message
# ---------------------------------------------------------------------------


def test_unreachable_body_error_message(client, test_app):
    """Unreachable card body shows centered error message with warning icon."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "ph ph-warning-circle" in response.text
    assert "API connection failed." in response.text
    assert "Check API key or network setup." in response.text


# ---------------------------------------------------------------------------
# Footer section
# ---------------------------------------------------------------------------


def test_footer_section_background(client, test_app):
    """Footer section has bg-triggarr-bg/30 background (CARD-04)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "bg-triggarr-bg/30 border-t border-triggarr-border/50" in response.text


# ---------------------------------------------------------------------------
# LAYOUT-01: 3-column grid at xl breakpoint
# ---------------------------------------------------------------------------


def test_dashboard_grid_three_columns(client):
    """Dashboard grid wrapper has xl:grid-cols-3 class (LAYOUT-01)."""
    response = client.get("/")
    assert response.status_code == 200
    assert "xl:grid-cols-3" in response.text


# ---------------------------------------------------------------------------
# CSS rules exist in input.css
# ---------------------------------------------------------------------------


def test_css_has_card_hover_rule():
    """input.css contains .card-hover rule with elevated background."""
    css_path = STATIC_DIR / "css" / "input.css"
    css = css_path.read_text()
    assert ".card-hover" in css
    assert "background-color: #233346" in css


def test_css_has_danger_stripes_rule():
    """input.css contains .danger-stripes rule with gradient."""
    css_path = STATIC_DIR / "css" / "input.css"
    css = css_path.read_text()
    assert ".danger-stripes" in css
    assert "repeating-linear-gradient" in css


# ---------------------------------------------------------------------------
# D-25: Tag warning uses SVG icon
# ---------------------------------------------------------------------------


def test_tag_warning_uses_svg_icon(client, test_app):
    """Tag warning badge uses SVG icon instead of HTML entity (D-25)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "hdr", "reason": "not_found"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "<svg" in response.text
    assert "&#9888;" not in response.text


# ---------------------------------------------------------------------------
# 78-04: Honest cycle outcomes on the dashboard card (D-03..D-15, R-05)
# ---------------------------------------------------------------------------


def _last_cycle_record(**overrides) -> dict:
    """Build a raw persisted LastCycleRecord dict for template tests (78-04 Task 2)."""
    from datetime import UTC, datetime, timedelta

    record = {
        "grade": "success",
        "accepted": 0,
        "failed": 0,
        "malformed_skipped": 0,
        "persistence_failed": 0,
        "failure_reasons": [],
        "unevaluated": [],
        "eligible": {},
        "fetch_error": None,
        "finished_at": (datetime.now(UTC) - timedelta(minutes=8)).isoformat().replace("+00:00", "Z"),
    }
    record.update(overrides)
    return record


def test_grade_line_success_renders_green_no_detail(client, test_app):
    """Success grade renders counts in green with no detail panel (D-03/D-07)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=5, failed=0,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Success · 5 accepted, 0 failed ·" in response.text
    assert "text-triggarr-green" in response.text
    assert "data-cycle-detail" not in response.text


def test_grade_line_partial_renders_amber_with_detail(client, test_app):
    """Partial grade renders amber with a grouped, countable detail panel (D-03/D-07/D-09)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=4,
        failed=1,
        failure_reasons=[{"reason": "HTTP 500", "count": 3}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Partial · 4 accepted, 1 failed" in response.text
    assert "text-amber-400" in response.text
    assert "data-cycle-detail" in response.text
    assert "Show 1 failure reason" in response.text
    assert "Command rejected by Radarr (HTTP 500)" in response.text
    assert "&times;3" in response.text


def test_grade_line_failed_renders_red_with_detail(client, test_app):
    """Failed grade renders red with a detail panel (D-03/D-07)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed",
        accepted=0,
        failed=2,
        failure_reasons=[{"reason": "HTTP 500", "count": 2}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Failed · 0 accepted, 2 failed" in response.text
    assert "text-triggarr-danger" in response.text
    assert "data-cycle-detail" in response.text


def test_card_malformed_by_queue_row_renders(client, test_app):
    """D-07/D-08: the card shows the per-queue malformed row with no title or item-ID text."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=1,
        malformed_by_queue={"missing": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "1 missing-queue record skipped — malformed data" in response.text
    assert "1 malformed record skipped" not in response.text


# ---------------------------------------------------------------------------
# 261022-l7h: Card label is never a failure for skip-only or unevaluated-queue rows (D-01..D-04)
# ---------------------------------------------------------------------------


def test_card_skip_only_partial_label_says_skipped_record(client, test_app):
    """D-01/DISC-03: skip-only Partial cycle says 'skipped record', not 'failure reason'."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=1,
        malformed_by_queue={"missing": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 skipped record" in text
    assert "Show 1 skipped records" not in text
    assert "failure reason" not in text
    assert "1 missing-queue record skipped — malformed data" in text
    assert "Partial · 1 accepted, 0 failed" in text
    assert "text-amber-400" in text


def test_card_skip_only_plural_counts_records_not_rows(client, test_app):
    """D-01/DISC-03: N counts skipped records (3), not rows (2)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=3,
        malformed_by_queue={"missing": 2, "cutoff": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 3 skipped records" in text
    assert "failure reason" not in text
    assert "Show 2 details" not in text


def test_card_skip_only_failed_grade_says_failure_reason(client, test_app):
    """Owner ruling on bm:dbe1b7f56bdd:SA-01 (2026-10-22, supersedes D-01 for red cards):
    a Failed skip-only cycle (0 accepted, 0 failed) says 'failure reason', never the softer
    'skipped record'. The row text stays unchanged."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed",
        accepted=0,
        failed=0,
        malformed_skipped=1,
        malformed_by_queue={"missing": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 failure reason" in text
    assert "Show 1 failure reasons" not in text
    assert "skipped record" not in text
    assert "1 missing-queue record skipped — malformed data" in text
    assert "text-triggarr-danger" in text


@pytest.mark.parametrize(
    ("malformed_skipped", "malformed_by_queue", "label"),
    [
        (3, {"missing": 2, "cutoff": 1}, "Show 2 failure reasons"),
        (1, None, "Show 1 failure reason"),
    ],
)
def test_card_failed_grade_never_says_skipped_record(
    client, test_app, malformed_skipped, malformed_by_queue, label
):
    """Owner ruling on bm:dbe1b7f56bdd:SA-01: red Failed-grade cards always say
    'Show N failure reason(s)', also when every row is a skipped record (per-queue
    rows or the legacy aggregate row)."""
    record = {"grade": "failed", "accepted": 0, "failed": 0, "malformed_skipped": malformed_skipped}
    if malformed_by_queue is not None:
        record["malformed_by_queue"] = malformed_by_queue
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(**record)
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert label in text
    assert "skipped record" not in text
    assert "detail" not in text.split("<summary", 1)[1].split("</summary>", 1)[0]


def test_card_skip_only_legacy_aggregate_says_skipped_record(client, test_app):
    """D-01: legacy aggregate malformed_skipped (no malformed_by_queue) also says 'skipped record'."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=1,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "1 malformed record skipped" in text
    assert "Show 1 skipped record" in text
    assert "Show 1 skipped records" not in text
    assert "failure reason" not in text


def test_card_skip_only_mismatched_count_falls_back_to_failure_label(client, test_app):
    """IN-02/WR-02: malformed_skipped disagreeing with the actual malformed rows (a
    tampered/hand-edited state.json) falls back to the safe 'failure reason' label
    instead of displaying an untrustworthy skipped-record count."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=5,
        malformed_by_queue={"missing": 2},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 failure reason" in text
    assert "Show 5 skipped records" not in text
    assert "2 missing-queue records skipped — malformed data" in text


def test_card_skip_only_zero_malformed_skipped_falls_back_to_failure_label(client, test_app):
    """IN-02/WR-02: the originally reproduced mismatch (malformed_by_queue has rows but
    malformed_skipped is 0) stays on the safe 'failure reason' label, never a
    'Show 0 skipped records' count."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        malformed_skipped=0,
        malformed_by_queue={"missing": 2},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 failure reason" in text
    assert "skipped record" not in text


def test_card_details_label_unevaluated_only_singular(client, test_app):
    """D-04: a single unevaluated-queue row with 0 failures says 'Show 1 detail'."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        failed=0,
        malformed_skipped=0,
        unevaluated=[{"queue": "cutoff", "reason": "tag 'x' not found"}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 detail" in text
    assert "Show 1 details" not in text
    assert "failure reason" not in text
    assert "skipped record" not in text
    assert "Cutoff unmet queue not evaluated: tag" in text


def test_card_details_label_unevaluated_plural_success_grade(client, test_app):
    """D-04: two unevaluated-queue rows on a Success-grade cycle say 'Show 2 details'."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success",
        accepted=1,
        failed=0,
        unevaluated=[
            {"queue": "missing", "reason": "tag 'x' not found"},
            {"queue": "cutoff", "reason": "tag 'x' not found"},
        ],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 2 details" in text
    assert "failure reason" not in text
    assert "text-triggarr-green" in text


def test_card_details_label_failed_grade_unevaluated_only_says_failure_reason(client, test_app):
    """SA-01 owner ruling: a Failed-grade card with only unevaluated rows says 'failure
    reason', never the neutral 'detail' label -- that label is for Partial/Success only."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed",
        accepted=0,
        failed=0,
        unevaluated=[{"queue": "missing", "reason": "tag 'x' not found"}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 failure reason" in text
    assert "Show 1 detail" not in text
    assert "text-triggarr-danger" in text


def test_card_details_label_malformed_plus_unevaluated(client, test_app):
    """D-04: malformed-skip row mixed with an unevaluated-queue row says 'Show 2 details' (rows, not records)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        failed=0,
        malformed_skipped=1,
        malformed_by_queue={"missing": 1},
        unevaluated=[{"queue": "cutoff", "reason": "tag 'x' not found"}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 2 details" in text
    assert "failure reason" not in text
    assert "skipped record" not in text
    assert "1 missing-queue record skipped — malformed data" in text


def test_card_failed_grade_malformed_plus_unevaluated_says_failure_reasons(client, test_app):
    """A Failed card with a malformed row and an unevaluated row lists 2 rows, so its label
    says 'Show 2 failure reasons' -- never 'Show 1 skipped record', which would hide the
    unevaluated queue that actually caused the failure."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed",
        accepted=0,
        failed=0,
        malformed_skipped=1,
        malformed_by_queue={"cutoff": 1},
        unevaluated=[{"queue": "missing", "reason": "tag 'x' not found"}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 2 failure reasons" in text
    assert "skipped record" not in text
    assert "Show 2 details" not in text
    assert "Missing queue not evaluated" in text
    assert "1 upgrade-queue record skipped — malformed data" in text


def test_card_mixed_failure_and_skip_keeps_failure_label(client, test_app):
    """D-02: any real failure keeps 'Show N failure reason(s)' even with a skip row present."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        failed=1,
        failure_reasons=[{"reason": "HTTP 500", "count": 1}],
        malformed_skipped=1,
        malformed_by_queue={"missing": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 2 failure reasons" in text
    assert "Show 1 skipped record" not in text
    assert "Show 2 skipped" not in text
    assert "Show 2 details" not in text
    assert "1 missing-queue record skipped — malformed data" in text


def test_card_mixed_failure_and_unevaluated_keeps_failure_label(client, test_app):
    """D-02/D-04: any real failure keeps 'Show N failure reason(s)' even with an unevaluated row present."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        failed=1,
        failure_reasons=[{"reason": "HTTP 500", "count": 1}],
        unevaluated=[{"queue": "cutoff", "reason": "tag 'x' not found"}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 2 failure reasons" in text
    assert "Show 2 details" not in text


def test_card_eligible_not_searched_row_keeps_failure_label(client, test_app):
    """Regression (plan-check addition, 261022-l7h): a Failed cycle whose only row is the
    eligible-not-searched row keeps 'Show 1 failure reason' -- locks the 'other' row path."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed",
        accepted=0,
        failed=0,
        eligible={"missing": 1},
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = response.text
    assert "Show 1 failure reason" in text
    assert "1 eligible item not searched this cycle" in text


def test_grade_line_nothing_needed_no_counts_no_detail(client, test_app):
    """Nothing needed searching shows no counts and no detail panel (D-08/D-12)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="nothing_needed", accepted=0, failed=0,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Nothing needed searching ·" in response.text
    assert "accepted" not in response.text
    assert "data-cycle-detail" not in response.text


def test_grade_line_precedes_tag_warning_and_last_checked(client, test_app):
    """D-03/Pitfall 6: the grade line is the first row, before the tag badge and Last checked."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "hdr", "reason": "not_found"},
    ]
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=5, failed=0,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    grade_index = response.text.index("Success ·")
    tag_index = response.text.index("queue skipped")
    last_checked_index = response.text.index("Last checked")
    assert grade_index < tag_index
    assert grade_index < last_checked_index


def test_relabeled_rows_and_exact_time_title(client, test_app):
    """Rows read 'Last checked:'/'Last successful search:'; old labels gone; Next stays absolute.

    (D-04/D-05)
    """
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_run"] = "2026-04-13T14:32:10Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last checked:" in response.text
    assert "Last successful search:" in response.text
    assert "Last run" not in response.text
    assert "Last OK" not in response.text
    assert 'title="2026-04-13 14:32:10 UTC"' in response.text


def test_last_checked_stale_renders_amber_last_successful_search_never_amber(client, test_app):
    """A stale Last checked is amber; a stale Last successful search is never amber (D-06)."""
    from datetime import UTC, datetime, timedelta

    old_ts = (datetime.now(UTC) - timedelta(minutes=90)).isoformat().replace("+00:00", "Z")
    recent_ts = (datetime.now(UTC) - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_run"] = old_ts
    test_app.state.triggarr_state["radarr"]["Default"]["last_successful_search"] = old_ts
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=1, failed=0, finished_at=recent_ts,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "text-amber-400" in response.text, "Stale Last checked must render amber"
    # Isolate the Last successful search row -- its value span must never carry amber.
    success_row = response.text.split("Last successful search:")[1].split("</div>")[0]
    assert "text-amber-400" not in success_row


def test_not_run_yet_and_last_successful_search_never(client, test_app):
    """No last_cycle and no last_success renders 'Not run yet' and Never (D-14)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"].pop("last_cycle", None)
    test_app.state.triggarr_state["radarr"]["Default"].pop("last_success", None)
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Not run yet" in response.text
    assert "Last successful search:" in response.text
    assert "Never" in response.text


def test_legacy_last_success_label_disappears_after_first_cycle(client, test_app):
    """A pre-upgrade last_success shows '(legacy)' until the first new cycle completes (D-14)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"].pop("last_cycle", None)
    test_app.state.triggarr_state["radarr"]["Default"]["last_success"] = "2026-01-01T00:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last success (legacy):" in response.text
    assert "Last successful search:" not in response.text

    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="nothing_needed", accepted=0, failed=0,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last success (legacy)" not in response.text


def test_r05_connected_body_never_shows_legacy_value_once_last_cycle_exists(client, test_app):
    """R-05 (connected body): the legacy last_success value never fills the confirmed slot."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="nothing_needed", accepted=0, failed=0,
    )
    test_app.state.triggarr_state["radarr"]["Default"]["last_success"] = "2026-01-01T00:00:00Z"
    test_app.state.triggarr_state["radarr"]["Default"]["last_successful_search"] = None
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last successful search:" in response.text
    success_row = response.text.split("Last successful search:")[1].split("</div>")[0]
    assert "Never" in success_row
    assert "Last success (legacy)" not in response.text
    assert "2026-01-01 00:00:00 UTC" not in response.text


def test_r05_connected_body_confirmed_time_not_legacy_value(client, test_app):
    """R-05 (connected body): a confirmed last_successful_search renders its own exact time."""
    from datetime import UTC, datetime, timedelta

    recent_ts = (datetime.now(UTC) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=1, failed=0,
    )
    test_app.state.triggarr_state["radarr"]["Default"]["last_successful_search"] = recent_ts
    test_app.state.triggarr_state["radarr"]["Default"]["last_success"] = "2026-01-01T00:00:00Z"
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    from triggarr.web.routes import _exact_time_filter

    assert _exact_time_filter(recent_ts) in response.text
    assert "2026-01-01 00:00:00 UTC" not in response.text


def test_r05_unreachable_body_never_shows_legacy_value(client, test_app):
    """R-05 (unreachable body): Last successful search never falls back to the legacy value."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed", accepted=0, failed=0, fetch_error="HTTP error: ConnectError",
    )
    test_app.state.triggarr_state["radarr"]["Default"]["last_success"] = "2026-01-01T00:00:00Z"
    test_app.state.triggarr_state["radarr"]["Default"]["last_successful_search"] = None
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Last successful search:" in response.text
    success_row = response.text.split("Last successful search:")[1].split("</div>")[0]
    assert "Never" in success_row
    assert "2026-01-01 00:00:00 UTC" not in response.text


def test_unreachable_card_shows_grade_line_and_last_successful_search(client, test_app):
    """D-13: unreachable card keeps its error body and shows the Failed grade line."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = False
    test_app.state.triggarr_state["radarr"]["Default"]["unreachable_since"] = "2026-04-13T12:00:00Z"
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="failed", accepted=0, failed=0, fetch_error="HTTP error: ConnectError",
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "API connection failed." in response.text
    assert "Failed · couldn't reach Radarr ·" in response.text
    assert "Last successful search:" in response.text
    assert "Last OK" not in response.text


def test_persistence_warning_renders_and_clears(client, test_app):
    """D-15: persistence_failed renders the amber warning with correct pluralization."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True

    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=2, failed=0, persistence_failed=2,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "History not saved for 2 searches — stats may undercount" in response.text
    assert "text-triggarr-green" in response.text, "Persistence warning must not change grade color"

    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=1, failed=0, persistence_failed=1,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "History not saved for 1 search —" in response.text

    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="success", accepted=1, failed=0, persistence_failed=0,
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "History not saved for" not in response.text


def test_reason_text_with_script_tag_is_escaped(client, test_app):
    """D-10: reason text is autoescaped, never rendered as raw HTML."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(
        grade="partial",
        accepted=1,
        failed=1,
        failure_reasons=[{"reason": "<script>alert(1)</script>", "count": 1}],
    )
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;" in response.text


# ---------------------------------------------------------------------------
# D-11 (78-04): detail panel open state survives the 5s htmx refresh
# ---------------------------------------------------------------------------


def test_dashboard_preserves_open_detail_panel_across_refresh(client):
    """Dashboard script remembers and re-opens [data-cycle-detail] panels after each
    htmx outerHTML card refresh, without hx-preserve (which would freeze stale
    failure reasons). This pins the markup/script contract; the live browser
    behavior is confirmed in the milestone-end NAS walkthrough (78-VALIDATION.md).
    """
    response = client.get("/")
    assert response.status_code == 200
    assert "data-cycle-detail" in response.text
    assert "addEventListener('toggle'" in response.text
    assert "openCycleDetails" in response.text
    assert 'nonce="' in response.text


# ---------------------------------------------------------------------------
# Phase 79: tag-skip badge (D-01, D-03, OQ2)
# ---------------------------------------------------------------------------


def test_tag_skip_badge_single_not_found(client, test_app):
    """A single not-found tag names the queue and the not-found reason (D-01/D-03)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "4k", "reason": "not_found"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Missing queue skipped" in response.text
    assert "tag '4k' not found" in response.text
    assert "Tags not found" not in response.text


def test_tag_skip_badge_single_fetch_failed(client, test_app):
    """A single fetch-failure names the queue and the fetch-failure reason (D-01/D-03)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "cutoff", "tag": "upgrade", "reason": "fetch_failed"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Cutoff queue skipped" in response.text
    assert "couldn't load tags from Radarr" in response.text
    assert "tag 'upgrade' not found" not in response.text


def test_tag_skip_badge_malformed_tag_list_has_distinct_wording(client, test_app):
    """A corrupt tag list is named as malformed data, not as a failed load (D-18)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "4k", "reason": "malformed"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Missing queue skipped" in response.text
    assert "malformed tag data from Radarr" in response.text
    assert "couldn't load tags" not in response.text
    assert "tag '4k' not found" not in response.text


def test_tag_skip_badge_two_queues_names_both(client, test_app):
    """Two skipped queues are both named, each with its own reason, in one badge (D-01)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "4k", "reason": "not_found"},
        {"field": "cutoff", "tag": "upgrade", "reason": "fetch_failed"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Missing" in response.text
    assert "tag '4k' not found" in response.text
    assert "Cutoff" in response.text
    assert "couldn't load tags from Radarr" in response.text
    assert response.text.count("bg-amber-500/15") == 1


def test_tag_skip_badge_legacy_entry_without_reason(client, test_app):
    """A pre-upgrade entry without a reason key defaults to the not-found wording (Pitfall 4)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "hdr"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "Missing queue skipped" in response.text
    assert "tag 'hdr' not found" in response.text
    assert "Undefined" not in response.text


def test_tag_skip_badge_escapes_tag_name(client, test_app):
    """The user-configured tag name is HTML-escaped in the badge (T-79-05)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"field": "missing", "tag": "<b>x</b>", "reason": "not_found"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "&lt;b&gt;x&lt;/b&gt;" in response.text
    assert "<b>x</b>" not in response.text


def test_tag_skip_badge_absent_when_no_warnings(client, test_app):
    """No tag_warnings -> no badge rendered at all."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = []
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    assert "queue skipped" not in response.text


# ---------------------------------------------------------------------------
# Phase 79: unknown scoped counts (D-05, OQ1; revision 1)
# ---------------------------------------------------------------------------


def test_unresolved_tag_fresh_state_shows_unknown_not_raw(client, test_app):
    """A fresh instance with an unresolved active tag shows unknown, never the raw count."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"tag": "4k", "field": "missing", "reason": "not_found"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text
    assert "of 500" not in text


def test_unresolved_tag_fresh_state_inactive_queue_shows_unknown(client, test_app):
    """An inactive (no-badge) queue with an unresolved tag still shows unknown (OQ1)."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = []
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text
    assert "of 500" not in text
    assert "queue skipped" not in text


def test_unresolved_tag_legacy_fail_open_state_shows_unknown(client, test_app):
    """Legacy (pre-upgrade) fail-open state with no provenance stamp is never trusted."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = 480
    test_app.state.triggarr_state["radarr"]["Default"]["missing_monitored"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        {"tag": "4k", "field": "missing"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text
    assert "of 480" not in text
    assert "of 500" not in text
    assert "20 skipped" not in text


def test_unresolved_tag_legacy_counts_with_new_marker_untrusted(client, test_app):
    """A new unresolved marker with no scoped_count_tags stamp still shows unknown."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = 480
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text


def test_unresolved_tag_keeps_last_good_scoped_count(client, test_app):
    """A scoped count stamped with the currently-unresolved tag is trusted and kept."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = 7
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"missing": "4k"}
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of 7" in text
    assert "of 500" not in text


def test_unresolved_tag_count_from_different_tag_untrusted(client, test_app):
    """A scoped count stamped with a different tag than the one now unresolved is untrusted."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = 7
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"missing": "hd"}
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text


def test_unresolved_tag_trusted_stamp_but_null_count_shows_unknown(client, test_app):
    """A trusted stamp with a null scoped count still shows unknown, never the raw fallback."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = None
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"missing": "4k"}
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"missing": "4k"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text


def test_unresolved_cutoff_tag_radarr_shows_unknown(client, test_app):
    """An unresolved cutoff tag shows unknown in the Cutoff sub-card, never the raw count."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["cutoff_count"] = 300
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"cutoff": "up"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text
    assert "of 300" not in text


def test_unresolved_cutoff_tag_sonarr_keeps_last_good(client, test_app):
    """A trusted cutoff_searchable stamp is kept for an unresolved cutoff tag."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["cutoff_count"] = 300
    test_app.state.triggarr_state["radarr"]["Default"]["cutoff_searchable"] = 2
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"cutoff": "up"}
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = {"cutoff": "up"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of 2" in text


def test_resolved_or_untagged_queue_denominator_unchanged(client, test_app):
    """An untagged/resolved queue's denominator chain is unaffected by this phase."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of 500" in text


def test_scope_flags_tolerate_tampered_state(client, test_app):
    """Malformed unresolved_tag_scopes/scoped_count_tags/tag_warnings never crash the card route."""
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["unresolved_tag_scopes"] = "garbage"
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = [1]
    test_app.state.triggarr_state["radarr"]["Default"]["tag_warnings"] = [
        "x", {"field": 5, "tag": None}, {"field": "missing"},
    ]
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200


def test_scoped_count_unknown_empty_state() -> None:
    """An empty app_state resolves to no unknown scopes."""
    assert _scoped_count_unknown({}) == {"missing": False, "cutoff": False}


def test_scoped_count_unknown_trusted_stamp_kept() -> None:
    """A stamp matching the unresolved tag with an int scoped value is trusted."""
    result = _scoped_count_unknown({
        "unresolved_tag_scopes": {"missing": "4k"},
        "scoped_count_tags": {"missing": "4k"},
        "missing_eligible": 7,
    })
    assert result == {"missing": False, "cutoff": False}


def test_scoped_count_unknown_untrusted_mismatched_tag() -> None:
    """A stamp for a different tag than the one unresolved is untrusted."""
    result = _scoped_count_unknown({
        "unresolved_tag_scopes": {"missing": "4k"},
        "scoped_count_tags": {"missing": "hd"},
        "missing_eligible": 7,
    })
    assert result == {"missing": True, "cutoff": False}


def test_scoped_count_unknown_legacy_warning_without_marker() -> None:
    """A legacy reason-less tag_warnings entry with no unresolved_tag_scopes marker is unknown."""
    result = _scoped_count_unknown({
        "tag_warnings": [{"tag": "4k", "field": "missing"}],
        "missing_eligible": 480,
    })
    assert result == {"missing": True, "cutoff": False}


def test_scoped_count_unknown_tampered_values_ignored() -> None:
    """Malformed unresolved_tag_scopes/scoped_count_tags/tag_warnings values are ignored safely."""
    result = _scoped_count_unknown({
        "unresolved_tag_scopes": "garbage",
        "scoped_count_tags": [1],
        "tag_warnings": ["x", {"field": 5, "tag": None}, {"field": "missing"}],
    })
    assert result == {"missing": False, "cutoff": False}


def test_scoped_count_unknown_resolved_stamp_from_previous_tag_untrusted() -> None:
    """Greptile 4305219336: a resolved queue's count stamped under a previous tag is unknown."""
    result = _scoped_count_unknown(
        {"scoped_count_tags": {"missing": "old"}, "missing_eligible": 3},
        configured_tags={"missing": "new", "cutoff": None},
        stamped_fields=("missing",),
    )
    assert result == {"missing": True, "cutoff": False}


def test_scoped_count_unknown_resolved_stamp_matching_current_tag_trusted() -> None:
    """A resolved queue's count stamped with the currently configured tag is shown."""
    result = _scoped_count_unknown(
        {"scoped_count_tags": {"missing": "new", "cutoff": "up"}, "missing_eligible": 3, "cutoff_searchable": 2},
        configured_tags={"missing": "new", "cutoff": "up"},
        stamped_fields=("missing", "cutoff"),
    )
    assert result == {"missing": False, "cutoff": False}


def test_scoped_count_unknown_resolved_legacy_unstamped_tagged_untrusted() -> None:
    """vibe-check arch-001: a legacy unstamped count for a tagged queue is unknown."""
    result = _scoped_count_unknown(
        {"missing_eligible": 480},
        configured_tags={"missing": "4k", "cutoff": None},
        stamped_fields=("missing",),
    )
    assert result == {"missing": True, "cutoff": False}


def test_scoped_count_unknown_untagged_queue_unaffected_by_config_check() -> None:
    """An untagged queue's denominator is never hidden by the config check, stamped or not."""
    result = _scoped_count_unknown(
        {"missing_eligible": 480},
        configured_tags={"missing": None, "cutoff": None},
        stamped_fields=("missing", "cutoff"),
    )
    assert result == {"missing": False, "cutoff": False}


def test_scoped_count_unknown_unstamped_field_not_checked() -> None:
    """Radarr/Lidarr cutoff is never stamped, so a tagged cutoff is not hidden by the config check."""
    result = _scoped_count_unknown(
        {"scoped_count_tags": {"missing": "4k"}, "missing_eligible": 3},
        configured_tags={"missing": "4k", "cutoff": "up"},
        stamped_fields=("missing",),
    )
    assert result == {"missing": False, "cutoff": False}


def test_resolved_tag_card_hides_count_from_previous_tag(client, test_app):
    """Card route: a missing_tag change hides the old tag's count until it is recomputed."""
    cfg = test_app.state.settings.radarr["Default"]
    test_app.state.settings.radarr["Default"] = cfg.model_copy(update={"missing_tag": "new"})
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = 3
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"missing": "old"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of —" in text
    assert "0 of 3" not in text


def test_resolved_tag_card_cleared_scoped_count_never_shows_whole_library(client, test_app):
    """A refresh data fault clears a resolved tagged queue's scoped count; the card shows '—', not the raw count."""
    cfg = test_app.state.settings.radarr["Default"]
    test_app.state.settings.radarr["Default"] = cfg.model_copy(update={"missing_tag": "4k"})
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["missing_count"] = 500
    test_app.state.triggarr_state["radarr"]["Default"]["missing_eligible"] = None
    test_app.state.triggarr_state["radarr"]["Default"]["scoped_count_tags"] = {"missing": "4k"}
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert "0 of 500" not in text
    assert "0 of —" in text


def test_scoped_count_unknown_tag_change_with_stale_unresolved_marker_untrusted() -> None:
    """vibe-check codex-001: a stale unresolved marker for the old tag never vouches for the new tag.

    'old' failed to resolve, so the marker and the matching stamp both say
    'old'. The config is then saved with missing_tag='new' (save_settings only
    invalidates the tag cache), so the old count must stay hidden.
    """
    result = _scoped_count_unknown(
        {
            "unresolved_tag_scopes": {"missing": "old"},
            "scoped_count_tags": {"missing": "old"},
            "missing_eligible": 3,
        },
        configured_tags={"missing": "new", "cutoff": None},
        stamped_fields=("missing",),
    )
    assert result == {"missing": True, "cutoff": False}


def test_scoped_count_unknown_unresolved_marker_matching_current_tag_still_trusted() -> None:
    """With config passed, a last-good count stamped with the current, now-unresolved tag is still kept."""
    result = _scoped_count_unknown(
        {
            "unresolved_tag_scopes": {"missing": "4k"},
            "scoped_count_tags": {"missing": "4k"},
            "missing_eligible": 7,
        },
        configured_tags={"missing": "4k", "cutoff": None},
        stamped_fields=("missing",),
    )
    assert result == {"missing": False, "cutoff": False}


# ---------------------------------------------------------------------------
# 91-06: unconfirmed search commands on the instance card (D-09, D-10)
# ---------------------------------------------------------------------------


def _render_unconfirmed_card(client, test_app, **overrides) -> str:
    test_app.state.triggarr_state["radarr"]["Default"]["connected"] = True
    test_app.state.triggarr_state["radarr"]["Default"]["last_cycle"] = _last_cycle_record(**overrides)
    response = client.get("/partials/app-card/radarr/Default")
    assert response.status_code == 200
    return response.text


def _summary_text(html: str) -> str:
    import re

    match = re.search(r"<summary[^>]*>(.*?)</summary>", html, re.S)
    assert match, "no details summary rendered"
    return match.group(1).strip()


def test_card_unconfirmed_count_appended_when_positive(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=3, failed=0, unconfirmed=2,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 2}],
    )
    assert "Partial · 3 accepted, 0 failed, 2 unconfirmed ·" in text
    assert "text-amber-400" in text


def test_card_unconfirmed_all_unconfirmed_cycle_line(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=0, failed=0, unconfirmed=3,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 3}],
    )
    assert "Partial · 0 accepted, 0 failed, 3 unconfirmed ·" in text


def test_card_unconfirmed_details_label_singular(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=1, failed=0, unconfirmed=2,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 2}],
    )
    assert _summary_text(text) == "Show 1 detail"
    assert "failure reason" not in text
    assert "Search command to Radarr unconfirmed (request timeout)" in text
    assert "&times;2" in text


def test_card_unconfirmed_details_label_plural(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=1, failed=0, unconfirmed=2,
        unconfirmed_reasons=[
            {"reason": "request timeout", "count": 1},
            {"reason": "gateway error", "count": 1},
        ],
    )
    assert _summary_text(text) == "Show 2 details"


def test_card_unconfirmed_plus_unevaluated_says_details(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=1, failed=0, unconfirmed=1,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 1}],
        unevaluated=[{"queue": "cutoff", "reason": "tag 'x' not found"}],
    )
    assert _summary_text(text) == "Show 2 details"


def test_card_unconfirmed_plus_malformed_says_details_not_skipped_records(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=1, failed=0, unconfirmed=1,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 1}],
        malformed_skipped=2, malformed_by_queue={"missing": 2},
    )
    summary = _summary_text(text)
    assert summary == "Show 2 details"
    assert "skipped record" not in summary
    assert "failure reason" not in summary


def test_card_unconfirmed_absent_when_zero(client, test_app):
    text = _render_unconfirmed_card(client, test_app, grade="success", accepted=5, failed=0, unconfirmed=0)
    assert "Success · 5 accepted, 0 failed ·" in text
    assert "unconfirmed" not in text


def test_card_unconfirmed_legacy_record_without_keys_renders_as_before(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=3, failed=1,
        failure_reasons=[{"reason": "HTTP 500", "count": 1}],
    )
    assert "Partial · 3 accepted, 1 failed ·" in text
    assert "unconfirmed" not in text


def test_card_unconfirmed_plus_failure_says_details(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=1, failed=1, unconfirmed=1,
        failure_reasons=[{"reason": "HTTP 500", "count": 1}],
        unconfirmed_reasons=[{"reason": "request timeout", "count": 1}],
    )
    assert _summary_text(text) == "Show 2 details"
    assert "HTTP 500" in text
    assert "Search command to Radarr unconfirmed (request timeout)" in text


def test_card_unconfirmed_plus_fetch_failure_says_details(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="partial", accepted=0, failed=0, unconfirmed=1, fetch_error="HTTP 500",
        unconfirmed_reasons=[{"reason": "request timeout", "count": 1}],
    )
    assert _summary_text(text) == "Show 2 details"


def test_card_failure_only_cycle_keeps_failure_reasons_label(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="failed", accepted=0, failed=2, unconfirmed=0,
        failure_reasons=[{"reason": "HTTP 400", "count": 2}],
    )
    assert _summary_text(text) == "Show 1 failure reason"


def test_card_unconfirmed_tampered_failed_grade_keeps_failure_label(client, test_app):
    text = _render_unconfirmed_card(
        client, test_app, grade="failed", accepted=0, failed=0, unconfirmed=1,
        unconfirmed_reasons=[{"reason": "request timeout", "count": 1}],
    )
    assert _summary_text(text) == "Show 1 failure reason"
