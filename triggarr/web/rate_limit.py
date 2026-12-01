"""In-memory attempt limiter keyed by client address.

State lives in process memory and is safe only under the single-worker asyncio
event loop. Every method is synchronous by design: no ``await`` may ever be
added between the allowance check and the reservation in ``reserve``, because
that single uninterrupted step is what stops simultaneous attempts from all
taking the last unit of allowance.

The login form uses one instance now. Basic auth is not yet limited here; it
gets its own separate instance in Phase 94 (RLIM-02) so the two counters never
mix.
"""

from __future__ import annotations

import time
from typing import NamedTuple


class AttemptReservation(NamedTuple):
    """One unit of allowance taken by an in-flight attempt."""

    ip: str
    timestamp: float


class AttemptLimiter:
    """Sliding-window attempt counter with reserve-before-check semantics."""

    def __init__(
        self,
        *,
        max_attempts: int = 10,
        window_seconds: int = 300,
        max_tracked_ips: int = 10_000,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_tracked_ips = max_tracked_ips
        # Created once and only ever mutated in place, so module-level aliases stay valid.
        self.failures: dict[str, list[float]] = {}

    def _limited_at(self, ip: str, now: float) -> tuple[bool, int]:
        """Prune expired entries for ``ip`` and apply the limit as of ``now``."""
        raw = self.failures.get(ip)
        if raw is None:
            return (False, 0)
        timestamps = [t for t in raw if now - t < self.window_seconds]
        if timestamps:
            self.failures[ip] = timestamps
        else:
            del self.failures[ip]
            return (False, 0)
        if len(timestamps) >= self.max_attempts:
            oldest = min(timestamps)
            retry_after = int(self.window_seconds - (now - oldest)) + 1
            return (True, retry_after)
        return (False, 0)

    def _append(self, ip: str, now: float) -> None:
        if ip not in self.failures:
            # Evict oldest entry if at capacity
            if len(self.failures) >= self.max_tracked_ips:
                oldest_ip = min(
                    self.failures,
                    key=lambda k: self.failures[k][0] if self.failures[k] else float("inf"),
                )
                del self.failures[oldest_ip]
            self.failures[ip] = []
        self.failures[ip].append(now)

    def check(self, ip: str) -> tuple[bool, int]:
        """Check if IP is rate-limited. Prunes expired entries as a side effect.

        Returns (is_limited, retry_after_seconds).
        """
        return self._limited_at(ip, time.monotonic())

    def record_failure(self, ip: str) -> None:
        """Record a failed attempt."""
        self._append(ip, time.monotonic())

    def reserve(self, ip: str) -> tuple[AttemptReservation | None, int]:
        """Take one unit of allowance, or refuse.

        Checks and appends in one synchronous step. A refused attempt adds
        nothing to the window. Returns (reservation, 0) or (None, retry_after).
        """
        now = time.monotonic()
        limited, retry_after = self._limited_at(ip, now)
        if limited:
            return (None, retry_after)
        self._append(ip, now)
        return (AttemptReservation(ip, now), 0)

    def release(self, reservation: AttemptReservation) -> None:
        """Give back the unit held by ``reservation``.

        Call at most once per reservation. Only a successful sign-in releases;
        cancelled, disconnected and failed attempts keep their unit, and the
        caller must not release from an exception or ``finally`` path. Silent
        no-op when the address or the entry is already gone.
        """
        entries = self.failures.get(reservation.ip)
        if entries is None:
            return
        try:
            entries.remove(reservation.timestamp)
        except ValueError:
            return
        if not entries:
            del self.failures[reservation.ip]

    def reset(self) -> None:
        """Clear all state. Used by test fixtures."""
        self.failures.clear()
