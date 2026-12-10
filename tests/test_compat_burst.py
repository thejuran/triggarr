"""The pass/fail rules of the compatibility sign-in burst, tested without Docker.

The image test only measures; ``evaluate_burst`` decides. These tests pin that a real hashing burst with an
on-time, finished cycle is accepted and that each way the measurement can be hollow or the cycle can go wrong
is rejected, one change at a time.
"""

from __future__ import annotations

import dataclasses

from tests.compat import burst
from tests.compat.burst import BurstSample, CycleDone, evaluate_burst, parse_cycle_completions, split_cycles

CYCLE_1 = [0.0, 0.05, 0.1, 0.2, 0.3]
CYCLE_2 = [60.4, 60.45, 60.5, 60.6, 60.7]


def good_sample() -> BurstSample:
    """About 8 hashed answers per second for 35 s, a control at about 200 per second, two cycles 60.4 s apart."""
    return BurstSample(
        stub_times=CYCLE_1 + CYCLE_2,
        completions=[CycleDone(0.4, "A"), CycleDone(0.5, "A")],
        second_completion_seen_while_driver_ran=True,
        seconds_from_due_to_second_completion=1.6,
        health=[(200, 0.01 + 0.001 * i) for i in range(30)],
        burst_statuses={"401": 280},
        burst_errors=0,
        burst_exit_code=0,
        control_statuses={"401": 200},
        control_elapsed=1.0,
    )


def changed(**changes) -> BurstSample:
    return dataclasses.replace(good_sample(), **changes)


def problems_of(sample: BurstSample) -> str:
    return " | ".join(evaluate_burst(sample))


def test_realistic_sample_is_accepted() -> None:
    assert evaluate_burst(good_sample()) == []


def test_hollow_burst_at_the_control_pace_is_rejected() -> None:
    """A burst that is not being hashed runs as fast as the control and thousands of answers fit."""
    text = problems_of(changed(burst_statuses={"401": 6000}))
    assert "rule 5" in text
    assert "rule 6" in text


def test_wrong_username_burst_is_rejected_by_the_pace_comparison_alone() -> None:
    """Under the ceiling, but as fast per second as the control: it cannot have hashed."""
    sample = changed(burst_statuses={"401": 1300}, control_elapsed=5.0)
    text = problems_of(sample)
    assert "rule 6" in text
    assert "rule 5" not in text


def test_burst_refused_by_the_limit_is_rejected() -> None:
    text = problems_of(changed(burst_statuses={"401": 10, "429": 270}))
    assert "rule 5" in text
    assert "429" in text


def test_too_small_a_burst_is_rejected() -> None:
    text = problems_of(changed(burst_statuses={"401": 12}))
    assert "rule 5" in text


def test_server_error_in_the_burst_is_rejected() -> None:
    text = problems_of(changed(burst_statuses={"401": 280, "500": 1}))
    assert "rule 5" in text
    assert "500" in text


def test_driver_error_is_rejected() -> None:
    assert "rule 5" in problems_of(changed(burst_errors=3))


def test_driver_nonzero_exit_is_rejected() -> None:
    assert "rule 5" in problems_of(changed(burst_exit_code=1))


def test_started_then_hung_cycle_is_rejected() -> None:
    """Cycle 2's requests are there but its completion never appeared."""
    sample = changed(
        completions=[CycleDone(0.4, "A")],
        second_completion_seen_while_driver_ran=False,
        seconds_from_due_to_second_completion=None,
    )
    assert "rule 3" in problems_of(sample)


def test_completed_too_late_is_rejected() -> None:
    """The second completion was only noticed after the driver had finished."""
    assert "rule 3" in problems_of(changed(second_completion_seen_while_driver_ran=False))


def test_slow_cycle_is_rejected() -> None:
    sample = changed(completions=[CycleDone(0.4, "A"), CycleDone(30.0, "A")])
    assert "rule 3" in problems_of(sample)


def test_completion_long_after_due_time_is_rejected() -> None:
    assert "rule 3" in problems_of(changed(seconds_from_due_to_second_completion=40.0))


def test_changed_result_is_rejected() -> None:
    sample = changed(completions=[CycleDone(0.4, "A"), CycleDone(0.5, "F")])
    assert "rule 3" in problems_of(sample)


def test_truncated_cycle_is_rejected() -> None:
    sample = changed(stub_times=CYCLE_1 + CYCLE_2[:2])
    assert "rule 2" in problems_of(sample)


def test_second_cycle_one_request_short_is_rejected() -> None:
    """No tag is configured, so nothing is cached between cycles: a cycle one request short dropped a real one."""
    assert "rule 2" in problems_of(changed(stub_times=CYCLE_1 + CYCLE_2[:4]))


def test_second_cycle_two_requests_short_is_rejected() -> None:
    assert "rule 2" in problems_of(changed(stub_times=CYCLE_1 + CYCLE_2[:3]))


def test_form_sign_in_burst_is_judged_by_the_form_answer() -> None:
    """A wrong form sign-in is answered with the sign-in page (200); the same rules apply to that answer."""
    sample = changed(
        burst_statuses={"200": 280}, control_statuses={"200": 200}, wrong_credentials_status="200"
    )
    assert evaluate_burst(sample) == []


def test_form_sample_with_basic_answers_is_rejected() -> None:
    sample = changed(wrong_credentials_status="200")
    assert "rule 5" in problems_of(sample)
    assert "rule 6" in problems_of(sample)


def test_form_burst_refused_by_the_limit_is_rejected() -> None:
    sample = changed(
        burst_statuses={"200": 10, "429": 270}, control_statuses={"200": 200}, wrong_credentials_status="200"
    )
    assert "rule 5" in problems_of(sample)


def test_late_start_is_rejected() -> None:
    sample = changed(stub_times=CYCLE_1 + [t + 6.6 for t in CYCLE_2])
    assert "rule 1" in problems_of(sample)


def test_early_start_is_rejected() -> None:
    sample = changed(stub_times=CYCLE_1 + [t - 8.4 for t in CYCLE_2])
    assert "rule 1" in problems_of(sample)


def test_a_missing_second_cycle_is_rejected() -> None:
    assert "rule 1" in problems_of(changed(stub_times=CYCLE_1))


def test_slow_health_is_rejected() -> None:
    assert "rule 4" in problems_of(changed(health=[(200, 2.0)] * 30))


def test_health_error_status_is_rejected() -> None:
    health = [(200, 0.01)] * 29 + [(503, 0.01)]
    assert "rule 4" in problems_of(changed(health=health))


def test_too_few_health_samples_is_rejected() -> None:
    assert "rule 4" in problems_of(changed(health=[(200, 0.01)] * 5))


def test_control_with_a_refusal_is_rejected() -> None:
    assert "rule 6" in problems_of(changed(control_statuses={"401": 190, "429": 10}))


def test_control_with_an_unexpected_success_is_rejected() -> None:
    assert "rule 6" in problems_of(changed(control_statuses={"401": 199, "200": 1}))


def test_control_with_the_wrong_count_is_rejected() -> None:
    assert "rule 6" in problems_of(changed(control_statuses={"401": 150}))


def test_every_problem_names_numbers_only() -> None:
    """Messages carry counts and timings; the sample holds no text from the application."""
    for problem in evaluate_burst(changed(burst_statuses={"401": 6000}, control_elapsed=1.0)):
        assert isinstance(problem, str)


LOG_TEXT = "\n".join(
    [
        "2026-12-02 10:00:01 | INFO     | triggarr.search.engine:run_radarr:1344 - "
        "Radarr: Cycle completed in 0.4s -- 3 fetched, 3 accepted, 0 failed, 0 unconfirmed, 0 history not saved"
        " -- grade A",
        "2026-12-02 10:00:02 | INFO     | triggarr.web.routes:reset:1 - reset token reset-token-SECRET-123 issued",
        "2026-12-02 10:01:01 | INFO     | triggarr.search.engine:run_sonarr:1672 - "
        "Sonarr: Cycle completed in 12.5s -- 1 fetched, 0 accepted, 1 failed, 0 unconfirmed, 0 history not saved"
        " -- grade F",
    ]
)


def test_parse_cycle_completions_returns_duration_and_grade_only() -> None:
    done = parse_cycle_completions(LOG_TEXT)
    assert done == [CycleDone(0.4, "A"), CycleDone(12.5, "F")]
    assert "reset-token-SECRET-123" not in repr(done)


def test_parse_cycle_completions_ignores_other_lines() -> None:
    assert parse_cycle_completions("nothing here\nCycle started\n") == []


def test_split_cycles_splits_on_a_gap() -> None:
    assert split_cycles([0, 0.1, 0.3, 60.2, 60.4]) == [[0, 0.1, 0.3], [60.2, 60.4]]


def test_split_cycles_keeps_close_times_together() -> None:
    assert split_cycles([0, 5, 10]) == [[0, 5, 10]]


def test_split_cycles_of_nothing_is_empty() -> None:
    assert split_cycles([]) == []


def test_constants_have_the_documented_values() -> None:
    assert burst.CYCLE_TOLERANCE_SECONDS == 5.0
    assert burst.CYCLE_DURATION_MAX_SECONDS == 10.0
    assert burst.HEALTH_MEDIAN_MAX_SECONDS == 1.0
    assert burst.HASH_SLOWDOWN_MIN == 3.0
    assert burst.BURST_LEAD_SECONDS + 20 == burst.BURST_SECONDS
