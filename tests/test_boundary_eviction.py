"""Observations of what the attempt limiter drops when its table is full.

Observations only, recorded for the review of the full-table rule. Whether an attacker
can reach this state in a supported deployment is tested on a real server elsewhere.
"""

from __future__ import annotations

from triggarr.web.rate_limit import AttemptLimiter


def _limiter() -> AttemptLimiter:
    return AttemptLimiter(max_attempts=10, window_seconds=300, max_tracked_ips=3)


def test_full_table_drops_the_address_with_the_oldest_first_entry():
    """Observed: reserving for a fourth address removes the address whose first entry is oldest."""
    limiter = _limiter()
    for ip in ("a", "b", "c"):
        reservation, _ = limiter.reserve(ip)
        assert reservation is not None
    reservation, _ = limiter.reserve("d")
    assert reservation is not None
    assert set(limiter.failures) == {"b", "c", "d"}


def test_used_up_address_gets_a_new_allowance_after_being_dropped():
    """Observed: an address with its allowance used up is dropped by three newer addresses.

    After that, reserve(v) is accepted again: v's earlier attempts are no longer counted,
    so its allowance came back.
    """
    limiter = _limiter()
    for _ in range(10):
        reservation, _ = limiter.reserve("v")
        assert reservation is not None
    refused, retry_after = limiter.reserve("v")
    assert refused is None
    assert retry_after > 0

    for ip in ("x", "y", "z"):
        reservation, _ = limiter.reserve(ip)
        assert reservation is not None
    assert "v" not in limiter.failures

    reservation, retry_after = limiter.reserve("v")
    assert reservation is not None
    assert retry_after == 0
    assert len(limiter.failures["v"]) == 1
