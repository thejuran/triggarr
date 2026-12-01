"""Authentication helpers: password hashing, cookie signing, and token generation."""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
import weakref
from collections import deque
from collections.abc import Callable
from typing import Any, NamedTuple

import bcrypt
from anyio import to_thread
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner
from loguru import logger

COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30 days in seconds
HASH_CONCURRENCY_MAX = 2  # most bcrypt operations allowed to run at once


def hash_password(plaintext: str) -> str:
    """Hash a plaintext password with bcrypt (12 rounds).

    Args:
        plaintext: The password to hash.

    Returns:
        Bcrypt hash string suitable for storage.

    Raises:
        ValueError: If password exceeds 72 bytes (bcrypt limit).
    """
    raw = plaintext.encode()
    if len(raw) > 72:
        msg = "Password must be 72 bytes or fewer"
        raise ValueError(msg)
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode()


def verify_password(plaintext: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash.

    Args:
        plaintext: The password to verify.
        hashed: The stored bcrypt hash.

    Returns:
        True if the password matches the hash, False for mismatches
        or invalid inputs (empty hash, malformed hash, >72-byte password).
    """
    raw = plaintext.encode()
    if len(raw) > 72:
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode())
    except (ValueError, TypeError):
        return False


def _hash_concurrency() -> int:
    """Return how many bcrypt operations may run at once on this host.

    Returns:
        ``HASH_CONCURRENCY_MAX``, or 1 when the host reports a single core or none.
    """
    return max(1, min(HASH_CONCURRENCY_MAX, os.cpu_count() or 1))


class PasswordCheckAborted(Exception):
    """Raised when a password check was not started because the caller asked for it to be abandoned."""


class _HashSlotStatistics(NamedTuple):
    """Snapshot of a ``_HashSlots`` limiter."""

    borrowed_tokens: int
    total_tokens: int
    tasks_waiting: int


class _HashSlots:
    """FIFO slot counter for bcrypt work on one event loop.

    Unlike anyio's ``CapacityLimiter``, a cancellation at any point in
    ``acquire()`` leaves no slot taken: an uncontended acquire has no await at
    all, and a queued waiter that is cancelled either leaves the queue or, if a
    slot had already been handed to it, passes that slot on.
    """

    def __init__(self, total_tokens: int) -> None:
        self.total_tokens = total_tokens
        self.borrowed_tokens = 0
        self._waiters: deque[asyncio.Future[None]] = deque()

    def statistics(self) -> _HashSlotStatistics:
        """Return the current borrowed, total and waiting counts."""
        return _HashSlotStatistics(self.borrowed_tokens, self.total_tokens, len(self._waiters))

    async def acquire(self) -> None:
        """Take one slot, waiting in FIFO order when none is free."""
        if not self._waiters and self.borrowed_tokens < self.total_tokens:
            self.borrowed_tokens += 1
            return
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append(waiter)
        try:
            await waiter
        except BaseException:
            if waiter.done() and not waiter.cancelled():
                self.release()  # a slot was handed over before the cancel landed; pass it on
            else:
                with contextlib.suppress(ValueError):
                    self._waiters.remove(waiter)
            raise

    def release(self) -> None:
        """Give one slot back, handing it straight to the next live waiter.

        Raises:
            RuntimeError: If no slot is currently taken. Without this check an
                extra release would silently raise the cap.
        """
        if self.borrowed_tokens <= 0:
            raise RuntimeError("released a hash slot that was not taken")
        self.borrowed_tokens -= 1
        while self._waiters:
            waiter = self._waiters.popleft()
            if not waiter.done():
                self.borrowed_tokens += 1
                waiter.set_result(None)
                return


_hash_limiters: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _HashSlots] = weakref.WeakKeyDictionary()


def _get_hash_limiter() -> _HashSlots:
    """Return the slot limiter for the running event loop, creating it on first use.

    Returns:
        The loop's limiter, sized by ``_hash_concurrency()``.
    """
    loop = asyncio.get_running_loop()
    limiter = _hash_limiters.get(loop)
    if limiter is None:
        limiter = _HashSlots(_hash_concurrency())
        _hash_limiters[loop] = limiter
    return limiter


def _reset_hash_limiters() -> None:
    """Forget all per-loop limiters. Test helper for tests that patch ``os.cpu_count``."""
    _hash_limiters.clear()


def _report_detached_failure(task: asyncio.Future[Any]) -> None:
    """Log a hashing failure whose request was cancelled before it could receive it.

    Runs on the event loop as a done-callback. Only the exception type name is
    logged: the message or traceback could carry a password or hash.

    Args:
        task: The finished inner task.
    """
    if task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    logger.error("Password hashing worker failed after its request was cancelled: {}", type(exc).__name__)


# The slot is released only by the inner task's done-callback, which runs only
# after the worker thread has returned. Passing ``limiter=`` to ``run_sync`` is
# avoided because it frees the slot as soon as the calling task is cancelled,
# while the thread is still hashing.
async def _run_bounded(fn: Callable[..., Any], *args: Any, abort_if: Callable[[], bool] | None = None) -> Any:
    """Run ``fn(*args)`` in a worker thread while holding one hash slot.

    The slot is taken before the thread starts and given back only when the
    thread has finished, even if the caller is cancelled in between. A worker
    error reaches the caller if it is still waiting; if the caller was cancelled
    the error is logged once by type name only.

    Args:
        fn: Blocking function to run.
        *args: Positional arguments for ``fn``.
        abort_if: Optional synchronous check, called once after a slot is obtained
            and before the worker thread starts. The request keeps its place in the
            queue until then; if the check returns True the slot goes straight to
            the next waiter and ``fn`` is never called.

    Returns:
        Whatever ``fn`` returns.

    Raises:
        PasswordCheckAborted: If ``abort_if`` returned True.
    """
    limiter = _get_hash_limiter()
    await limiter.acquire()
    if abort_if is not None:
        try:
            aborted = abort_if()
        except BaseException:
            limiter.release()
            raise
        if aborted:
            limiter.release()
            raise PasswordCheckAborted
    try:
        inner = asyncio.ensure_future(to_thread.run_sync(fn, *args))
    except BaseException:
        limiter.release()
        raise

    def _release(done: asyncio.Future[Any]) -> None:
        limiter.release()
        if not done.cancelled():
            done.exception()  # mark retrieved so asyncio does not warn

    inner.add_done_callback(_release)
    try:
        return await asyncio.shield(inner)
    except asyncio.CancelledError:
        inner.add_done_callback(_report_detached_failure)
        raise


async def hash_password_async(plaintext: str) -> str:
    """Hash a password with bcrypt off the event loop.

    Args:
        plaintext: The password to hash.

    Returns:
        Bcrypt hash string suitable for storage.

    Raises:
        ValueError: If password exceeds 72 bytes (bcrypt limit).
    """
    return await _run_bounded(hash_password, plaintext)


async def verify_password_async(plaintext: str, hashed: str, *, abort_if: Callable[[], bool] | None = None) -> bool:
    """Verify a password against a bcrypt hash off the event loop.

    Args:
        plaintext: The password to verify.
        hashed: The stored bcrypt hash.
        abort_if: Optional check evaluated once, after a slot is obtained and before
            any hashing starts. The request keeps its place in the queue until then;
            when it returns True the slot goes straight to the next waiter.

    Returns:
        True if the password matches, False for mismatches or invalid inputs.

    Raises:
        PasswordCheckAborted: If ``abort_if`` returned True; no hashing was done.
    """
    return await _run_bounded(verify_password, plaintext, hashed, abort_if=abort_if)


def generate_api_key() -> str:
    """Generate a 32-character hex API key using CSPRNG.

    Returns:
        Cryptographically random 32-character hex string.
    """
    return secrets.token_hex(16)


def generate_session_secret() -> str:
    """Generate a 64-character hex session secret using CSPRNG.

    Returns:
        Cryptographically random 64-character hex string.
    """
    return secrets.token_hex(32)


def generate_reset_token() -> str:
    """Generate a URL-safe reset token using CSPRNG.

    Returns:
        Cryptographically random URL-safe string (32 bytes of entropy, ~43 chars).
    """
    return secrets.token_urlsafe(32)


def sign_session(username: str, secret: str) -> str:
    """Create a signed session cookie value.

    Args:
        username: The authenticated username to embed.
        secret: The session secret from config.

    Returns:
        Signed cookie string safe for HTTP Set-Cookie.
    """
    if not username:
        raise ValueError("username must not be empty")
    if not secret:
        raise ValueError("session_secret must not be empty")
    signer = TimestampSigner(secret)
    return signer.sign(username).decode()


def validate_session(cookie_value: str | None, secret: str) -> str | None:
    """Validate a signed session cookie and extract the username.

    Args:
        cookie_value: The raw cookie value from the request, or None if missing.
        secret: The session secret from config.

    Returns:
        The username if valid and not expired, None otherwise.
    """
    if not secret:
        return None
    if cookie_value is None:
        return None
    signer = TimestampSigner(secret)
    try:
        return signer.unsign(cookie_value, max_age=COOKIE_MAX_AGE).decode()
    except (SignatureExpired, BadSignature):
        return None
