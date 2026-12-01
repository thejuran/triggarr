"""Authentication helpers: password hashing, cookie signing, and token generation."""

from __future__ import annotations

import asyncio
import os
import secrets
import weakref
from collections.abc import Callable
from typing import Any

import bcrypt
from anyio import CapacityLimiter, to_thread
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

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


_hash_limiters: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, CapacityLimiter] = weakref.WeakKeyDictionary()


def _get_hash_limiter() -> CapacityLimiter:
    """Return the slot limiter for the running event loop, creating it on first use.

    Returns:
        The loop's limiter, sized by ``_hash_concurrency()``.
    """
    loop = asyncio.get_running_loop()
    limiter = _hash_limiters.get(loop)
    if limiter is None:
        limiter = CapacityLimiter(_hash_concurrency())
        _hash_limiters[loop] = limiter
    return limiter


def _reset_hash_limiters() -> None:
    """Forget all per-loop limiters. Test helper for tests that patch ``os.cpu_count``."""
    _hash_limiters.clear()


async def _run_bounded(fn: Callable[..., Any], *args: Any) -> Any:
    """Run ``fn(*args)`` in a worker thread while holding one hash slot.

    Args:
        fn: Blocking function to run.
        *args: Positional arguments for ``fn``.

    Returns:
        Whatever ``fn`` returns.
    """
    return await to_thread.run_sync(fn, *args, limiter=_get_hash_limiter())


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


async def verify_password_async(plaintext: str, hashed: str) -> bool:
    """Verify a password against a bcrypt hash off the event loop.

    Args:
        plaintext: The password to verify.
        hashed: The stored bcrypt hash.

    Returns:
        True if the password matches, False for mismatches or invalid inputs.
    """
    return await _run_bounded(verify_password, plaintext, hashed)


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
