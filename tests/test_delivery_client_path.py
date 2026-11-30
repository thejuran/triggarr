"""Search-command delivery through the real client classes (DELIV-01, DELIV-02, DELIV-03).

A real ``RadarrClient`` / ``SonarrClient`` / ``LidarrClient`` talks over an
``httpx.MockTransport`` that counts and scripts every request. The search
command path is always the real ``ArrClient.post``: the exception that marks an
unconfirmed command comes from the client, never from a mock. The wanted-list
and library-count fetch methods on the client instance are replaced with
``AsyncMock`` (the cycle's read side is not under test here); the search methods
stay real. Grab history is served by the transport.

The tests cover one POST on a lost reply, two on a failed connection, the
"unconfirmed" History lifecycle, grab-rate treatment (D-06..D-08), no later
resend or command-status lookup (D-00f), rendering, and log hygiene.
"""

from __future__ import annotations

import asyncio
import html
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import aiosqlite
import httpx
import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from loguru import logger
from pydantic import SecretStr

from tests.conftest import make_settings
from tests.test_search import _cycle_instance_config, _cycle_settings, _make_test_state
from triggarr.clients.lidarr import LidarrClient
from triggarr.clients.radarr import RadarrClient
from triggarr.clients.sonarr import SonarrClient
from triggarr.db import (
    get_dashboard_stats,
    get_search_history,
    init_db,
    insert_search_entry,
)
from triggarr.log_buffer import log_buffer
from triggarr.models.config import GeneralConfig
from triggarr.search.engine import run_lidarr_cycle, run_radarr_cycle, run_sonarr_cycle
from triggarr.tracking import run_tracking_check
from triggarr.web.routes import STATIC_DIR, router

STABLE_ID = "sid-delivery"
BASE_URL = "http://arr.test"

# Per app: client class, cycle function, stored app name, wanted item, command
# path, history path, item id the row tracks, and the lifetime-stat column.
APPS = {
    "radarr": {
        "client": RadarrClient,
        "cycle": run_radarr_cycle,
        "app_name": "Radarr",
        "wanted": {"id": 1, "title": "Movie A", "monitored": True},
        "command": "/api/v3/command",
        "history": "/api/v3/history/movie",
        "item_id": 1,
        "stat": "movies_found",
    },
    "sonarr": {
        "client": SonarrClient,
        "cycle": run_sonarr_cycle,
        "app_name": "Sonarr",
        "wanted": {
            "id": 100, "seriesId": 10, "seasonNumber": 1, "monitored": True,
            "airDateUtc": "2020-01-01T00:00:00Z", "series": {"title": "Show"},
        },
        "command": "/api/v3/command",
        "history": "/api/v3/history/series",
        "item_id": 10,
        "stat": "episodes_found",
    },
    "lidarr": {
        "client": LidarrClient,
        "cycle": run_lidarr_cycle,
        "app_name": "Lidarr",
        "wanted": {"id": 101, "title": "Album A", "monitored": True},
        "command": "/api/v1/command",
        "history": "/api/v1/history",
        "item_id": 101,
        "stat": "albums_found",
    },
}
ALL_APPS = list(APPS)


def _grab_record(app: str, when: datetime) -> dict:
    record = {
        "id": 900,
        "date": when.isoformat().replace("+00:00", "Z"),
        "eventType": "grabbed",
        "sourceTitle": "Release.1080p",
    }
    if app == "sonarr":
        record |= {
            "episodeId": 100,
            "seriesId": 10,
            "episode": {"id": 100, "seriesId": 10, "seasonNumber": 1},
        }
    return record


class _FakeArr:
    """Scripted *arr HTTP stand-in. Records every request as (method, path).

    ``post_script`` holds one entry per expected command POST: an exception to
    raise, or an int status code. Once exhausted, POSTs answer 201.
    """

    def __init__(self, app: str, post_script: list | None = None, grabs: list[dict] | None = None):
        self.app = app
        self.post_script = list(post_script or [])
        self.grabs = grabs or []
        self.requests: list[tuple[str, str]] = []

    @property
    def posts(self) -> list[tuple[str, str]]:
        return [r for r in self.requests if r[0] == "POST"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append((request.method, path))
        if request.method == "POST":
            reply = self.post_script.pop(0) if self.post_script else 201
            if isinstance(reply, Exception):
                reply.request = request
                raise reply
            if reply < 300:
                return httpx.Response(reply, json={"id": 1, "status": "queued"})
            return httpx.Response(reply, text="error")
        if path == APPS[self.app]["history"]:
            if self.app == "lidarr":
                return httpx.Response(200, json={
                    "page": 1, "pageSize": 50, "sortKey": "date",
                    "totalRecords": len(self.grabs), "records": self.grabs,
                })
            return httpx.Response(200, json=self.grabs)
        return httpx.Response(200, json=[])


def _client(app: str, fake: _FakeArr, *, key: str = "test-key", base: str = BASE_URL):
    spec = APPS[app]
    client = spec["client"](base, SecretStr(key))
    client._client = httpx.AsyncClient(base_url=base, transport=httpx.MockTransport(fake.handler))
    client.get_wanted_missing = AsyncMock(return_value=[spec["wanted"]])
    client.get_wanted_cutoff = AsyncMock(return_value=[])
    client.get_library_count = AsyncMock(return_value=50)
    return client


async def _db(tmp_path):
    db_path = tmp_path / "delivery.db"
    db = await aiosqlite.connect(db_path)
    await init_db(db, db_path)
    return db


async def _run_cycle(app: str, client, db, state=None):
    """Run one real cycle for ``app`` with asyncio.sleep patched out."""
    state = state if state is not None else _make_test_state()
    cfg = _cycle_instance_config(missing_count=1, cutoff_count=0)
    cfg.id = STABLE_ID
    settings = _cycle_settings(missing_count=1, cutoff_count=0)
    with patch("asyncio.sleep", new=AsyncMock()):
        return await APPS[app]["cycle"](client, state, "Default", cfg, settings, db)


async def _rows(db, app: str) -> list[dict]:
    async with db.execute(
        "SELECT * FROM search_history WHERE app = ? ORDER BY id", (APPS[app]["app_name"],)
    ) as cursor:
        return [dict(r) for r in await cursor.fetchall()]


async def _set_row_age(db, row_id: int, minutes: int) -> None:
    ts = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")
    await db.execute("UPDATE search_history SET timestamp = ? WHERE id = ?", (ts, row_id))
    await db.commit()


async def _track(app: str, client, db, window: int = 60) -> dict:
    return await run_tracking_check(
        db, client, APPS[app]["app_name"], "Default", window, instance_stable_id=STABLE_ID,
    )


async def _lifetime(db, app: str) -> int:
    async with db.execute(
        f"SELECT {APPS[app]['stat']} FROM lifetime_stats WHERE app = ? AND instance_stable_id = ?",  # noqa: S608
        (APPS[app]["app_name"], STABLE_ID),
    ) as cursor:
        row = await cursor.fetchone()
    return 0 if row is None else row[0]


def _timeout() -> httpx.ReadTimeout:
    return httpx.ReadTimeout("timed out")


def _assert_unconfirmed_cycle(state: dict, app: str) -> None:
    ist = state[app]["Default"]
    cycle = ist["last_cycle"]
    assert cycle["grade"] == "partial"
    assert cycle["accepted"] == 0
    assert cycle["failed"] == 0
    assert cycle["unconfirmed"] == 1
    assert ist["connected"] is True
    assert ist.get("last_successful_search") is None


# ---------------------------------------------------------------------------
# One POST on a lost reply; two on a failed connection
# ---------------------------------------------------------------------------



def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.mark.parametrize("app", ALL_APPS)
async def test_read_timeout_command_sent_once_and_recorded_unconfirmed(app, tmp_path):
    fake = _FakeArr(app, post_script=[_timeout(), _timeout()])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    assert fake.posts[0][1] == APPS[app]["command"]
    _assert_unconfirmed_cycle(state, app)
    assert state[app]["Default"]["last_cycle"]["unconfirmed_http_5xx"] == 0
    assert [r["outcome"] for r in rows] == ["unconfirmed"]
    assert rows[0]["item_id"] == APPS[app]["item_id"]


@pytest.mark.parametrize("app", ALL_APPS)
async def test_server_disconnect_command_sent_once_and_recorded_unconfirmed(app, tmp_path):
    err = httpx.RemoteProtocolError("Server disconnected without sending a response.")
    fake = _FakeArr(app, post_script=[err, err])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    _assert_unconfirmed_cycle(state, app)
    assert [r["outcome"] for r in rows] == ["unconfirmed"]


@pytest.mark.parametrize("app", ALL_APPS)
async def test_gateway_502_command_sent_once_and_recorded_unconfirmed(app, tmp_path):
    fake = _FakeArr(app, post_script=[502, 502])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    _assert_unconfirmed_cycle(state, app)
    assert [r["outcome"] for r in rows] == ["unconfirmed"]
    assert rows[0]["detail"] == "search command unconfirmed (HTTP 502)"


@pytest.mark.parametrize("app", ALL_APPS)
async def test_connect_error_command_retried_and_accepted(app, tmp_path):
    fake = _FakeArr(app, post_script=[httpx.ConnectError("refused"), 201])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 2
    cycle = state[app]["Default"]["last_cycle"]
    assert cycle["grade"] == "success"
    assert cycle["accepted"] == 1
    assert cycle["unconfirmed"] == 0
    assert state[app]["Default"]["last_successful_search"] is not None
    assert [r["outcome"] for r in rows] == ["searched"]


@pytest.mark.parametrize("app", ALL_APPS)
async def test_rejected_400_command_sent_once_and_recorded_failed(app, tmp_path):
    fake = _FakeArr(app, post_script=[400, 400])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    cycle = state[app]["Default"]["last_cycle"]
    assert cycle["grade"] == "failed"
    assert cycle["failed"] == 1
    assert cycle["unconfirmed"] == 0
    assert [r["outcome"] for r in rows] == ["failed"]
    assert rows[0]["detail"] == "HTTP 400"


@pytest.mark.parametrize("app", ALL_APPS)
@pytest.mark.parametrize("status", [500, 503, 520, 524])
async def test_5xx_command_sent_once_and_recorded_unconfirmed(app, status, tmp_path):
    fake = _FakeArr(app, post_script=[status, status])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        state = await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    _assert_unconfirmed_cycle(state, app)
    assert state[app]["Default"]["last_cycle"]["unconfirmed_http_5xx"] == 1
    assert [r["outcome"] for r in rows] == ["unconfirmed"]
    assert rows[0]["detail"] == f"search command unconfirmed (HTTP {status})"


# ---------------------------------------------------------------------------
# Unconfirmed row lifecycle: grabbed, or expired
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("app", ALL_APPS)
async def test_unconfirmed_row_resolves_to_grabbed_and_counts_in_grab_rate(app, tmp_path):
    grab = _grab_record(app, datetime.now(UTC) - timedelta(minutes=5))
    fake = _FakeArr(app, post_script=[_timeout()], grabs=[grab])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle(app, client, db)
        [row] = await _rows(db, app)
        await _set_row_age(db, row["id"], 10)
        counts = await _track(app, client, db)
        rows = await _rows(db, app)
        found = await _lifetime(db, app)
        stats = await get_dashboard_stats(db, app=APPS[app]["app_name"], instance_stable_id=STABLE_ID)
    finally:
        await client.close()
        await db.close()
    assert counts.get("grabbed", 0) == 1
    assert [r["outcome"] for r in rows] == ["grabbed"]
    assert found == 1
    assert stats[f"{app}_rate"] == 100.0


class _DispatchClock(datetime):
    """``datetime`` stand-in that remembers the most recent ``now()`` reading."""

    last: datetime | None = None

    @classmethod
    def now(cls, tz=None):
        cls.last = datetime.now(tz)
        return cls.last


class _GrabAfterDispatchArr(_FakeArr):
    """The *arr grabs while handling the command, just after the dispatch time the engine captured.

    The grab date is derived from the engine's own last clock reading (the dispatch time), so the
    ordering "dispatch, then grab, then row saved" holds without depending on wall-clock timing.
    """

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert _DispatchClock.last is not None
            self.grabs = [_grab_record(self.app, _DispatchClock.last + timedelta(microseconds=1))]
        return super().handler(request)


@pytest.fixture
def dispatch_clock(monkeypatch):
    _DispatchClock.last = None
    monkeypatch.setattr("triggarr.search.engine.datetime", _DispatchClock)
    return _DispatchClock


@pytest.mark.parametrize("app", ALL_APPS)
async def test_unconfirmed_row_window_starts_at_dispatch_so_grab_before_timeout_counts(app, tmp_path, dispatch_clock):
    # No timestamp rewrite: the stored row must already cover a grab made
    # after dispatch but before the response timed out.
    fake = _GrabAfterDispatchArr(app, post_script=[_timeout()])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle(app, client, db)
        [row] = await _rows(db, app)
        counts = await _track(app, client, db)
        rows = await _rows(db, app)
        found = await _lifetime(db, app)
    finally:
        await client.close()
        await db.close()
    assert row["outcome"] == "unconfirmed"
    assert _parse_iso(row["timestamp"]) <= _parse_iso(fake.grabs[0]["date"])
    assert counts.get("grabbed", 0) == 1
    assert [r["outcome"] for r in rows] == ["grabbed"]
    assert found == 1


@pytest.mark.parametrize("app", ALL_APPS)
async def test_accepted_row_window_starts_at_dispatch_so_grab_before_slow_reply_counts(app, tmp_path, dispatch_clock):
    # D-22: an accepted search whose reply is slow starts its window at dispatch, not at row save.
    fake = _GrabAfterDispatchArr(app)
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle(app, client, db)
        [row] = await _rows(db, app)
        counts = await _track(app, client, db)
        rows = await _rows(db, app)
    finally:
        await client.close()
        await db.close()
    assert row["outcome"] == "searched"
    assert _parse_iso(row["timestamp"]) <= _parse_iso(fake.grabs[0]["date"])
    assert counts.get("grabbed", 0) == 1
    assert [r["outcome"] for r in rows] == ["grabbed"]


class _GrabDuringRetryGapArr(_FakeArr):
    """A download from an older search lands while the first command attempt fails to connect.

    The grab is dated just after the clock reading taken for the first attempt, which never left
    Triggarr, so it falls in the gap before the retry: only the older search can own it.
    """

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and not self.posts:
            assert _DispatchClock.last is not None
            self.grabs = [_grab_record(self.app, _DispatchClock.last + timedelta(microseconds=1))]
        return super().handler(request)


@pytest.mark.parametrize("app", ALL_APPS)
@pytest.mark.parametrize(
    ("second_reply", "new_outcome"),
    [(201, "searched"), (_timeout, "unconfirmed")],
    ids=["retry-accepted", "retry-unconfirmed"],
)
async def test_grab_during_retry_gap_stays_with_older_search(app, second_reply, new_outcome, tmp_path, dispatch_clock):
    # Greptile 4744348990 (PR #68): the window of a retried command starts at the attempt that may
    # have reached the app, so a download during the never-sent gap is not claimed by the new row.
    spec = APPS[app]
    second = second_reply() if callable(second_reply) else second_reply
    fake = _GrabDuringRetryGapArr(app, post_script=[httpx.ConnectError("refused"), second])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await insert_search_entry(
            db, spec["app_name"], "missing", "Older search",
            item_id=spec["item_id"], season_number=1 if app == "sonarr" else None,
            instance_stable_id=STABLE_ID,
        )
        [older] = await _rows(db, app)
        await _set_row_age(db, older["id"], 10)
        await _run_cycle(app, client, db)
        rows = await _rows(db, app)
        await _track(app, client, db)
        tracked = {r["id"]: r["outcome"] for r in await _rows(db, app)}
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 2
    new_row = rows[-1]
    assert new_row["outcome"] == new_outcome
    assert _parse_iso(new_row["timestamp"]) > _parse_iso(fake.grabs[0]["date"])
    assert tracked[older["id"]] == "grabbed"
    assert tracked[new_row["id"]] == new_outcome


@pytest.mark.parametrize("app", ALL_APPS)
async def test_unconfirmed_row_expires_to_unconfirmed_expired_and_stays_out_of_grab_rate(app, tmp_path):
    fake = _FakeArr(app, post_script=[_timeout()], grabs=[])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle(app, client, db)
        [row] = await _rows(db, app)
        await _set_row_age(db, row["id"], 600)
        counts = await _track(app, client, db, window=60)
        # One ordinary grabbed row so the rate has something to measure.
        await insert_search_entry(
            db, APPS[app]["app_name"], "missing", "Other Item", outcome="grabbed",
            item_id=999, season_number=1 if app == "sonarr" else None,
            missing_count=1 if app == "sonarr" else None,
            instance_id="Default", instance_stable_id=STABLE_ID,
        )
        rows = await _rows(db, app)
        stats = await get_dashboard_stats(db, app=APPS[app]["app_name"], instance_stable_id=STABLE_ID)
    finally:
        await client.close()
        await db.close()
    assert counts.get("unconfirmed_expired", 0) == 1
    assert rows[0]["outcome"] == "unconfirmed_expired"
    assert all(r["outcome"] != "unresolved" for r in rows)
    assert stats[f"{app}_rate"] == 100.0


@pytest.mark.parametrize("app", ALL_APPS)
async def test_no_resend_and_no_command_status_lookup_after_unconfirmed(app, tmp_path):
    fake = _FakeArr(app, post_script=[_timeout()], grabs=[])
    client = _client(app, fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle(app, client, db)
        [row] = await _rows(db, app)
        await _set_row_age(db, row["id"], 10)
        before = len(fake.requests)
        await _track(app, client, db)
        later = fake.requests[before:]
    finally:
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    assert later, "tracking should have asked for grab history"
    assert all(method == "GET" for method, _ in later)
    assert not any("/command" in path for _, path in later)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


@pytest.fixture
async def render_app(tmp_path):
    log_buffer.clear()
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(router)
    async with aiosqlite.connect(tmp_path / "render.db") as db:
        await init_db(db, tmp_path / "render.db")
        app.state.db = db
        app.state.triggarr_state = {
            **_make_test_state(),
            "search_log": [],
        }
        app.state.settings = make_settings(
            radarr_url="http://radarr:7878",
            radarr_api_key="test-radarr-key",
            radarr_enabled=True,
            general=GeneralConfig(skip_unreleased=True, tracking_delay_seconds=90),
        )
        scheduler = MagicMock()
        job = MagicMock()
        job.next_run_time = None
        scheduler.get_job.return_value = job
        app.state.scheduler = scheduler
        app.state.radarr_clients = {"Default": MagicMock(close=AsyncMock())}
        app.state.sonarr_clients = {}
        app.state.lidarr_clients = {}
        app.state.config_path = tmp_path / "triggarr.toml"
        app.state.state_path = tmp_path / "state.json"
        app.state.search_lock = asyncio.Lock()
        app.state.last_search_time = {}
        app.state.last_health_check = None
        yield app


async def test_unconfirmed_cycle_renders_on_card_and_history(render_app, tmp_path):
    fake = _FakeArr("radarr", post_script=[_timeout()])
    client = _client("radarr", fake)
    try:
        await _run_cycle("radarr", client, render_app.state.db, state=render_app.state.triggarr_state)
    finally:
        await client.close()
    with TestClient(render_app) as tc:
        card = html.unescape(tc.get("/partials/app-card/radarr/Default").text)
        history = html.unescape(tc.get("/partials/history-results").text)
    assert "Partial · 0 accepted, 0 failed, 1 unconfirmed ·" in card
    assert ">unconfirmed<" in history.replace(" ", "").replace("\n", "")
    assert "text-amber-400" in history
    assert "Triggarr couldn't confirm this search was accepted; still watching for a download." in history


# ---------------------------------------------------------------------------
# Log and History hygiene
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("app", ALL_APPS)
async def test_no_secret_or_url_in_logs_or_history_end_to_end(app, tmp_path):
    secret = "SECRETKEY123"
    host = "arr.internal"
    base = f"http://{host}:7878"
    err = httpx.ReadTimeout(f"timed out talking to {base}/api/v3/command?apikey={secret}")
    fake = _FakeArr(app, post_script=[err, err])
    client = _client(app, fake, key=secret, base=base)
    db = await _db(tmp_path)
    messages: list[str] = []
    sink_id = logger.add(lambda m: messages.append(str(m)), level="TRACE")
    try:
        await _run_cycle(app, client, db)
        rows = await _rows(db, app)
    finally:
        logger.remove(sink_id)
        await client.close()
        await db.close()
    assert len(fake.posts) == 1
    assert [r["outcome"] for r in rows] == ["unconfirmed"]
    stored = " ".join(f"{r['item_name']} {r['detail']}" for r in rows)
    everything = " ".join(messages) + " " + stored
    assert secret not in everything
    assert host not in everything


async def test_history_data_lists_unconfirmed_row(tmp_path):
    fake = _FakeArr("radarr", post_script=[_timeout()])
    client = _client("radarr", fake)
    db = await _db(tmp_path)
    try:
        await _run_cycle("radarr", client, db)
        page = await get_search_history(db, outcome_filter=["unconfirmed"])
    finally:
        await client.close()
        await db.close()
    assert page["total"] == 1
