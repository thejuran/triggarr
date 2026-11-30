"""Unit tests for the honest-outcome grading model (triggarr.search.outcome)."""

from __future__ import annotations

import json

import pytest

from triggarr.search.outcome import (
    GRADE_FAILED,
    GRADE_LABELS,
    GRADE_NOTHING_NEEDED,
    GRADE_PARTIAL,
    GRADE_SUCCESS,
    CounterAction,
    CycleTally,
    active_queues,
    as_count,
    cycle_alert_verdict,
    cycle_view,
    grade_cycle,
)

# --- grade_cycle: spec §3.1 grade table ---


def test_grade_cycle_success() -> None:
    """All active queues evaluated, >=1 accepted, nothing failed -> Success."""
    assert (
        grade_cycle(
            accepted=3,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=3,
        )
        == GRADE_SUCCESS
    )


def test_grade_cycle_partial_with_failures() -> None:
    """>=1 accepted but also >=1 failed -> Partial."""
    assert (
        grade_cycle(
            accepted=3,
            failed=1,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=4,
        )
        == GRADE_PARTIAL
    )


def test_grade_cycle_partial_unevaluated_active_queue() -> None:
    """>=1 accepted but an active queue was unevaluated -> Partial."""
    assert (
        grade_cycle(
            accepted=2,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=1,
            fetch_failed=False,
            eligible_active=2,
        )
        == GRADE_PARTIAL
    )


def test_grade_cycle_partial_malformed_skipped() -> None:
    """>=1 accepted but malformed records were skipped -> Partial."""
    assert (
        grade_cycle(
            accepted=2,
            failed=0,
            unconfirmed=0,
            malformed_skipped=1,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=2,
        )
        == GRADE_PARTIAL
    )


def test_grade_cycle_failed_all_failed() -> None:
    """0 accepted, >=1 failed -> Failed."""
    assert (
        grade_cycle(
            accepted=0,
            failed=2,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=2,
        )
        == GRADE_FAILED
    )


def test_grade_cycle_failed_blocked_active_queue_and_empty_other() -> None:
    """A blocked active queue plus an empty other queue grades Failed, never Nothing needed."""
    assert (
        grade_cycle(
            accepted=0,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=1,
            fetch_failed=False,
            eligible_active=0,
        )
        == GRADE_FAILED
    )


def test_grade_cycle_failed_malformed_skipped_with_nothing_accepted() -> None:
    """0 accepted, 0 failed, but malformed records skipped -> Failed (incomplete evaluation)."""
    assert (
        grade_cycle(
            accepted=0,
            failed=0,
            unconfirmed=0,
            malformed_skipped=1,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=0,
        )
        == GRADE_FAILED
    )


def test_grade_cycle_failed_fetch_failure() -> None:
    """A whole-cycle fetch failure grades Failed."""
    assert (
        grade_cycle(
            accepted=0,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=True,
            eligible_active=0,
        )
        == GRADE_FAILED
    )


def test_grade_cycle_nothing_needed() -> None:
    """Clean cycle with no eligible work anywhere -> Nothing needed searching."""
    assert (
        grade_cycle(
            accepted=0,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=0,
        )
        == GRADE_NOTHING_NEEDED
    )


def test_grade_cycle_failed_eligible_work_never_dispatched() -> None:
    """Amended R-01: eligible work existed but nothing was dispatched -> Failed, never Nothing needed."""
    assert (
        grade_cycle(
            accepted=0,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=4,
        )
        == GRADE_FAILED
    )


def test_grade_cycle_success_when_other_queue_starved_by_hard_max() -> None:
    """R-01 (original): a queue starved to zero by hard_max_per_cycle, next to an accepted queue, is still Success."""
    assert (
        grade_cycle(
            accepted=1,
            failed=0,
            unconfirmed=0,
            malformed_skipped=0,
            unevaluated_active=0,
            fetch_failed=False,
            eligible_active=60,
        )
        == GRADE_SUCCESS
    )


# --- active_queues ---


def test_active_queues_missing_only() -> None:
    assert active_queues(5, 0) == ["missing"]


def test_active_queues_none_active() -> None:
    assert active_queues(0, 0) == []


def test_active_queues_both_active() -> None:
    assert active_queues(2, 3) == ["missing", "cutoff"]


# --- CycleTally ---


def test_cycle_tally_record_failed_groups_and_sorts_reasons() -> None:
    tally = CycleTally()
    tally.record_failed("HTTP 500")
    tally.record_failed("HTTP 500")
    tally.record_failed("request timeout")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["failure_reasons"] == [
        {"reason": "HTTP 500", "count": 2},
        {"reason": "request timeout", "count": 1},
    ]


def test_cycle_tally_mark_unevaluated_drops_inactive_queue() -> None:
    tally = CycleTally()
    tally.mark_unevaluated("cutoff", "tag 'x' not found")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["unevaluated"] == []
    assert record["grade"] == GRADE_NOTHING_NEEDED


def test_cycle_tally_mark_unevaluated_invalid_queue_raises() -> None:
    tally = CycleTally()
    try:
        tally.mark_unevaluated("bogus", "r")
    except ValueError:
        return
    raise AssertionError("expected ValueError for an invalid queue name")


def test_cycle_tally_record_malformed_per_queue() -> None:
    tally = CycleTally()
    tally.record_malformed("missing")
    record = tally.to_record(active_queues=["missing", "cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert record["malformed_by_queue"] == {"missing": 1}
    assert record["malformed_skipped"] == 1

    tally = CycleTally()
    tally.record_malformed("missing", 2)
    tally.record_malformed("cutoff", 3)
    record = tally.to_record(active_queues=["missing", "cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert record["malformed_by_queue"] == {"missing": 2, "cutoff": 3}
    assert record["malformed_skipped"] == 5


def test_cycle_tally_record_malformed_zero_count_omitted_from_keys() -> None:
    """Queues with a zero malformed count never appear as keys in malformed_by_queue."""
    tally = CycleTally()
    tally.record_malformed("missing", 0)
    tally.record_malformed("cutoff", 1)
    record = tally.to_record(active_queues=["missing", "cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert record["malformed_by_queue"] == {"cutoff": 1}


def test_cycle_tally_record_malformed_rejects_unknown_queue() -> None:
    tally = CycleTally()
    try:
        tally.record_malformed("upgrade")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for an invalid queue name")

    try:
        tally.record_malformed("")
    except ValueError:
        return
    raise AssertionError("expected ValueError for an empty queue name")


def test_cycle_tally_malformed_inactive_queue_ignored() -> None:
    """Malformed counts recorded against an inactive queue never reach the record or the grade."""
    tally = CycleTally()
    tally.record_malformed("cutoff", 2)
    tally.record_accepted()
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["malformed_by_queue"] == {}
    assert record["malformed_skipped"] == 0
    assert record["grade"] == GRADE_SUCCESS


def test_cycle_tally_malformed_grades_partial_and_failed() -> None:
    """D-04/D-09: malformed records degrade the grade but never count as failed commands."""
    tally = CycleTally()
    tally.record_accepted()
    tally.record_malformed("missing")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["grade"] == GRADE_PARTIAL
    assert record["failed"] == 0

    tally = CycleTally()
    tally.record_malformed("missing")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["grade"] == GRADE_FAILED
    assert record["failed"] == 0


def test_cycle_tally_record_eligible_restricted_to_active_queues() -> None:
    tally = CycleTally()
    tally.record_eligible("missing", 3)
    tally.record_eligible("cutoff", 0)
    full_record = tally.to_record(active_queues=["missing", "cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert full_record["grade"] == GRADE_FAILED
    assert full_record["eligible"] == {"missing": 3, "cutoff": 0}

    partial_record = tally.to_record(active_queues=["cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert partial_record["eligible"] == {"cutoff": 0}
    assert partial_record["grade"] == GRADE_NOTHING_NEEDED


def test_cycle_tally_record_eligible_excluded_when_unevaluated() -> None:
    """A queue that is both eligible-recorded and marked unevaluated: unevaluated wins."""
    tally = CycleTally()
    tally.record_eligible("missing", 5)
    tally.mark_unevaluated("missing", "tag not found")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["eligible"] == {}


def test_cycle_tally_record_eligible_invalid_queue_raises() -> None:
    tally = CycleTally()
    try:
        tally.record_eligible("bogus", 1)
    except ValueError:
        return
    raise AssertionError("expected ValueError for an invalid queue name")


def test_cycle_tally_record_persistence_failure_never_changes_grade() -> None:
    tally = CycleTally()
    tally.record_accepted()
    tally.record_accepted()
    tally.record_accepted()
    tally.record_persistence_failure()
    tally.record_persistence_failure()
    tally.record_persistence_failure()
    record = tally.to_record(active_queues=[], finished_at="2026-10-08T12:00:00Z")
    assert record["persistence_failed"] == 3
    assert record["grade"] == GRADE_SUCCESS


def test_cycle_tally_record_fetch_failure_grades_failed() -> None:
    tally = CycleTally()
    tally.record_fetch_failure("HTTP 503")
    record = tally.to_record(active_queues=["missing", "cutoff"], finished_at="2026-10-08T12:00:00Z")
    assert record["grade"] == GRADE_FAILED
    assert record["fetch_error"] == "HTTP 503"
    assert record["accepted"] == 0
    assert record["failed"] == 0


def test_cycle_tally_to_record_exact_keys_and_json_serializable() -> None:
    tally = CycleTally()
    tally.record_accepted()
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert set(record.keys()) == {
        "grade",
        "accepted",
        "failed",
        "malformed_skipped",
        "malformed_by_queue",
        "persistence_failed",
        "failure_reasons",
        "unevaluated",
        "eligible",
        "fetch_error",
        "finished_at",
        "unconfirmed",
        "unconfirmed_reasons",
        "unconfirmed_http_5xx",
        "unevaluated_confirmed",
    }
    assert record["unconfirmed"] == 0
    assert record["unconfirmed_reasons"] == []
    json.dumps(record)  # must not raise


# --- unconfirmed bucket (D-00b) ---

_CLEAN = {"malformed_skipped": 0, "unevaluated_active": 0, "fetch_failed": False}


def test_grade_cycle_all_unconfirmed_is_partial() -> None:
    assert grade_cycle(accepted=0, failed=0, unconfirmed=3, eligible_active=5, **_CLEAN) == GRADE_PARTIAL


def test_grade_cycle_unconfirmed_with_failed_and_zero_accepted_is_partial() -> None:
    assert grade_cycle(accepted=0, failed=2, unconfirmed=1, eligible_active=5, **_CLEAN) == GRADE_PARTIAL


def test_grade_cycle_accepted_with_unconfirmed_is_partial() -> None:
    assert grade_cycle(accepted=3, failed=0, unconfirmed=2, eligible_active=5, **_CLEAN) == GRADE_PARTIAL


def test_grade_cycle_unconfirmed_with_fetch_failed_is_partial() -> None:
    result = grade_cycle(
        accepted=0,
        failed=0,
        unconfirmed=1,
        malformed_skipped=0,
        unevaluated_active=0,
        fetch_failed=True,
        eligible_active=0,
    )
    assert result == GRADE_PARTIAL


@pytest.mark.parametrize("accepted", [0, 1])
@pytest.mark.parametrize("failed", [0, 2])
@pytest.mark.parametrize("fetch_failed", [False, True])
@pytest.mark.parametrize("unevaluated_active", [0, 1])
@pytest.mark.parametrize("malformed_skipped", [0, 1])
@pytest.mark.parametrize("eligible_active", [0, 5])
def test_grade_cycle_unconfirmed_never_failed_matrix(
    accepted: int,
    failed: int,
    fetch_failed: bool,
    unevaluated_active: int,
    malformed_skipped: int,
    eligible_active: int,
) -> None:
    result = grade_cycle(
        accepted=accepted,
        failed=failed,
        unconfirmed=1,
        malformed_skipped=malformed_skipped,
        unevaluated_active=unevaluated_active,
        fetch_failed=fetch_failed,
        eligible_active=eligible_active,
    )
    assert result not in (GRADE_FAILED, GRADE_NOTHING_NEEDED, GRADE_SUCCESS)


def test_cycle_tally_record_unconfirmed_counts_and_groups() -> None:
    tally = CycleTally()
    tally.record_unconfirmed("request timeout")
    tally.record_unconfirmed("request timeout")
    tally.record_unconfirmed("HTTP 502")
    assert tally.unconfirmed == 3
    assert tally.accepted == 0
    assert tally.failed == 0
    assert tally.failure_reasons == {}
    assert tally.unconfirmed_reasons == {"request timeout": 2, "HTTP 502": 1}


def test_cycle_tally_to_record_all_unconfirmed_grades_partial() -> None:
    tally = CycleTally()
    tally.record_eligible("missing", 5)
    tally.record_unconfirmed("HTTP 502")
    tally.record_unconfirmed("request timeout")
    tally.record_unconfirmed("request timeout")
    record = tally.to_record(active_queues=["missing"], finished_at="2026-10-08T12:00:00Z")
    assert record["grade"] == GRADE_PARTIAL
    assert record["unconfirmed"] == 3
    assert record["unconfirmed_reasons"] == [
        {"reason": "request timeout", "count": 2},
        {"reason": "HTTP 502", "count": 1},
    ]
    assert record["accepted"] == 0
    assert record["failed"] == 0


def test_cycle_tally_to_record_unconfirmed_not_filtered_by_active_queues() -> None:
    tally = CycleTally()
    tally.record_unconfirmed("request timeout")
    record = tally.to_record(active_queues=[], finished_at="2026-10-08T12:00:00Z")
    assert record["unconfirmed"] == 1


def test_grade_labels_contains_nothing_needed_searching() -> None:
    assert GRADE_LABELS[GRADE_NOTHING_NEEDED] == "Nothing needed searching"


# --- cycle_view: display composer (D-09/D-10/D-12) ---


def test_cycle_view_none_record_is_none() -> None:
    assert cycle_view(None, "Radarr") is None


def test_cycle_view_garbage_string_record_is_none() -> None:
    assert cycle_view("garbage", "Radarr") is None


def test_cycle_view_invalid_grade_is_none() -> None:
    assert cycle_view({"grade": "weird"}, "Radarr") is None


def test_cycle_view_partial_http_status_reason() -> None:
    record = {
        "grade": "partial",
        "accepted": 4,
        "failed": 1,
        "failure_reasons": [{"reason": "HTTP 500", "count": 3}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"] == [{"text": "Command rejected by Radarr (HTTP 500)", "count": 3, "kind": "failure"}]
    assert view["grade_label"] == "Partial"
    assert view["has_detail"] is True
    assert view["reason_count"] == 1


def test_cycle_view_non_http_reason_wording() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 1,
        "failure_reasons": [{"reason": "request timeout", "count": 1}],
    }
    view = cycle_view(record, "Sonarr")
    assert view is not None
    assert view["reasons"][0]["text"] == "Search command to Sonarr failed (request timeout)"


def test_cycle_view_unevaluated_missing_queue_row() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "unevaluated": [{"queue": "missing", "reason": "tag 'x' not found"}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"][0]["text"] == "Missing queue not evaluated: tag 'x' not found"


def test_cycle_view_unevaluated_cutoff_queue_row() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "unevaluated": [{"queue": "cutoff", "reason": "tag 'x' not found"}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"][0]["text"] == "Cutoff unmet queue not evaluated: tag 'x' not found"


def test_cycle_view_malformed_skipped_plural() -> None:
    record = {"grade": "partial", "accepted": 1, "failed": 0, "malformed_skipped": 2}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {"text": "2 malformed records skipped", "count": 1, "kind": "malformed", "skip_count": 2} in view["reasons"]


def test_cycle_view_malformed_skipped_singular() -> None:
    record = {"grade": "partial", "accepted": 1, "failed": 0, "malformed_skipped": 1}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {"text": "1 malformed record skipped", "count": 1, "kind": "malformed", "skip_count": 1} in view["reasons"]


def test_cycle_view_malformed_by_queue_missing_singular() -> None:
    """D-07: a per-queue malformed row replaces the generic row when malformed_by_queue is present."""
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "malformed_skipped": 1,
        "malformed_by_queue": {"missing": 1},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {
        "text": "1 missing-queue record skipped — malformed data",
        "count": 1,
        "kind": "malformed",
        "skip_count": 1,
    } in view["reasons"]
    assert not any(r["text"] == "1 malformed record skipped" for r in view["reasons"])


def test_cycle_view_malformed_by_queue_cutoff_plural() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "malformed_skipped": 2,
        "malformed_by_queue": {"cutoff": 2},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {
        "text": "2 upgrade-queue records skipped — malformed data",
        "count": 1,
        "kind": "malformed",
        "skip_count": 2,
    } in view["reasons"]
    assert not any(r["text"] == "2 malformed records skipped" for r in view["reasons"])


def test_cycle_view_malformed_by_queue_both_queues_ordered() -> None:
    """Both queues get a row, ordered missing-then-upgrade (QUEUES order), regardless of dict order."""
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "malformed_skipped": 3,
        "malformed_by_queue": {"cutoff": 2, "missing": 1},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    malformed_rows = [r for r in view["reasons"] if "malformed data" in r["text"]]
    assert malformed_rows == [
        {"text": "1 missing-queue record skipped — malformed data", "count": 1, "kind": "malformed", "skip_count": 1},
        {"text": "2 upgrade-queue records skipped — malformed data", "count": 1, "kind": "malformed", "skip_count": 2},
    ]


def test_cycle_view_malformed_by_queue_tampered_falls_back() -> None:
    """A tampered malformed_by_queue never crashes and falls back to the legacy generic row."""
    tampered_values = [
        ["missing"],
        "missing",
        {"bogus": 3},
        {"missing": -1},
        {"missing": "x"},
        {"missing": True},
    ]
    for raw in tampered_values:
        record = {
            "grade": "partial",
            "accepted": 1,
            "failed": 0,
            "malformed_skipped": 1,
            "malformed_by_queue": raw,
        }
        view = cycle_view(record, "Radarr")
        assert view is not None, f"crashed on tampered malformed_by_queue={raw!r}"
        assert {
            "text": "1 malformed record skipped",
            "count": 1,
            "kind": "malformed",
            "skip_count": 1,
        } in view["reasons"], f"expected legacy fallback row for tampered malformed_by_queue={raw!r}"
        assert not any("malformed data" in r["text"] for r in view["reasons"])


def test_cycle_view_malformed_by_queue_tampered_no_row_when_skipped_zero() -> None:
    """A tampered malformed_by_queue with malformed_skipped == 0 renders no malformed row at all."""
    record = {"grade": "success", "accepted": 1, "failed": 0, "malformed_skipped": 0, "malformed_by_queue": "garbage"}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert not any("malformed" in r["text"] for r in view["reasons"])


def test_cycle_view_malformed_by_queue_failed_count_unchanged() -> None:
    """D-09: the view's failed count is unaffected by per-queue malformed rows."""
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "malformed_skipped": 1,
        "malformed_by_queue": {"missing": 1},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["failed"] == 0


def test_cycle_view_fetch_error_row() -> None:
    record = {"grade": "failed", "accepted": 0, "failed": 0, "fetch_error": "HTTP 503"}
    view = cycle_view(record, "Lidarr")
    assert view is not None
    assert view["fetch_failed"] is True
    assert {"text": "Couldn't reach Lidarr (HTTP 503)", "count": 1, "kind": "fetch_failed"} in view["reasons"]


def test_cycle_view_success_has_detail_false() -> None:
    record = {"grade": "success", "accepted": 3, "failed": 0}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["has_detail"] is False


def test_cycle_view_nothing_needed_has_detail_false() -> None:
    record = {"grade": "nothing_needed", "accepted": 0, "failed": 0}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["has_detail"] is False


def test_cycle_view_failed_with_reasons_has_detail_true() -> None:
    record = {
        "grade": "failed",
        "accepted": 0,
        "failed": 2,
        "failure_reasons": [{"reason": "HTTP 500", "count": 2}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["has_detail"] is True


def test_cycle_view_non_int_counts_normalize_to_zero() -> None:
    record = {"grade": "success", "accepted": "x", "failed": None}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["accepted"] == 0
    assert view["failed"] == 0


def test_cycle_view_reason_text_truncated_to_120_chars() -> None:
    long_reason = "x" * 200
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 1,
        "failure_reasons": [{"reason": long_reason, "count": 1}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert len(view["reasons"][0]["text"]) == 120


def test_cycle_view_persistence_failed_passthrough() -> None:
    record = {"grade": "success", "accepted": 2, "failed": 0, "persistence_failed": 2}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["persistence_failed"] == 2


def test_cycle_view_persistence_failed_missing_key_defaults_zero() -> None:
    record = {"grade": "success", "accepted": 2, "failed": 0}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["persistence_failed"] == 0


def test_cycle_view_eligible_backstop_row_plural() -> None:
    record = {
        "grade": "failed",
        "accepted": 0,
        "failed": 0,
        "eligible": {"missing": 3, "cutoff": 0},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {
        "text": "3 eligible items not searched this cycle",
        "count": 1,
        "kind": "eligible_not_searched",
    } in view["reasons"]
    assert view["has_detail"] is True


def test_cycle_view_eligible_backstop_row_singular() -> None:
    record = {
        "grade": "failed",
        "accepted": 0,
        "failed": 0,
        "eligible": {"missing": 1},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert {
        "text": "1 eligible item not searched this cycle",
        "count": 1,
        "kind": "eligible_not_searched",
    } in view["reasons"]


def test_cycle_view_eligible_backstop_never_on_nothing_needed() -> None:
    record = {
        "grade": "nothing_needed",
        "accepted": 0,
        "failed": 0,
        "eligible": {"missing": 0, "cutoff": 0},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"] == []


def test_cycle_view_eligible_non_dict_treated_as_empty() -> None:
    record = {"grade": "failed", "accepted": 0, "failed": 0, "eligible": "not-a-dict"}
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"] == []


def test_cycle_view_unhashable_unevaluated_queue_is_skipped() -> None:
    """A tampered unevaluated entry whose queue is a list/dict never crashes the card."""
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 0,
        "unevaluated": [
            {"queue": ["cutoff"], "reason": "x"},
            {"queue": {"q": "missing"}, "reason": "y"},
            {"queue": "cutoff", "reason": "malformed data (TypeError)"},
        ],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["reasons"] == [
        {"text": "Cutoff unmet queue not evaluated: malformed data (TypeError)", "count": 1, "kind": "unevaluated"}
    ]


_ALLOWED_REASON_KINDS = {"fetch_failed", "failure", "unevaluated", "malformed", "eligible_not_searched"}


def test_cycle_view_every_reason_has_kind() -> None:
    """Phase 86 D-03: every reason dict carries a structured 'kind' from a fixed allowed
    set, set at its construction site -- never derived from display text. This exercises
    all six append sites: fetch-error, failure-reason, unevaluated-queue, per-queue
    malformed, legacy aggregate malformed (separate call, mutually exclusive with
    per-queue malformed) and the eligible-not-searched backstop (separate call, since it
    only fires when nothing else -- fetch/unevaluated/malformed -- is present)."""
    record_most_kinds = {
        "grade": "partial",
        "accepted": 1,
        "failed": 1,
        "fetch_error": "HTTP 503",
        "failure_reasons": [{"reason": "HTTP 500", "count": 1}],
        "unevaluated": [{"queue": "missing", "reason": "tag 'x' not found"}],
        "malformed_skipped": 3,
        "malformed_by_queue": {"missing": 1, "cutoff": 2},
    }
    view_most = cycle_view(record_most_kinds, "Radarr")
    assert view_most is not None
    assert len(view_most["reasons"]) >= 4
    kinds_seen = {r["kind"] for r in view_most["reasons"]}
    assert kinds_seen <= _ALLOWED_REASON_KINDS
    assert kinds_seen == {"fetch_failed", "failure", "unevaluated", "malformed"}
    for r in view_most["reasons"]:
        if r["kind"] == "malformed":
            assert isinstance(r["skip_count"], int)

    record_legacy_malformed = {"grade": "partial", "accepted": 1, "failed": 0, "malformed_skipped": 1}
    view_legacy = cycle_view(record_legacy_malformed, "Radarr")
    assert view_legacy is not None
    assert view_legacy["reasons"][0]["kind"] == "malformed"
    assert view_legacy["reasons"][0]["skip_count"] == 1

    record_eligible = {"grade": "failed", "accepted": 0, "failed": 0, "eligible": {"missing": 2}}
    view_eligible = cycle_view(record_eligible, "Radarr")
    assert view_eligible is not None
    assert {r["kind"] for r in view_eligible["reasons"]} == {"eligible_not_searched"}

    all_kinds_seen = kinds_seen | {"malformed"} | {r["kind"] for r in view_eligible["reasons"]}
    assert all_kinds_seen == _ALLOWED_REASON_KINDS
    for r in view_most["reasons"] + view_legacy["reasons"] + view_eligible["reasons"]:
        assert r["kind"] in _ALLOWED_REASON_KINDS
        if r["kind"] != "malformed":
            assert "skip_count" not in r


# --- cycle_view: unconfirmed (D-09 data half, D-10) ---


def test_cycle_view_unconfirmed_count_and_row() -> None:
    record = {
        "grade": "partial",
        "accepted": 3,
        "failed": 0,
        "unconfirmed": 2,
        "unconfirmed_reasons": [{"reason": "request timeout", "count": 2}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["unconfirmed"] == 2
    assert view["reasons"] == [
        {"text": "Search command to Radarr unconfirmed (request timeout)", "count": 2, "kind": "unconfirmed"}
    ]
    assert view["has_detail"] is True


def test_cycle_view_unconfirmed_http_gateway_reason_wording() -> None:
    record = {
        "grade": "partial",
        "accepted": 0,
        "failed": 0,
        "unconfirmed": 1,
        "unconfirmed_reasons": [{"reason": "HTTP 502", "count": 1}],
    }
    view = cycle_view(record, "Sonarr")
    assert view is not None
    assert view["reasons"][0]["text"] == "Search command to Sonarr unconfirmed (HTTP 502)"


def test_cycle_view_unconfirmed_rows_ordered_after_failures_before_unevaluated() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "failed": 1,
        "unconfirmed": 1,
        "failure_reasons": [{"reason": "HTTP 400", "count": 1}],
        "unconfirmed_reasons": [{"reason": "request timeout", "count": 1}],
        "unevaluated": [{"queue": "missing", "reason": "tag missing"}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert [r["kind"] for r in view["reasons"]] == ["failure", "unconfirmed", "unevaluated"]


def test_cycle_view_legacy_record_without_unconfirmed_keys() -> None:
    record = {
        "grade": "partial",
        "accepted": 4,
        "failed": 1,
        "failure_reasons": [{"reason": "HTTP 500", "count": 3}],
        "finished_at": "2026-10-08T12:00:00Z",
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["unconfirmed"] == 0
    assert all(r["kind"] != "unconfirmed" for r in view["reasons"])
    assert view == {
        "grade": "partial",
        "grade_label": "Partial",
        "accepted": 4,
        "failed": 1,
        "unconfirmed": 0,
        "persistence_failed": 0,
        "malformed_skipped": 0,
        "finished_at": "2026-10-08T12:00:00Z",
        "fetch_failed": False,
        "reasons": [{"text": "Command rejected by Radarr (HTTP 500)", "count": 3, "kind": "failure"}],
        "reason_count": 1,
        "has_detail": True,
    }


@pytest.mark.parametrize("bad", [-1, True, "3", None, [1], 2.5])
def test_cycle_view_tampered_unconfirmed_count(bad: object) -> None:
    view = cycle_view({"grade": "partial", "accepted": 1, "unconfirmed": bad}, "Radarr")
    assert view is not None
    assert view["unconfirmed"] == 0


@pytest.mark.parametrize(
    "bad",
    ["x", {"a": 1}, [1, "x", {"reason": 5, "count": 1}, {"reason": "ok", "count": -4}]],
)
def test_cycle_view_tampered_unconfirmed_reasons(bad: object) -> None:
    view = cycle_view({"grade": "partial", "accepted": 1, "unconfirmed_reasons": bad}, "Radarr")
    assert view is not None
    rows = [r for r in view["reasons"] if r["kind"] == "unconfirmed"]
    if isinstance(bad, list):
        assert rows == [{"text": "Search command to Radarr unconfirmed (ok)", "count": 0, "kind": "unconfirmed"}]
    else:
        assert rows == []


def test_cycle_view_unconfirmed_reason_truncated() -> None:
    record = {
        "grade": "partial",
        "accepted": 1,
        "unconfirmed": 1,
        "unconfirmed_reasons": [{"reason": "x" * 500, "count": 1}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert len(view["reasons"][0]["text"]) <= 120


def test_cycle_view_unconfirmed_only_has_detail_even_if_grade_tampered_to_success() -> None:
    record = {
        "grade": "success",
        "accepted": 1,
        "unconfirmed": 1,
        "unconfirmed_reasons": [{"reason": "request timeout", "count": 1}],
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert view["has_detail"] is True


def test_cycle_view_failed_grade_with_unconfirmed_has_no_eligible_backstop_row() -> None:
    record = {
        "grade": "failed",
        "accepted": 0,
        "failed": 0,
        "unconfirmed": 1,
        "unconfirmed_reasons": [{"reason": "request timeout", "count": 1}],
        "eligible": {"missing": 3},
    }
    view = cycle_view(record, "Radarr")
    assert view is not None
    assert [r["kind"] for r in view["reasons"]] == ["unconfirmed"]


# --- D-18 (revised): which cycles count toward the consecutive-failure alert ---


def _alert_record(**tally_calls) -> dict:
    tally = CycleTally()
    for _ in range(tally_calls.get("accepted", 0)):
        tally.record_accepted()
    for _ in range(tally_calls.get("failed", 0)):
        tally.record_failed("HTTP 400")
    for _ in range(tally_calls.get("timeouts", 0)):
        tally.record_unconfirmed("request timeout")
    for _ in range(tally_calls.get("http_5xx", 0)):
        tally.record_unconfirmed("HTTP 503", http_5xx=True)
    if tally_calls.get("malformed"):
        tally.record_malformed("missing", tally_calls["malformed"])
    if tally_calls.get("unevaluated"):
        tally.mark_unevaluated("missing", "couldn't load tags")
    if tally_calls.get("tag_missing"):
        tally.mark_unevaluated("missing", "tag 'x' not found", confirmed=True)
    if tally_calls.get("malformed_data"):
        tally.mark_unevaluated("missing", "malformed data (TypeError)", confirmed=True)
    return dict(tally.to_record(active_queues=["missing"], finished_at="2026-01-01T00:00:00Z"))


def test_tally_counts_http_5xx_unconfirmed_separately() -> None:
    record = _alert_record(timeouts=2, http_5xx=3)
    assert record["unconfirmed"] == 5
    assert record["unconfirmed_http_5xx"] == 3
    assert {entry["reason"] for entry in record["unconfirmed_reasons"]} == {"request timeout", "HTTP 503"}


def test_tally_http_5xx_defaults_to_zero() -> None:
    assert _alert_record(timeouts=1)["unconfirmed_http_5xx"] == 0
    assert _alert_record(accepted=1)["unconfirmed_http_5xx"] == 0


@pytest.mark.parametrize(
    ("calls", "action"),
    [
        ({"failed": 1, "timeouts": 1}, CounterAction.ADVANCE),  # confirmed failure + unconfirmed
        ({"http_5xx": 2}, CounterAction.ADVANCE),  # all 5xx replies
        ({"timeouts": 3}, CounterAction.UNCHANGED),  # timeouts / dropped connections only
        ({"timeouts": 1, "malformed": 2}, CounterAction.ADVANCE),  # malformed records are a confirmed data failure
        ({"timeouts": 1, "unevaluated": 1}, CounterAction.UNCHANGED),  # couldn't load tags + unconfirmed
        ({"timeouts": 2, "tag_missing": 1}, CounterAction.ADVANCE),  # configured tag not found + timeouts
        ({"timeouts": 2, "malformed_data": 1}, CounterAction.ADVANCE),  # malformed queue data + timeouts
        ({"accepted": 1, "timeouts": 1, "tag_missing": 1}, CounterAction.RESET),  # accepted recovers
        # Cycles without unconfirmed commands keep their pre-Phase-91 behavior: Failed grade advances.
        ({"malformed": 2}, CounterAction.ADVANCE),
        ({"unevaluated": 1}, CounterAction.ADVANCE),
        ({"tag_missing": 1}, CounterAction.ADVANCE),
        ({"malformed_data": 1}, CounterAction.ADVANCE),
        ({"accepted": 1, "failed": 1, "http_5xx": 1}, CounterAction.RESET),  # an accepted command recovers
        ({"accepted": 1}, CounterAction.RESET),
        ({"failed": 2}, CounterAction.ADVANCE),  # plain Failed, unchanged behavior
        ({}, CounterAction.RESET),  # nothing needed searching
    ],
)
def test_cycle_alert_verdict_actions(calls: dict, action: CounterAction) -> None:
    assert cycle_alert_verdict(_alert_record(**calls)).action is action


def test_tally_records_confirmed_unevaluated_count_for_active_queues_only() -> None:
    tally = CycleTally()
    tally.mark_unevaluated("missing", "tag 'x' not found", confirmed=True)
    tally.mark_unevaluated("cutoff", "tag 'y' not found", confirmed=True)
    record = tally.to_record(active_queues=["missing"], finished_at="2026-01-01T00:00:00Z")
    assert record["unevaluated_confirmed"] == 1
    assert record["unevaluated"] == [{"queue": "missing", "reason": "tag 'x' not found"}]


def test_tally_unevaluated_defaults_to_not_a_confirmed_queue_failure() -> None:
    assert _alert_record(unevaluated=1)["unevaluated_confirmed"] == 0
    assert _alert_record(tag_missing=1)["unevaluated_confirmed"] == 1
    assert _alert_record(malformed_data=1)["unevaluated_confirmed"] == 1


def test_cycle_alert_verdict_old_record_without_confirmed_field_leaves_counter_unchanged() -> None:
    record = _alert_record(timeouts=2, tag_missing=1)
    del record["unevaluated_confirmed"]
    verdict = cycle_alert_verdict(record)
    assert verdict.action is CounterAction.UNCHANGED
    assert verdict.unevaluated_confirmed == 0


def test_cycle_alert_verdict_tampered_confirmed_count_reads_as_zero() -> None:
    record = _alert_record(timeouts=2, tag_missing=1)
    record["unevaluated_confirmed"] = -3
    assert cycle_alert_verdict(record).action is CounterAction.UNCHANGED


def test_cycle_alert_verdict_confirmed_count_is_clamped_to_unevaluated_queues() -> None:
    record = _alert_record(timeouts=2, unevaluated=1)
    record["unevaluated_confirmed"] = 99
    verdict = cycle_alert_verdict(record)
    assert verdict.unevaluated_confirmed == 1
    assert verdict.action is CounterAction.ADVANCE


def test_cycle_alert_verdict_failed_grade_with_fetch_error_advances() -> None:
    record = {"grade": GRADE_FAILED, "fetch_error": "ConnectError"}
    verdict = cycle_alert_verdict(record)
    assert verdict.action is CounterAction.ADVANCE
    assert verdict.fetch_failed is True


def test_cycle_alert_verdict_old_record_without_5xx_field_leaves_counter_unchanged() -> None:
    record = _alert_record(timeouts=2)
    del record["unconfirmed_http_5xx"]
    verdict = cycle_alert_verdict(record)
    assert verdict.action is CounterAction.UNCHANGED
    assert verdict.http_5xx == 0


@pytest.mark.parametrize("garbage", [None, "x", [], {}, {"grade": "bogus"}])
def test_cycle_alert_verdict_resets_for_missing_or_tampered_record(garbage: object) -> None:
    assert cycle_alert_verdict(garbage).action is CounterAction.RESET


def test_cycle_alert_verdict_tampered_counts_read_as_zero() -> None:
    record = {"grade": GRADE_PARTIAL, "accepted": 0, "failed": True, "unconfirmed": 2, "unconfirmed_http_5xx": -4}
    assert cycle_alert_verdict(record).action is CounterAction.UNCHANGED


def test_as_count_is_public_and_tamper_safe() -> None:
    assert as_count(3) == 3
    assert as_count(-1) == 0
    assert as_count(True) == 0
    assert as_count("4") == 0
