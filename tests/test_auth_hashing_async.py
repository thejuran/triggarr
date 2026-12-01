"""Tests for off-the-event-loop password hashing.

Sections:
1. Async wrapper unit tests: results match the sync functions, and at most two
   hash operations run at once (this file's first section).
2. Reservation limiter tests (added with the sign-in limiter work).
3. Request-path tests: responsiveness and burst evidence, plus pins for behavior
   that must not change (the last section of this file).

Tests read new names as ``auth_mod.<name>`` inside the test body so that a
missing name fails only that test.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import contextlib
import gc
import threading
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from loguru import logger

import triggarr.auth as auth_mod
from tests.test_auth_routes import (
    _TEST_PASSWORD,
    _TEST_PASSWORD_HASH,
    _TEST_SESSION_SECRET,
    _configured_auth,
    _make_route_app,
)
from tests.test_reset import _configured_reset_auth, _init_toml, _make_reset_app
from triggarr.auth import sign_session
from triggarr.web.disconnect import ClientDisconnectWatch
from triggarr.web.middleware import AuthMiddleware, OriginCheckMiddleware, SecurityHeadersMiddleware
from triggarr.web.routes import _login_failures, _record_failure, _reset_rate_limiter, auth_state, router

_PASSWORD = "correct-horse"
_HASH = auth_mod.hash_password(_PASSWORD)


class _BcryptGate:
    """Wrap a real bcrypt function so tests can hold calls inside the worker thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self.started = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self.finished = 0
        self.loop_blocked = False

    def release(self) -> None:
        self._event.set()

    def wrap(self, fn: Callable):
        def wrapped(*args, **kwargs):
            with self._lock:
                self.started += 1
                self.in_flight += 1
                self.max_in_flight = max(self.max_in_flight, self.in_flight)
            if not self._event.wait(timeout=3):
                self.loop_blocked = True
                self._event.set()
            try:
                return fn(*args, **kwargs)
            finally:
                with self._lock:
                    self.in_flight -= 1
                    self.finished += 1

        return wrapped


async def _wait_until(predicate: Callable[[], bool]) -> bool:
    for _ in range(600):
        if predicate():
            return True
        await asyncio.sleep(0.005)
    return predicate()


def _gate_checkpw(monkeypatch) -> _BcryptGate:
    gate = _BcryptGate()
    monkeypatch.setattr(auth_mod.bcrypt, "checkpw", gate.wrap(auth_mod.bcrypt.checkpw))
    return gate


async def test_async_parity_verify_results():
    verify = auth_mod.verify_password_async
    assert await verify(_PASSWORD, _HASH) is True
    assert await verify("wrong", _HASH) is False
    assert await verify("a" * 73, _HASH) is False
    assert await verify("€" * 25, _HASH) is False
    assert await verify(_PASSWORD, "not-a-hash") is False
    assert await verify(_PASSWORD, "") is False


async def test_async_parity_hash_format_and_cost():
    first = await auth_mod.hash_password_async(_PASSWORD)
    second = await auth_mod.hash_password_async(_PASSWORD)
    assert first.startswith("$2b$12$")
    assert auth_mod.verify_password(_PASSWORD, first)
    assert first != second


async def test_async_parity_hash_over_72_bytes_raises_value_error():
    with pytest.raises(ValueError, match="72 bytes or fewer"):
        await auth_mod.hash_password_async("a" * 73)
    assert auth_mod._get_hash_limiter().borrowed_tokens == 0


async def test_hash_cap_never_exceeds_two_under_burst(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    tasks = [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(6)]
    limiter = auth_mod._get_hash_limiter()
    assert await _wait_until(lambda: gate.in_flight == 2 and limiter.statistics().tasks_waiting == 4)
    assert gate.in_flight == 2
    assert limiter.borrowed_tokens == 2
    assert limiter.total_tokens == 2
    assert limiter.statistics().tasks_waiting == 4
    gate.release()
    results = await asyncio.gather(*tasks)
    assert results == [True] * 6
    assert gate.max_in_flight == 2
    assert gate.loop_blocked is False
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)


async def test_hash_cap_shared_by_hash_and_verify(monkeypatch):
    gate = _BcryptGate()
    monkeypatch.setattr(auth_mod.bcrypt, "checkpw", gate.wrap(auth_mod.bcrypt.checkpw))
    monkeypatch.setattr(auth_mod.bcrypt, "hashpw", gate.wrap(auth_mod.bcrypt.hashpw))
    tasks = [asyncio.create_task(auth_mod.hash_password_async(_PASSWORD)) for _ in range(2)]
    tasks += [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(2)]
    assert await _wait_until(lambda: gate.in_flight == 2)
    for _ in range(20):
        await asyncio.sleep(0.005)
    assert gate.max_in_flight == 2
    gate.release()
    await asyncio.gather(*tasks)
    assert gate.max_in_flight == 2
    assert gate.finished == 4


async def test_hash_cap_is_one_on_single_core(monkeypatch):
    monkeypatch.setattr(auth_mod.os, "cpu_count", lambda: 1)
    auth_mod._reset_hash_limiters()
    gate = _gate_checkpw(monkeypatch)
    tasks = [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(3)]
    assert await _wait_until(lambda: gate.in_flight == 1)
    for _ in range(20):
        await asyncio.sleep(0.005)
    assert gate.max_in_flight == 1
    gate.release()
    assert await asyncio.gather(*tasks) == [True] * 3
    assert gate.max_in_flight == 1
    auth_mod._reset_hash_limiters()


@pytest.mark.parametrize(("cores", "expected"), [(None, 1), (1, 1), (2, 2), (8, 2)])
def test_hash_cap_concurrency_from_cpu_count(monkeypatch, cores, expected):
    monkeypatch.setattr(auth_mod.os, "cpu_count", lambda: cores)
    assert auth_mod._hash_concurrency() == expected


def test_hash_cap_limiter_is_per_event_loop():
    async def one_run():
        ok = await auth_mod.verify_password_async(_PASSWORD, _HASH)
        return ok, auth_mod._get_hash_limiter()

    first_ok, first_limiter = asyncio.run(one_run())
    second_ok, second_limiter = asyncio.run(one_run())
    assert first_ok is True
    assert second_ok is True
    assert first_limiter is not second_limiter


async def test_abort_if_true_raises_without_hashing_and_frees_the_slot(monkeypatch):
    from triggarr.auth import PasswordCheckAborted

    gate = _gate_checkpw(monkeypatch)
    gate.release()
    with pytest.raises(PasswordCheckAborted):
        await auth_mod.verify_password_async(_PASSWORD, _HASH, abort_if=lambda: True)
    assert gate.started == 0
    assert auth_mod._get_hash_limiter().borrowed_tokens == 0


async def test_abort_if_false_matches_no_abort_if():
    verify = auth_mod.verify_password_async
    assert await verify(_PASSWORD, _HASH, abort_if=lambda: False) is True
    assert await verify("wrong", _HASH, abort_if=lambda: False) is False
    assert auth_mod._get_hash_limiter().borrowed_tokens == 0


async def test_abort_if_error_propagates_and_frees_the_slot():
    def boom() -> bool:
        raise RuntimeError("abort check failed")

    with pytest.raises(RuntimeError, match="abort check failed"):
        await auth_mod.verify_password_async(_PASSWORD, _HASH, abort_if=boom)
    assert auth_mod._get_hash_limiter().borrowed_tokens == 0


async def test_abort_if_is_evaluated_only_after_a_slot_is_handed_over(monkeypatch):
    from triggarr.auth import PasswordCheckAborted

    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    holders = [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(2)]
    assert await _wait_until(lambda: gate.in_flight == 2)
    calls: list[int] = []

    def abort_if() -> bool:
        calls.append(limiter.borrowed_tokens)
        return True

    third = asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH, abort_if=abort_if))
    assert await _wait_until(lambda: limiter.statistics().tasks_waiting == 1)
    for _ in range(10):
        await asyncio.sleep(0.005)
    assert calls == []
    gate.release()
    with pytest.raises(PasswordCheckAborted):
        await third
    assert len(calls) == 1
    assert calls[0] >= 1  # the handed-over slot is counted as taken when the hook runs
    assert await asyncio.gather(*holders) == [True, True]
    assert gate.started == 2
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)


async def test_hash_cap_does_not_block_default_executor(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    tasks = [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(3)]
    assert await _wait_until(lambda: gate.in_flight == 2 and limiter.statistics().tasks_waiting == 1)
    assert await asyncio.get_running_loop().run_in_executor(None, lambda: 1) == 1
    gate.release()
    await asyncio.gather(*tasks)
    assert gate.loop_blocked is False


async def test_hash_cap_wrappers_use_patched_sync_core(monkeypatch):
    monkeypatch.setattr(auth_mod, "verify_password", lambda p, h: True)
    assert await auth_mod.verify_password_async("x", "y") is True


def _start_verifies(count: int) -> list[asyncio.Task]:
    return [asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH)) for _ in range(count)]


async def _cancel_and_wait(task: asyncio.Task) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_cancel_running_hash_keeps_slot_until_hash_finishes(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    first, second = _start_verifies(2)
    assert await _wait_until(lambda: gate.in_flight == 2)
    await _cancel_and_wait(first)
    assert limiter.borrowed_tokens == 2
    assert gate.in_flight == 2
    third = asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH))
    assert await _wait_until(lambda: limiter.statistics().tasks_waiting == 1)
    assert gate.started == 2
    gate.release()
    assert await third is True
    assert await second is True
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)


async def test_cancel_burst_never_exceeds_cap(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    tasks = _start_verifies(6)
    assert await _wait_until(lambda: gate.in_flight == 2 and limiter.statistics().tasks_waiting == 4)
    for task in tasks[:2]:
        task.cancel()
    for _ in range(40):
        await asyncio.sleep(0.005)
        assert gate.max_in_flight == 2
        assert gate.started == 2
    gate.release()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(r, asyncio.CancelledError) for r in results[:2])
    assert results[2:] == [True] * 4
    assert gate.max_in_flight == 2


async def test_cancel_capacity_restored_after_burst_with_disconnects(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    tasks = _start_verifies(6)
    assert await _wait_until(lambda: gate.in_flight == 2)
    for task in tasks[:2]:
        task.cancel()
    for _ in range(20):
        await asyncio.sleep(0.005)
    assert limiter.borrowed_tokens == 2
    gate.release()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert gate.max_in_flight == 2
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
    fresh = _gate_checkpw(monkeypatch)
    pair = _start_verifies(2)
    assert await _wait_until(lambda: fresh.in_flight == 2)
    fresh.release()
    assert await asyncio.gather(*pair) == [True, True]
    assert limiter.borrowed_tokens == 0


async def test_cancel_waiting_hash_holds_no_slot(monkeypatch):
    gate = _gate_checkpw(monkeypatch)
    limiter = auth_mod._get_hash_limiter()
    running = _start_verifies(2)
    assert await _wait_until(lambda: gate.in_flight == 2)
    waiting = asyncio.create_task(auth_mod.verify_password_async(_PASSWORD, _HASH))
    assert await _wait_until(lambda: limiter.statistics().tasks_waiting == 1)
    await _cancel_and_wait(waiting)
    assert limiter.statistics().tasks_waiting == 0
    assert limiter.borrowed_tokens == 2
    gate.release()
    assert await asyncio.gather(*running) == [True, True]
    assert gate.started == 2
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)


async def test_cancel_right_after_first_checkpoint_does_not_leak_slots():
    limiter = auth_mod._get_hash_limiter()
    for _ in range(2):
        task = asyncio.create_task(auth_mod._run_bounded(lambda: 1))
        await asyncio.sleep(0)
        await _cancel_and_wait(task)
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
    assert limiter.statistics().tasks_waiting == 0
    assert await asyncio.wait_for(auth_mod.verify_password_async(_PASSWORD, _HASH), timeout=10) is True
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)


async def test_cancel_after_slot_handed_to_waiter_passes_it_on():
    # The autouse fixture pins a two-slot limiter, so the third acquire queues on any host.
    limiter = auth_mod._get_hash_limiter()
    assert limiter.total_tokens == 2
    await asyncio.wait_for(limiter.acquire(), timeout=5)
    await asyncio.wait_for(limiter.acquire(), timeout=5)
    waiter = asyncio.create_task(limiter.acquire())
    await asyncio.sleep(0)
    assert limiter.statistics().tasks_waiting == 1
    limiter.release()  # hands the freed slot to the waiter before it resumes
    await _cancel_and_wait(waiter)
    assert limiter.borrowed_tokens == 1
    assert limiter.statistics().tasks_waiting == 0
    limiter.release()
    assert limiter.borrowed_tokens == 0


async def test_release_without_a_taken_slot_raises():
    limiter = auth_mod._HashSlots(2)
    with pytest.raises(RuntimeError):
        limiter.release()
    assert limiter.borrowed_tokens == 0
    await limiter.acquire()
    limiter.release()
    with pytest.raises(RuntimeError):
        limiter.release()
    assert limiter.borrowed_tokens == 0
    assert limiter.statistics().tasks_waiting == 0


def _failing_hashpw(monkeypatch) -> tuple[threading.Event, threading.Event]:
    started = threading.Event()
    proceed = threading.Event()

    def boom(*args, **kwargs):
        started.set()
        proceed.wait(timeout=3)
        raise RuntimeError("boom-SENTINEL-93")

    monkeypatch.setattr(auth_mod.bcrypt, "hashpw", boom)
    return started, proceed


async def test_cancel_then_worker_error_is_reported_without_sensitive_details(monkeypatch):
    started, proceed = _failing_hashpw(monkeypatch)
    captured: list = []
    sink_id = logger.add(captured.append, level="DEBUG")
    try:
        limiter = auth_mod._get_hash_limiter()
        task = asyncio.create_task(auth_mod.hash_password_async("pw-SENTINEL-93"))
        assert await _wait_until(started.is_set)
        await _cancel_and_wait(task)
        proceed.set()
        assert await _wait_until(lambda: any(m.record["name"] == "triggarr.auth" for m in captured))
        assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
    finally:
        logger.remove(sink_id)
    records = [m.record for m in captured if m.record["name"] == "triggarr.auth"]
    assert len(records) == 1
    record = records[0]
    assert record["level"].name == "ERROR"
    assert "RuntimeError" in record["message"]
    assert record["exception"] is None
    rendered = str(captured[-1]) + record["message"]
    for forbidden in ("pw-SENTINEL-93", "boom-SENTINEL-93", "$2b$"):
        assert forbidden not in rendered


async def test_cancel_then_worker_error_is_retrieved_and_slot_released(monkeypatch):
    started, proceed = _failing_hashpw(monkeypatch)
    contexts: list[dict] = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _loop, ctx: contexts.append(ctx))
    limiter = auth_mod._get_hash_limiter()
    task = asyncio.create_task(auth_mod.hash_password_async("pw"))
    assert await _wait_until(started.is_set)
    await _cancel_and_wait(task)
    proceed.set()
    assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
    gc.collect()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert not [c for c in contexts if "never retrieved" in str(c.get("message", ""))]
    assert limiter.borrowed_tokens == 0


async def test_worker_error_propagates_to_waiting_caller(monkeypatch):
    _started, proceed = _failing_hashpw(monkeypatch)
    proceed.set()
    captured: list = []
    sink_id = logger.add(captured.append, level="DEBUG")
    try:
        limiter = auth_mod._get_hash_limiter()
        with pytest.raises(RuntimeError, match="boom-SENTINEL-93"):
            await auth_mod.hash_password_async("pw")
        assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
        await asyncio.sleep(0.02)
    finally:
        logger.remove(sink_id)
    assert not [m for m in captured if m.record["name"] == "triggarr.auth"]


# ---------------------------------------------------------------------------
# Section 2: reservation limiter
# ---------------------------------------------------------------------------

_IP = "1.2.3.4"


def _limiter(**kwargs):
    from triggarr.web.rate_limit import AttemptLimiter

    return AttemptLimiter(**kwargs)


def _set_clock(monkeypatch, value: float) -> None:
    import time

    monkeypatch.setattr(time, "monotonic", lambda: value)


def test_reserve_under_limit_returns_reservation_and_counts():
    limiter = _limiter()
    reservation, retry_after = limiter.reserve(_IP)
    assert reservation is not None
    assert reservation.ip == _IP
    assert retry_after == 0
    assert len(limiter.failures[_IP]) == 1


def test_reserve_tenth_allowed_eleventh_refused():
    limiter = _limiter()
    for _ in range(10):
        reservation, _retry = limiter.reserve(_IP)
        assert reservation is not None
    reservation, retry_after = limiter.reserve(_IP)
    assert reservation is None
    assert 0 < retry_after <= 301
    assert len(limiter.failures[_IP]) == 10


def test_reserve_counts_failures_plus_inflight_reservations():
    limiter = _limiter()
    for _ in range(6):
        limiter.record_failure(_IP)
    for _ in range(4):
        assert limiter.reserve(_IP)[0] is not None
    assert limiter.reserve(_IP)[0] is None


def test_reserve_release_removes_only_its_own_entry(monkeypatch):
    limiter = _limiter()
    originals = [1000.0 + i for i in range(9)]
    for t in originals:
        _set_clock(monkeypatch, t)
        limiter.record_failure(_IP)
    _set_clock(monkeypatch, 1050.0)
    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    limiter.release(reservation)
    assert limiter.failures[_IP] == originals


def test_reserve_release_with_equal_timestamps_removes_exactly_one(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    reservations = [limiter.reserve(_IP)[0] for _ in range(3)]
    assert all(r is not None for r in reservations)
    limiter.release(reservations[0])
    assert len(limiter.failures[_IP]) == 2


def test_reserve_release_frees_one_unit_of_allowance():
    limiter = _limiter()
    for _ in range(9):
        limiter.record_failure(_IP)
    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    assert limiter.reserve(_IP)[0] is None
    limiter.release(reservation)
    assert limiter.reserve(_IP)[0] is not None


def test_reserve_release_tolerates_missing_state(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    limiter.reset()
    limiter.release(reservation)  # address gone

    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    limiter.failures[_IP].clear()  # entry gone, address key present
    limiter.release(reservation)

    _set_clock(monkeypatch, 1000.0)
    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    _set_clock(monkeypatch, 1400.0)
    assert limiter.check(_IP) == (False, 0)  # pruned by expiry
    limiter.release(reservation)

    _set_clock(monkeypatch, 2000.0)
    reservation, _retry = limiter.reserve(_IP)
    assert reservation is not None
    limiter.release(reservation)
    assert _IP not in limiter.failures


def test_reservation_expires_with_window(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    assert limiter.reserve(_IP)[0] is not None
    _set_clock(monkeypatch, 1301.0)
    assert limiter.check(_IP) == (False, 0)
    assert _IP not in limiter.failures


def test_reservation_retry_after_from_earliest_entry_when_inflight_is_oldest(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    assert limiter.reserve(_IP)[0] is not None
    _set_clock(monkeypatch, 1100.0)
    for _ in range(9):
        limiter.record_failure(_IP)
    _set_clock(monkeypatch, 1200.2)
    reservation, retry_after = limiter.reserve(_IP)
    assert reservation is None
    assert retry_after == 100


def test_reservation_retry_after_from_earliest_entry_when_failure_is_oldest(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    limiter.record_failure(_IP)
    _set_clock(monkeypatch, 1100.0)
    for _ in range(9):
        assert limiter.reserve(_IP)[0] is not None
    _set_clock(monkeypatch, 1200.2)
    reservation, retry_after = limiter.reserve(_IP)
    assert reservation is None
    assert retry_after == 100


@pytest.mark.parametrize("remaining", [0.2, 59.0, 60.0, 99.8, 299.9])
def test_reservation_retry_after_never_understates(monkeypatch, remaining):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    for _ in range(10):
        limiter.record_failure(_IP)
    _set_clock(monkeypatch, 1000.0 + 300 - remaining)
    reservation, retry_after = limiter.reserve(_IP)
    assert reservation is None
    assert retry_after >= remaining
    assert retry_after <= remaining + 1
    assert retry_after >= 1


def test_reserve_evicts_oldest_address_at_capacity(monkeypatch):
    limiter = _limiter(max_tracked_ips=2)
    _set_clock(monkeypatch, 1000.0)
    res_a, _ = limiter.reserve("A")
    _set_clock(monkeypatch, 1001.0)
    assert limiter.reserve("B")[0] is not None
    _set_clock(monkeypatch, 1002.0)
    assert limiter.reserve("C")[0] is not None
    assert "A" not in limiter.failures
    assert "B" in limiter.failures
    assert "C" in limiter.failures
    assert res_a is not None
    limiter.release(res_a)
    assert "A" not in limiter.failures


def test_rate_limiters_do_not_share_state():
    first = _limiter()
    second = _limiter()
    for _ in range(10):
        first.record_failure(_IP)
    assert first.check(_IP)[0] is True
    assert second.check(_IP) == (False, 0)


def test_reserve_and_release_have_no_await_points():
    import ast
    import inspect
    from pathlib import Path

    import triggarr.web.rate_limit as rate_limit_mod

    limiter = _limiter()
    for name in ("check", "record_failure", "reserve", "release", "reset"):
        assert not inspect.iscoroutinefunction(getattr(limiter, name))
    tree = ast.parse(Path(rate_limit_mod.__file__).read_text())
    banned = (ast.Await, ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor)
    assert not [n for n in ast.walk(tree) if isinstance(n, banned)]


def test_rate_limit_check_and_record_match_existing_rules(monkeypatch):
    limiter = _limiter()
    _set_clock(monkeypatch, 1000.0)
    for _ in range(9):
        limiter.record_failure(_IP)
    assert limiter.check(_IP)[0] is False
    limiter.record_failure(_IP)
    limited, retry_after = limiter.check(_IP)
    assert limited is True
    assert 0 < retry_after <= 301
    assert limiter.check("9.9.9.9") == (False, 0)
    _set_clock(monkeypatch, 1301.0)
    assert limiter.check(_IP) == (False, 0)
    assert _IP not in limiter.failures


def test_reserve_attempt_shares_state_with_existing_rate_limit_helpers():
    import triggarr.web.routes as routes_mod

    reservation, retry_after = routes_mod._reserve_attempt(_IP)
    assert reservation is not None
    assert retry_after == 0
    assert len(routes_mod._login_failures[_IP]) == 1
    for _ in range(9):
        routes_mod._record_failure(_IP)
    assert routes_mod._check_rate_limit(_IP)[0] is True
    refused, retry_after = routes_mod._reserve_attempt(_IP)
    assert refused is None
    assert retry_after > 0


def test_release_attempt_frees_only_its_own_unit_in_login_state():
    import triggarr.web.routes as routes_mod

    for _ in range(9):
        routes_mod._record_failure(_IP)
    reservation, _retry = routes_mod._reserve_attempt(_IP)
    assert reservation is not None
    routes_mod._release_attempt(reservation)
    assert len(routes_mod._login_failures[_IP]) == 9
    assert routes_mod._check_rate_limit(_IP)[0] is False


def test_reset_rate_limiter_clears_reservations():
    import triggarr.web.routes as routes_mod

    for _ in range(10):
        assert routes_mod._reserve_attempt(_IP)[0] is not None
    routes_mod._reset_rate_limiter()
    assert routes_mod._login_failures == {}
    assert routes_mod._reserve_attempt(_IP)[0] is not None


def test_login_failures_is_the_limiter_state():
    import triggarr.web.routes as routes_mod

    assert routes_mod._login_failures is routes_mod._login_limiter.failures
    limiter = routes_mod._login_limiter
    assert (limiter.max_attempts, limiter.window_seconds, limiter.max_tracked_ips) == (10, 300, 10000)


# ---------------------------------------------------------------------------
# Request-path tests
#
# Every test drives real requests through the real handlers on the test's own
# event loop (httpx over ASGITransport, never TestClient). Bcrypt is held
# behind a threading gate: when a handler runs it on the event loop, the gate's
# wait blocks the loop and times out, which flags ``loop_blocked``.
# ---------------------------------------------------------------------------

_ADDR = "9.9.9.9"
_PRE_V215_PASSWORD = "legacy-fake-pass-1"
# Hash of the fake password above, produced before the async work existed.
_PRE_V215_HASH = "$2b$12$Y5EYyFfT1RZ4AZzsh9t4ZOBp2HwSTrAdKBXNKlfnvUzoOUkfu90Xu"
_LOOP_BLOCKED_MSG = "event loop was blocked while the password work ran"
_CONFIG_TEXT = '[general]\nlog_level = "info"\n'


@pytest.fixture(autouse=True)
def _reset_request_path_state(monkeypatch):
    """Restore module-level auth state and hash limiters around every test.

    Pins a two-core host so tests that assume a two-slot limiter pass on any
    machine. Tests that check other core counts set their own value.
    """
    original = dict(auth_state)
    monkeypatch.setattr(auth_mod.os, "cpu_count", lambda: 2)
    auth_mod._reset_hash_limiters()
    yield
    auth_state.clear()
    auth_state.update(original)
    auth_mod._reset_hash_limiters()


def _gate_hashpw(monkeypatch) -> _BcryptGate:
    gate = _BcryptGate()
    monkeypatch.setattr(auth_mod.bcrypt, "hashpw", gate.wrap(auth_mod.bcrypt.hashpw))
    return gate


def _assert_loop_free(*gates: _BcryptGate) -> None:
    for gate in gates:
        assert gate.loop_blocked is False, _LOOP_BLOCKED_MSG


async def _wait_gate(predicate: Callable[[], bool], *gates: _BcryptGate) -> None:
    """Wait for ``predicate``; the loop-blocked check comes first so it is the failure reported."""
    reached = await _wait_until(predicate)
    _assert_loop_free(*gates)
    assert reached, "expected condition was not reached"


def _client(app: FastAPI, host: str = _ADDR, *, raise_app_exceptions: bool = True) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(host, 123), raise_app_exceptions=raise_app_exceptions)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def _spawn(tasks: list[asyncio.Task], coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    tasks.append(task)
    return task


async def _settle(gates, tasks: list[asyncio.Task]) -> None:
    """Release every gate and finish or cancel leftover tasks so a failed test leaves nothing running."""
    for gate in gates:
        gate.release()
    pending = [t for t in tasks if not t.done()]
    if pending:
        _, still = await asyncio.wait(pending, timeout=10)
        for task in still:
            task.cancel()
        await asyncio.gather(*still, return_exceptions=True)
    for task in tasks:
        if task.done() and not task.cancelled():
            task.exception()


@contextlib.asynccontextmanager
async def _scenario(app: FastAPI, *gates: _BcryptGate, host: str = _ADDR):
    tasks: list[asyncio.Task] = []
    client = _client(app, host)
    try:
        yield client, tasks
    finally:
        await _settle(gates, tasks)
        await client.aclose()


def _login(client: httpx.AsyncClient, password: str = _TEST_PASSWORD, username: str = "admin"):
    return client.post("/login", data={"username": username, "password": password})


def _basic_header(password: str = _TEST_PASSWORD, username: str = "admin") -> dict[str, str]:
    encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"Authorization": f"Basic {encoded}"}


def _session_header() -> dict[str, str]:
    return {"cookie": f"triggarr_session={sign_session('admin', _TEST_SESSION_SECRET)}"}


def _basic_app(password_hash: str = _TEST_PASSWORD_HASH) -> FastAPI:
    app = _make_route_app(_configured_auth(method="Basic", password_hash=password_hash))

    @app.get("/probe")
    async def probe() -> dict[str, bool]:
        return {"ok": True}

    return app


def _config_file(tmp_path: Path) -> Path:
    path = tmp_path / "triggarr.toml"
    path.write_text(_CONFIG_TEXT)
    return path


def _production_stack_app() -> FastAPI:
    """Real routes behind the three middleware layers, in the order triggarr/__main__.py adds them."""
    base = _make_route_app(_configured_auth())
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    static_dir = Path(__file__).resolve().parent.parent / "triggarr" / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.include_router(router)
    app.state = base.state
    return app


def _change_form(current: str, new: str) -> dict[str, str]:
    return {"current_password": current, "new_password": new, "confirm_password": new}


class _RawLogin:
    """Drive POST /login straight through the ASGI interface.

    httpx cannot disconnect mid-request without cancelling the app task, so
    this delivers a real ``http.disconnect`` message and never cancels.
    """

    def __init__(
        self,
        app: FastAPI,
        *,
        host: str = _ADDR,
        password: str = _TEST_PASSWORD,
        receive_error: Exception | None = None,
    ) -> None:
        self._body = urlencode({"username": "admin", "password": password}).encode()
        self._receive_error = receive_error
        self._body_sent = False
        self._disconnect = asyncio.Event()
        self.delivered = 0
        self.messages: list[dict] = []
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/login",
            "raw_path": b"/login",
            "root_path": "",
            "query_string": b"",
            "headers": [
                (b"host", b"test"),
                (b"origin", b"http://test"),
                (b"content-type", b"application/x-www-form-urlencoded"),
                (b"content-length", str(len(self._body)).encode()),
            ],
            "client": (host, 123),
            "server": ("test", 80),
        }
        self.task = asyncio.create_task(app(scope, self._receive, self._send))

    async def _receive(self) -> dict:
        if not self._body_sent:
            self._body_sent = True
            return {"type": "http.request", "body": self._body, "more_body": False}
        if self._receive_error is not None:
            raise self._receive_error
        await self._disconnect.wait()
        self.delivered += 1
        return {"type": "http.disconnect"}

    async def _send(self, message: dict) -> None:
        self.messages.append(message)

    def deliver_disconnect(self) -> None:
        self._disconnect.set()

    @property
    def status(self) -> int | None:
        for message in self.messages:
            if message["type"] == "http.response.start":
                return message["status"]
        return None

    @property
    def has_session_cookie(self) -> bool:
        for message in self.messages:
            if message["type"] == "http.response.start":
                for name, value in message.get("headers", []):
                    if name.lower() == b"set-cookie" and value.startswith(b"triggarr_session="):
                        return True
        return False

    async def finish(self) -> None:
        """Wait for the app call to end on its own; never cancels it."""
        await asyncio.wait_for(asyncio.gather(self.task, return_exceptions=True), timeout=15)


async def _disconnect_before_result(app: FastAPI, monkeypatch) -> None:
    gate = _gate_checkpw(monkeypatch)
    raw: _RawLogin | None = None
    try:
        raw = _RawLogin(app)
        await _wait_gate(lambda: gate.started == 1, gate)
        raw.deliver_disconnect()
        await _wait_gate(lambda: raw.delivered >= 1, gate)
        for _ in range(10):
            await asyncio.sleep(0.005)
        assert not raw.task.done()
        assert gate.finished == 0
        gate.release()
        await raw.task
        _assert_loop_free(gate)
        assert len(_login_failures.get(_ADDR, [])) == 1
        assert raw.has_session_cookie is False
        assert raw.status != 303
        assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)
        async with _client(app) as client:
            resp = await _login(client)
        assert resp.status_code == 303
        assert len(_login_failures.get(_ADDR, [])) == 1
    finally:
        gate.release()
        if raw is not None:
            await raw.finish()


class TestRequestPathOffload:
    """Fail on handlers that run bcrypt on the event loop; pass once they do not."""

    async def test_responsiveness_login_health_completes_while_check_in_flight(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            login = _spawn(tasks, _login(client))
            await _wait_gate(lambda: gate.started == 1, gate)
            health = await client.get("/health")
            assert health.status_code == 200
            assert not login.done()
            assert gate.finished == 0
            gate.release()
            resp = await login
            assert resp.status_code == 303
            assert "triggarr_session" in resp.headers.get("set-cookie", "")
            _assert_loop_free(gate)

    async def test_responsiveness_setup_health_completes_while_hash_in_flight(self, monkeypatch, tmp_path):
        app = _make_route_app(config_path=_config_file(tmp_path))
        gate = _gate_hashpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            setup = _spawn(
                tasks,
                client.post(
                    "/setup",
                    data={"username": "admin", "password": "test123", "confirm_password": "test123"},
                ),
            )
            await _wait_gate(lambda: gate.started == 1, gate)
            health = await client.get("/health")
            assert health.status_code == 200
            assert not setup.done()
            assert gate.finished == 0
            gate.release()
            resp = await setup
            assert resp.status_code == 200
            assert "Account Created" in resp.text
            _assert_loop_free(gate)

    async def test_responsiveness_change_password_health_completes_during_verify_and_hash(
        self, monkeypatch, tmp_path
    ):
        app = _make_route_app(_configured_auth(), _config_file(tmp_path))
        verify_gate = _gate_checkpw(monkeypatch)
        hash_gate = _gate_hashpw(monkeypatch)
        async with _scenario(app, verify_gate, hash_gate) as (client, tasks):
            change = _spawn(
                tasks,
                client.post(
                    "/settings/password",
                    data=_change_form(_TEST_PASSWORD, "newpass456"),
                    headers=_session_header(),
                ),
            )
            await _wait_gate(lambda: verify_gate.started == 1, verify_gate, hash_gate)
            assert (await client.get("/health")).status_code == 200
            assert not change.done()
            assert verify_gate.finished == 0
            verify_gate.release()
            await _wait_gate(lambda: hash_gate.started == 1, verify_gate, hash_gate)
            assert (await client.get("/health")).status_code == 200
            assert not change.done()
            assert hash_gate.finished == 0
            hash_gate.release()
            resp = await change
            assert resp.status_code == 200
            assert "Password updated" in resp.text
            _assert_loop_free(verify_gate, hash_gate)

    async def test_responsiveness_reset_health_completes_while_hash_in_flight(self, monkeypatch, tmp_path):
        config_path = tmp_path / "triggarr.toml"
        _init_toml(config_path)
        app = _make_reset_app(auth_config=_configured_reset_auth(), config_path=config_path)
        token = "offload-token-93"
        app.state.reset_token = (token, time.monotonic() + 900)
        gate = _gate_hashpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            confirm = _spawn(
                tasks,
                client.post(
                    "/reset/confirm",
                    data={"token": token, "new_password": "newpass789!", "confirm_password": "newpass789!"},
                ),
            )
            await _wait_gate(lambda: gate.started == 1, gate)
            assert (await client.get("/health")).status_code == 200
            assert not confirm.done()
            assert gate.finished == 0
            gate.release()
            resp = await confirm
            assert resp.status_code == 303
            _assert_loop_free(gate)

    async def test_responsiveness_basic_auth_health_completes_while_check_in_flight(self, monkeypatch):
        app = _basic_app()
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            protected = _spawn(tasks, client.get("/probe", headers=_basic_header()))
            await _wait_gate(lambda: gate.started == 1, gate)
            assert (await client.get("/health")).status_code == 200
            assert not protected.done()
            assert gate.finished == 0
            gate.release()
            resp = await protected
            assert resp.status_code == 200
            assert "triggarr_session" in resp.headers.get("set-cookie", "")
            _assert_loop_free(gate)

    async def test_responsiveness_scheduled_job_runs_while_check_in_flight(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        job_ran = asyncio.Event()
        scheduler = AsyncIOScheduler()

        async def job() -> None:
            job_ran.set()

        try:
            async with _scenario(app, gate) as (client, tasks):
                _spawn(tasks, _login(client))
                await _wait_gate(lambda: gate.started == 1, gate)
                scheduler.start()
                scheduler.add_job(job, trigger="date")
                await asyncio.wait_for(job_ran.wait(), timeout=5)
                assert gate.finished == 0
                _assert_loop_free(gate)
                gate.release()
        finally:
            if scheduler.running:
                scheduler.shutdown(wait=False)

    async def test_responsiveness_real_cost12_login_heartbeat(self):
        app = _make_route_app(_configured_auth())
        began = time.perf_counter()
        assert auth_mod.verify_password(_TEST_PASSWORD, _TEST_PASSWORD_HASH)
        hash_time = time.perf_counter() - began
        stop = asyncio.Event()

        async def heartbeat() -> float:
            worst = 0.0
            last = time.perf_counter()
            while not stop.is_set():
                await asyncio.sleep(0.001)
                now = time.perf_counter()
                worst = max(worst, now - last)
                last = now
            return worst

        beat = asyncio.create_task(heartbeat())
        try:
            async with _client(app) as client:
                await asyncio.sleep(0.02)
                resp = await _login(client)
        finally:
            stop.set()
            max_gap = await beat
        assert resp.status_code == 303
        assert max_gap < 0.5 * hash_time, (
            f"largest heartbeat gap {max_gap:.3f}s against a {hash_time:.3f}s check: "
            "the event loop was blocked while the password work ran"
        )

    async def test_responsiveness_basic_auth_flood_never_exceeds_hash_cap(self, monkeypatch):
        app = _basic_app()
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            requests = [_spawn(tasks, client.get("/probe", headers=_basic_header())) for _ in range(6)]
            await _wait_gate(lambda: gate.in_flight == 2, gate)
            assert (await client.get("/health")).status_code == 200
            assert gate.max_in_flight == 2
            gate.release()
            results = await asyncio.gather(*requests)
            assert [r.status_code for r in results] == [200] * 6
            assert gate.max_in_flight == 2
            _assert_loop_free(gate)
            assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)

    async def test_login_burst_30_wrong_passwords_at_most_10_checks(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            logins = [_spawn(tasks, _login(client, "wrong-password")) for _ in range(30)]
            await _wait_gate(lambda: sum(t.done() for t in logins) >= 20, gate)
            refused = [t for t in logins if t.done()]
            assert len(refused) == 20
            for task in refused:
                resp = task.result()
                assert resp.status_code == 429
                assert "Too many login attempts" in resp.text
                assert "retry-after" in resp.headers
            assert gate.finished == 0
            assert gate.started <= 2
            gate.release()
            rest = await asyncio.gather(*[t for t in logins if t not in refused])
            assert len(rest) == 10
            for resp in rest:
                assert resp.status_code == 200
                assert "Invalid username or password" in resp.text
            assert gate.started == 10
            assert len(_login_failures[_ADDR]) == 10
            _assert_loop_free(gate)

    async def test_login_reservation_refused_while_success_in_flight_then_unit_released(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        for _ in range(9):
            _record_failure(_ADDR)
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            first = _spawn(tasks, _login(client))
            await _wait_gate(lambda: gate.started == 1, gate)
            refused = await _login(client, "wrong-password")
            assert refused.status_code == 429
            assert gate.started == 1
            gate.release()
            resp = await first
            assert resp.status_code == 303
            assert len(_login_failures[_ADDR]) == 9
            later = await _login(client, "wrong-password")
            assert later.status_code == 200
            _assert_loop_free(gate)

    async def test_login_reservation_kept_when_request_cancelled(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            login = _spawn(tasks, _login(client))
            await _wait_gate(lambda: gate.started == 1, gate)
            login.cancel()
            with pytest.raises(asyncio.CancelledError):
                await login
            assert auth_mod._get_hash_limiter().borrowed_tokens == 1
            gate.release()
            assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)
            assert len(_login_failures.get(_ADDR, [])) == 1
            _assert_loop_free(gate)

    async def test_login_burst_with_cancelled_requests_counts_all_and_restores_capacity(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate) as (client, tasks):
            logins = [_spawn(tasks, _login(client, "wrong-password")) for _ in range(12)]
            await _wait_gate(lambda: gate.in_flight == 2, gate)
            for task in [t for t in logins if not t.done()][:3]:
                task.cancel()
            gate.release()
            await asyncio.gather(*logins, return_exceptions=True)
            assert len(_login_failures.get(_ADDR, [])) == 10
            assert gate.started <= 10
            assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)
            assert (await client.get("/health")).status_code == 200
            _assert_loop_free(gate)

    async def test_login_reservation_kept_when_client_disconnects_before_result(self, monkeypatch):
        await _disconnect_before_result(_make_route_app(_configured_auth()), monkeypatch)

    async def test_login_reservation_kept_when_client_disconnects_while_queued_for_a_slot(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        raw: _RawLogin | None = None
        try:
            async with _scenario(app, gate, host="8.8.8.8") as (client, tasks):
                holders = [_spawn(tasks, _login(client)) for _ in range(2)]
                await _wait_gate(lambda: gate.in_flight == 2, gate)
                raw = _RawLogin(app)
                limiter = auth_mod._get_hash_limiter()
                await _wait_gate(lambda: limiter.statistics().tasks_waiting == 1, gate)
                raw.deliver_disconnect()
                await _wait_gate(lambda: raw.delivered >= 1, gate)
                for _ in range(10):
                    await asyncio.sleep(0.005)
                assert not raw.task.done()
                gate.release()
                results = await asyncio.gather(*holders)
                assert [r.status_code for r in results] == [303, 303]
                await raw.task
                _assert_loop_free(gate)
                # SA-01 (owner decision 2026-12-01): the disconnected login never gets a password check.
                assert gate.started == 2
                assert raw.status == 400
                assert raw.has_session_cookie is False
                assert len(_login_failures.get(_ADDR, [])) == 1
                assert "8.8.8.8" not in _login_failures
                assert gate.max_in_flight == 2
                assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
        finally:
            gate.release()
            if raw is not None:
                await raw.finish()

    async def test_login_queued_client_still_connected_is_checked_as_before(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        async with _scenario(app, gate, host="8.8.8.8") as (client, tasks):
            holders = [_spawn(tasks, _login(client)) for _ in range(2)]
            await _wait_gate(lambda: gate.in_flight == 2, gate)
            queued = _spawn(tasks, _login(client))
            limiter = auth_mod._get_hash_limiter()
            await _wait_gate(lambda: limiter.statistics().tasks_waiting == 1, gate)
            gate.release()
            results = await asyncio.gather(*holders, queued)
            assert [r.status_code for r in results] == [303, 303, 303]
            assert gate.started == 3
            assert "8.8.8.8" not in _login_failures
            assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
            _assert_loop_free(gate)

    async def test_login_aborted_request_hands_its_slot_to_the_next_waiter(self, monkeypatch):
        app = _make_route_app(_configured_auth())
        gate = _gate_checkpw(monkeypatch)
        raw: _RawLogin | None = None
        try:
            async with _scenario(app, gate, host="8.8.8.8") as (client, tasks):
                holders = [_spawn(tasks, _login(client)) for _ in range(2)]
                await _wait_gate(lambda: gate.in_flight == 2, gate)
                raw = _RawLogin(app)
                limiter = auth_mod._get_hash_limiter()
                await _wait_gate(lambda: limiter.statistics().tasks_waiting == 1, gate)
                raw.deliver_disconnect()
                await _wait_gate(lambda: raw.delivered >= 1, gate)
                third = _spawn(tasks, _login(client))
                await _wait_gate(lambda: limiter.statistics().tasks_waiting == 2, gate)
                gate.release()
                results = await asyncio.gather(*holders, third)
                assert [r.status_code for r in results] == [303, 303, 303]
                await raw.task
                assert gate.started == 3
                assert raw.status == 400
                assert await _wait_until(lambda: limiter.borrowed_tokens == 0)
                _assert_loop_free(gate)
        finally:
            gate.release()
            if raw is not None:
                await raw.finish()

    async def test_login_reservation_kept_when_client_disconnects_under_production_middleware_stack(
        self, monkeypatch
    ):
        await _disconnect_before_result(_production_stack_app(), monkeypatch)

    async def test_login_disconnect_watch_failure_does_not_fail_a_correct_sign_in(self, monkeypatch):
        real_checkpw = auth_mod.bcrypt.checkpw
        sentinel = "recv-SENTINEL-93"

        async def run(app: FastAPI) -> None:
            _reset_rate_limiter()
            gate = _BcryptGate()
            monkeypatch.setattr(auth_mod.bcrypt, "checkpw", gate.wrap(real_checkpw))
            records: list[dict] = []
            sink_id = logger.add(lambda message: records.append(message.record), level="WARNING", format="{message}")
            raw: _RawLogin | None = None
            try:
                raw = _RawLogin(app, receive_error=RuntimeError(sentinel))
                await _wait_gate(lambda: gate.started == 1, gate)
                gate.release()
                await raw.task
                _assert_loop_free(gate)
                assert raw.status == 303
                assert raw.has_session_cookie is True
                assert _ADDR not in _login_failures
                watch = [r for r in records if r["name"] == "triggarr.web.disconnect"]
                assert len(watch) == 1
                assert watch[0]["level"].name == "WARNING"
                text = watch[0]["message"] + " " + repr(watch[0]["extra"])
                assert "RuntimeError" in text
                assert "ExceptionGroup" not in text
                for secret in (sentinel, _TEST_PASSWORD, _ADDR):
                    assert secret not in text
                assert await _wait_until(lambda: auth_mod._get_hash_limiter().borrowed_tokens == 0)
            finally:
                logger.remove(sink_id)
                gate.release()
                if raw is not None:
                    await raw.finish()

        await run(_make_route_app(_configured_auth()))
        await run(_production_stack_app())


class TestRequestPathPins:
    """Behavior that must not change; passes before and after the handler changes."""

    async def test_login_reservation_success_refunds_only_its_own_unit(self):
        app = _make_route_app(_configured_auth())
        async with _client(app) as client:
            for _ in range(9):
                assert (await _login(client, "wrong-password")).status_code == 200
            assert (await _login(client)).status_code == 303
            assert len(_login_failures[_ADDR]) == 9
            assert (await _login(client, "wrong-password")).status_code == 200
            assert len(_login_failures[_ADDR]) == 10
            assert (await _login(client, "wrong-password")).status_code == 429

    async def test_login_raw_asgi_without_disconnect_signs_in_and_keeps_no_unit(self):
        app = _make_route_app(_configured_auth())
        raw = _RawLogin(app)
        await raw.finish()
        assert raw.status == 303
        assert raw.has_session_cookie is True
        assert _ADDR not in _login_failures

    async def test_rate_limit_response_wording_and_retry_after_round_up(self):
        app = _make_route_app(_configured_auth())
        async with _client(app) as client:
            now = time.monotonic()
            oldest = now - 200.0
            _login_failures[_ADDR] = [oldest] + [now - 10.0] * 9
            resp = await _login(client)
            remaining = 300 - (time.monotonic() - oldest)
            assert resp.status_code == 429
            retry_after = int(resp.headers["retry-after"])
            assert retry_after in (99, 100)
            assert retry_after >= remaining
            assert "Too many login attempts, try again in 2 minutes" in resp.text

            _reset_rate_limiter()
            now = time.monotonic()
            _login_failures[_ADDR] = [now - 250.0] + [now - 10.0] * 9
            resp = await _login(client)
            assert resp.status_code == 429
            assert "Too many login attempts, try again in 1 minute" in resp.text
            assert "1 minutes" not in resp.text

    async def test_rate_limit_wrong_username_and_empty_fields_count_without_a_check(self, monkeypatch):
        calls: list[int] = []
        real = auth_mod.bcrypt.checkpw

        def counting(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(auth_mod.bcrypt, "checkpw", counting)
        app = _make_route_app(_configured_auth())
        async with _client(app) as client:
            for _ in range(5):
                resp = await _login(client, username="someone-else")
                assert resp.status_code == 200
            for _ in range(5):
                resp = await _login(client, password="")
                assert resp.status_code == 200
            assert (await _login(client)).status_code == 429
        assert calls == []

    async def test_compat_pre_milestone_hash_still_signs_in(self):
        assert auth_mod.verify_password(_PRE_V215_PASSWORD, _PRE_V215_HASH)
        form_app = _make_route_app(_configured_auth(password_hash=_PRE_V215_HASH))
        async with _client(form_app) as client:
            assert (await _login(client, _PRE_V215_PASSWORD)).status_code == 303
        basic_app = _basic_app(_PRE_V215_HASH)
        async with _client(basic_app) as client:
            resp = await client.get("/probe", headers=_basic_header(_PRE_V215_PASSWORD))
            assert resp.status_code == 200

    async def test_compat_wrong_password_rejected_on_every_path(self, tmp_path):
        form_app = _make_route_app(_configured_auth())
        async with _client(form_app) as client:
            resp = await _login(client, "wrong-password")
            assert resp.status_code == 200
            assert "Invalid username or password" in resp.text
        async with _client(_basic_app()) as client:
            resp = await client.get("/probe", headers=_basic_header("wrong-password"))
            assert resp.status_code == 401
            assert resp.headers["www-authenticate"] == 'Basic realm="Triggarr"'
        app = _make_route_app(_configured_auth(), _config_file(tmp_path))
        async with _client(app) as client:
            resp = await client.post(
                "/settings/password", data=_change_form("wrong-password", "newpass456"), headers=_session_header()
            )
            assert "Current password is incorrect" in resp.text
        assert app.state.settings.auth.password_hash.get_secret_value() == _TEST_PASSWORD_HASH

    async def test_compat_over_72_bytes_behaves_as_today_on_every_path(self, tmp_path):
        too_long = "a" * 73
        async with _client(_make_route_app(_configured_auth())) as client:
            resp = await _login(client, too_long)
            assert resp.status_code == 200
            assert "Invalid username or password" in resp.text
            assert len(_login_failures[_ADDR]) == 1
        async with _client(_basic_app()) as client:
            resp = await client.get("/probe", headers=_basic_header(too_long))
            assert resp.status_code == 401
        app = _make_route_app(_configured_auth(), _config_file(tmp_path))
        async with _client(app) as client:
            resp = await client.post(
                "/settings/password", data=_change_form(too_long, "newpass456"), headers=_session_header()
            )
            assert "Current password is incorrect" in resp.text
            resp = await client.post(
                "/settings/password", data=_change_form(_TEST_PASSWORD, too_long), headers=_session_header()
            )
            assert "Password must be 72 characters or fewer" in resp.text
        config_path = tmp_path / "reset.toml"
        _init_toml(config_path)
        reset_app = _make_reset_app(auth_config=_configured_reset_auth(), config_path=config_path)
        reset_app.state.reset_token = ("over72-token", time.monotonic() + 900)
        async with _client(reset_app) as client:
            resp = await client.post(
                "/reset/confirm",
                data={"token": "over72-token", "new_password": too_long, "confirm_password": too_long},
            )
            assert resp.status_code == 200
            assert "Password must be 72 characters or fewer" in resp.text
        setup_app = _make_route_app(config_path=_config_file(tmp_path))
        transport = httpx.ASGITransport(app=setup_app, client=(_ADDR, 123), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/setup", data={"username": "admin", "password": too_long, "confirm_password": too_long}
            )
            assert resp.status_code == 500

    async def test_compat_concurrent_password_changes_only_one_wins(self, tmp_path):
        app = _make_route_app(_configured_auth(), _config_file(tmp_path))
        async with _client(app) as client:
            first, second = await asyncio.gather(
                client.post(
                    "/settings/password", data=_change_form(_TEST_PASSWORD, "newpass-one1"), headers=_session_header()
                ),
                client.post(
                    "/settings/password", data=_change_form(_TEST_PASSWORD, "newpass-two2"), headers=_session_header()
                ),
            )
        outcomes = [("Password updated" in r.text, "Current password is incorrect" in r.text) for r in (first, second)]
        assert sorted(outcomes) == [(False, True), (True, False)]
        winner, loser = ("newpass-one1", "newpass-two2") if outcomes[0][0] else ("newpass-two2", "newpass-one1")
        stored = app.state.settings.auth.password_hash.get_secret_value()
        assert auth_mod.verify_password(winner, stored)
        assert not auth_mod.verify_password(loser, stored)

    async def test_compat_concurrent_reset_confirms_only_one_applies(self, tmp_path):
        config_path = tmp_path / "triggarr.toml"
        _init_toml(config_path)
        app = _make_reset_app(auth_config=_configured_reset_auth(), config_path=config_path)
        token = "concurrent-token-93"
        app.state.reset_token = (token, time.monotonic() + 900)
        passwords = ("resetpass-one1", "resetpass-two2")
        async with _client(app) as client:
            responses = await asyncio.gather(
                *[
                    client.post(
                        "/reset/confirm", data={"token": token, "new_password": pw, "confirm_password": pw}
                    )
                    for pw in passwords
                ]
            )
        assert sorted(r.status_code for r in responses) == [303, 429]
        winner, loser = (
            (passwords[0], passwords[1]) if responses[0].status_code == 303 else (passwords[1], passwords[0])
        )
        stored = app.state.settings.auth.password_hash.get_secret_value()
        assert auth_mod.verify_password(winner, stored)
        assert not auth_mod.verify_password(loser, stored)
        with open(config_path, "rb") as handle:
            assert tomllib.load(handle)["auth"]["password_hash"] == stored

    def test_compat_password_work_stays_inside_search_lock(self):
        source = (Path(__file__).resolve().parent.parent / "triggarr" / "web" / "routes.py").read_text()
        tree = ast.parse(source)
        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        names = {"verify_password", "verify_password_async", "hash_password", "hash_password_async"}

        def password_calls(func_name: str) -> list[ast.Call]:
            func = next(
                n
                for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef) and n.name == func_name
            )
            return [
                n
                for n in ast.walk(func)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in names
            ]

        def inside_search_lock(node: ast.AST) -> bool:
            current = parents.get(node)
            while current is not None:
                if isinstance(current, ast.AsyncWith) and any(
                    ast.unparse(item.context_expr) == "request.app.state.search_lock" for item in current.items
                ):
                    return True
                current = parents.get(current)
            return False

        change = password_calls("change_password")
        confirm = password_calls("reset_confirm_post")
        assert len(change) == 2
        assert len(confirm) == 1
        for call in change + confirm:
            assert inside_search_lock(call)


async def test_disconnect_watch_aclose_propagates_outer_cancellation():
    """A cancel aimed at the handler while aclose() waits must not be swallowed."""
    receiving = asyncio.Event()
    let_watch_end = asyncio.Event()

    async def slow_to_cancel_receive():
        receiving.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await let_watch_end.wait()  # keep the watch alive so aclose() is still awaiting it
            raise
        return {"type": "http.request"}

    watch = ClientDisconnectWatch(slow_to_cancel_receive)
    await asyncio.wait_for(receiving.wait(), timeout=5)
    closer = asyncio.create_task(watch.aclose())
    for _ in range(5):
        await asyncio.sleep(0)
    assert not closer.done()
    closer.cancel()
    let_watch_end.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(closer, timeout=5)
    assert closer.cancelled()
    await asyncio.wait({watch._task}, timeout=5)
    assert watch._task.done()
