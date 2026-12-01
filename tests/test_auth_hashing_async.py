"""Tests for off-the-event-loop password hashing.

Sections:
1. Async wrapper unit tests: results match the sync functions, and at most two
   hash operations run at once (this file's first section).
2. Reservation limiter tests (added with the sign-in limiter work).
3. Request-path tests (added with the handler changes).

Tests read new names as ``auth_mod.<name>`` inside the test body so that a
missing name fails only that test.
"""

from __future__ import annotations

import asyncio
import gc
import threading
from collections.abc import Callable

import pytest
from loguru import logger

import triggarr.auth as auth_mod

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
