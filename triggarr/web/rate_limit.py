"""In-memory attempt limiter keyed by client address.

State lives in process memory and is safe only under the single-worker asyncio
event loop. Every method is synchronous by design: no ``await`` may ever be
added between the allowance check and the reservation in ``reserve``, because
that single uninterrupted step is what stops simultaneous attempts from all
taking the last unit of allowance.

The login form and Basic auth each use their own ``AttemptLimiter`` instance so
the two counters never mix (RLIM-02). ``WarningThrottle`` keeps lockout and
boundary warnings from filling the log.
"""

from __future__ import annotations

import time
from collections import deque
from typing import NamedTuple


class AttemptReservation(NamedTuple):
    """One unit of allowance taken by an in-flight attempt."""

    ip: str
    timestamp: float


class AttemptLimiter:
    """Sliding-window attempt counter with reserve-before-check semantics.

    When the table of tracked addresses is full, expired attempts are pruned from
    every record and records left empty are dropped first; otherwise the record
    with the fewest live attempts goes (ties: the oldest live attempt), so an
    address that used up its allowance is the
    last to be dropped. A table in which every address is equally exhausted
    still drops one; that residual is owner-accepted and documented (OD-5).
    """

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
            # A client that used up its allowance must not get it back because other addresses
            # filled the table (R4c): prune expired attempts from every record and drop records left
            # empty, then the record with the fewest live attempts (ties: the oldest live attempt).
            if len(self.failures) >= self.max_tracked_ips:
                window = self.window_seconds
                for key, entries in list(self.failures.items()):
                    live = [t for t in entries if now - t < window]
                    if live:
                        self.failures[key] = live
                    else:
                        del self.failures[key]
                if len(self.failures) >= self.max_tracked_ips:
                    victim = min(self.failures, key=lambda k: (len(self.failures[k]), self.failures[k][0]))
                    del self.failures[victim]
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


class WarningThrottle:
    """Allow a warning at most once per key per interval, and a bounded number per interval overall.

    Synchronous and bounded: it never tracks more than ``max_keys`` keys, so neither one
    address nor many invented addresses can fill the log.
    """

    def __init__(
        self,
        *,
        interval_seconds: float = 300.0,
        max_keys: int = 1024,
        max_per_interval: int = 20,
    ) -> None:
        self.interval_seconds = interval_seconds
        self.max_keys = max_keys
        self.max_per_interval = max_per_interval
        self._last: dict[str, float] = {}
        self._times: deque[float] = deque()

    def should_log(self, key: str) -> bool:
        """True when a warning for ``key`` may be written now; records that decision."""
        now = time.monotonic()
        while self._times and now - self._times[0] >= self.interval_seconds:
            self._times.popleft()
        last = self._last.get(key)
        if last is not None and now - last < self.interval_seconds:
            return False
        if len(self._times) >= self.max_per_interval:
            return False
        if key not in self._last and len(self._last) >= self.max_keys:
            for stale in [k for k, t in self._last.items() if now - t >= self.interval_seconds]:
                del self._last[stale]
            if len(self._last) >= self.max_keys:
                del self._last[min(self._last, key=self._last.__getitem__)]
        self._last[key] = now
        self._times.append(now)
        return True

    def reset(self) -> None:
        """Clear all state. Used by test fixtures."""
        self._last.clear()
        self._times.clear()


basic_auth_limiter = AttemptLimiter(max_attempts=10, window_seconds=300, max_tracked_ips=10_000)
basic_lockout_warnings = WarningThrottle()
cross_site_warnings = WarningThrottle()
untrusted_proxy_warnings = WarningThrottle()
credentials_changed_warnings = WarningThrottle()


def reset_boundary_state() -> None:
    """Reset the Basic limiter and the warning throttles. Used by test fixtures."""
    basic_auth_limiter.reset()
    basic_lockout_warnings.reset()
    cross_site_warnings.reset()
    untrusted_proxy_warnings.reset()
    credentials_changed_warnings.reset()
