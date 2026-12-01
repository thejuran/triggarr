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
import threading
from collections.abc import Callable

import pytest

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
