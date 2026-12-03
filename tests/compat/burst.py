"""The pass/fail rules of the compatibility sign-in burst.

Standard library only: this module is imported by a test in the default run, which has no Docker. The image
test measures a ``BurstSample``; ``evaluate_burst`` is the only place that decides whether the measurement
shows a real hashing burst and an on-time, finished scheduled cycle. Nothing here keeps application log text:
the parser returns only a duration and a grade word.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

# The fixture sets search_interval = 1, the smallest value, so the test waits one minute, not thirty.
CYCLE_INTERVAL_SECONDS = 60
# An idle scheduler fires well under a second after its due time and a shared runner can stall a process for
# one to two seconds; hashing on the event loop would push the cycle back by far more than this.
CYCLE_TOLERANCE_SECONDS = 5.0
# A cycle against the stand-in media app takes well under a second; ten seconds allows a slow runner and is far
# below what a starved loop produces.
CYCLE_DURATION_MAX_SECONDS = 10.0
# Requests more than this far apart belong to different cycles.
CYCLE_GAP_SPLIT_SECONDS = 20
# /health is sampled once a second during the burst; a blocked loop makes every sample wait for queued hashes
# while a healthy one answers in milliseconds. The median is the sensitive check.
HEALTH_MEDIAN_MAX_SECONDS = 1.0
# The worst-case bound tolerates one stalled sample.
HEALTH_WORST_MAX_SECONDS = 3.0
# The least number of health samples that makes the median meaningful.
HEALTH_MIN_SAMPLES = 20
# The burst starts 15 s before the second cycle is due and runs 20 s past it, which leaves room for the start
# tolerance plus the duration bound before the driver exits.
BURST_SECONDS = 35
BURST_CONCURRENCY = 8
BURST_LEAD_SECONDS = 15
# Thirty hashes on two threads is several seconds of continuous hashing around the due time.
BURST_MIN_HASHED = 30
# The password check runs on at most two worker threads.
HASH_SLOTS = 2
# No machine computes a cost-12 bcrypt hash in under 50 ms, so at most HASH_SLOTS * BURST_SECONDS /
# HASH_MIN_SECONDS hashed answers fit in the burst; answers that skip the hash arrive many times faster.
HASH_MIN_SECONDS = 0.05
# The control run uses the account name "nobody", which never reaches the password check.
CONTROL_COUNT = 200
# The burst's answers per second must be at most one third of the control's.
HASH_SLOWDOWN_MIN = 3.0

# The tag list is cached for an hour, so a second cycle can legitimately send one request fewer than the first.
CYCLE_CACHED_REQUESTS_MAX = 1

_COMPLETION = re.compile(r"Cycle completed in (\d+(?:\.\d+)?)s\b.*?\bgrade (\S+)\s*$")


@dataclass(frozen=True)
class CycleDone:
    """One finished search cycle as the application reported it: its duration in seconds and its grade."""

    elapsed: float
    grade: str


@dataclass(frozen=True)
class BurstSample:
    """Everything the image test measured. ``stub_times`` are the stand-in's own clock; the rest is the runner's."""

    stub_times: list[float]
    completions: list[CycleDone]
    second_completion_seen_while_driver_ran: bool
    seconds_from_due_to_second_completion: float | None
    health: list[tuple[int, float]]
    burst_statuses: dict[str, int]
    burst_errors: int
    burst_exit_code: int
    control_statuses: dict[str, int]
    control_elapsed: float
    # What a wrong password is answered with on the path under test: Basic answers 401; the sign-in form shows
    # the sign-in page again with 200. A refusal by the limit is 429 on both and never counts as a check.
    wrong_credentials_status: str = "401"


def split_cycles(times: list[float]) -> list[list[float]]:
    """Group request times into cycles: a new cycle starts where two consecutive times are far apart."""
    cycles: list[list[float]] = []
    for moment in sorted(times):
        if cycles and moment - cycles[-1][-1] <= CYCLE_GAP_SPLIT_SECONDS:
            cycles[-1].append(moment)
        else:
            cycles.append([moment])
    return cycles


def parse_cycle_completions(log_text: str) -> list[CycleDone]:
    """One entry per ``Cycle completed in`` line, in order; only the duration and the grade word are kept."""
    done: list[CycleDone] = []
    for line in log_text.splitlines():
        if "Cycle completed in " not in line:
            continue
        match = _COMPLETION.search(line)
        if match:
            done.append(CycleDone(elapsed=float(match.group(1)), grade=match.group(2)))
    return done


def _cycle_problems(sample: BurstSample) -> list[str]:
    problems: list[str] = []
    cycles = split_cycles(sample.stub_times)
    if len(cycles) < 2:
        return [f"rule 1: only {len(cycles)} cycle(s) reached the stand-in media app; at least 2 are needed"]
    gap = cycles[1][0] - cycles[0][0]
    if abs(gap - CYCLE_INTERVAL_SECONDS) > CYCLE_TOLERANCE_SECONDS:
        problems.append(
            f"rule 1: the second cycle started {gap:.1f} s after the first; expected {CYCLE_INTERVAL_SECONDS} s "
            f"within {CYCLE_TOLERANCE_SECONDS} s"
        )
    if len(cycles[1]) < len(cycles[0]) - CYCLE_CACHED_REQUESTS_MAX:
        problems.append(
            f"rule 2: the second cycle sent {len(cycles[1])} requests, the first sent {len(cycles[0])} "
            f"(at most {CYCLE_CACHED_REQUESTS_MAX} fewer is allowed); the whole sequence did not go out"
        )
    return problems


def _completion_problems(sample: BurstSample) -> list[str]:
    done = sample.completions
    if len(done) < 2:
        return [f"rule 3: {len(done)} cycle completion(s) reported; the second cycle started but did not finish"]
    problems: list[str] = []
    first, second = done[0], done[1]
    if not sample.second_completion_seen_while_driver_ran:
        problems.append("rule 3: the second cycle's completion was not seen while the burst was still running")
    if second.grade != first.grade:
        problems.append(f"rule 3: the second cycle's grade {second.grade!r} differs from the first's {first.grade!r}")
    if second.elapsed > CYCLE_DURATION_MAX_SECONDS:
        problems.append(
            f"rule 3: the second cycle took {second.elapsed:.1f} s; the limit is {CYCLE_DURATION_MAX_SECONDS} s"
        )
    late = sample.seconds_from_due_to_second_completion
    bound = CYCLE_TOLERANCE_SECONDS + CYCLE_DURATION_MAX_SECONDS
    if late is None or late > bound:
        shown = "never" if late is None else f"{late:.1f} s"
        problems.append(f"rule 3: the second cycle completed {shown} after its due time; the limit is {bound} s")
    return problems


def _health_problems(sample: BurstSample) -> list[str]:
    health = sample.health
    if len(health) < HEALTH_MIN_SAMPLES:
        return [f"rule 4: {len(health)} health samples taken; at least {HEALTH_MIN_SAMPLES} are needed"]
    problems: list[str] = []
    bad = sorted({status for status, _ in health if status != 200})
    if bad:
        problems.append(f"rule 4: health answered with status {bad} during the burst; expected 200 every time")
    times = [seconds for _, seconds in health]
    median = statistics.median(times)
    worst = max(times)
    if median >= HEALTH_MEDIAN_MAX_SECONDS:
        problems.append(f"rule 4: median health time {median:.2f} s; the limit is {HEALTH_MEDIAN_MAX_SECONDS} s")
    if worst >= HEALTH_WORST_MAX_SECONDS:
        problems.append(f"rule 4: slowest health time {worst:.2f} s; the limit is {HEALTH_WORST_MAX_SECONDS} s")
    return problems


def _burst_problems(sample: BurstSample) -> list[str]:
    problems: list[str] = []
    if sample.burst_exit_code != 0 or sample.burst_errors != 0:
        problems.append(
            f"rule 5: the burst driver exited {sample.burst_exit_code} with {sample.burst_errors} connection error(s)"
        )
    answer = sample.wrong_credentials_status
    other = {status: count for status, count in sample.burst_statuses.items() if status != answer}
    if other:
        problems.append(
            f"rule 5: burst answers other than {answer}: {other}; every attempt must be answered {answer} after a "
            "password check (a 429 is a refusal without one)"
        )
    hashed = sample.burst_statuses.get(answer, 0)
    ceiling = HASH_SLOTS * BURST_SECONDS / HASH_MIN_SECONDS
    if hashed < BURST_MIN_HASHED:
        problems.append(f"rule 5: only {hashed} hashed answers; a sustained burst needs at least {BURST_MIN_HASHED}")
    if hashed > ceiling:
        problems.append(
            f"rule 5: {hashed} answers in {BURST_SECONDS} s is more than {ceiling:.0f} that "
            f"{HASH_SLOTS} hashing threads can produce; the attempts were not being hashed"
        )
    return problems


def _control_problems(sample: BurstSample) -> list[str]:
    answer = sample.wrong_credentials_status
    expected = {answer: CONTROL_COUNT}
    if sample.control_statuses != expected:
        return [f"rule 6: the control answered {sample.control_statuses}; expected exactly {expected}"]
    if sample.control_elapsed <= 0:
        return [f"rule 6: the control reports an elapsed time of {sample.control_elapsed} s"]
    control_rate = CONTROL_COUNT / sample.control_elapsed
    burst_rate = sample.burst_statuses.get(answer, 0) / BURST_SECONDS
    if burst_rate * HASH_SLOWDOWN_MIN > control_rate:
        return [
            f"rule 6: the burst ran at {burst_rate:.1f} answers/s and the no-hash control at {control_rate:.1f}/s; "
            f"the burst must be at least {HASH_SLOWDOWN_MIN}x slower, so it was not bounded by hashing"
        ]
    return []


def evaluate_burst(sample: BurstSample) -> list[str]:
    """The problems found in the measurement, each a sentence with its numbers; an empty list is a pass."""
    return [
        *_cycle_problems(sample),
        *_completion_problems(sample),
        *_health_problems(sample),
        *_burst_problems(sample),
        *_control_problems(sample),
    ]
