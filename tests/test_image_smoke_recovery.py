"""Unit tests for the non-object state file recovery step of tests/harness/image_smoke.py.

These tests never touch a real Docker daemon: the matchers are pure functions and
the step body runs against a scripted double installed in place of the
``stack`` and ``checks`` helpers it calls.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from tests.harness import checks, image_smoke, stack

_KIND_WORDS = {b"[]": "a list", b"42": "a number", b"null": "null"}


def _exited() -> checks.SmokeCheckError:
    return checks.SmokeCheckError("container-exited", "x exited with code 3 before becoming healthy")


def _warning_line(kind_word: str) -> str:
    return (
        f"2026-11-30 | WARNING | State file /config/state.json held {kind_word} where a JSON object was expected; "
        "queue progress and last-run times were reset to defaults (search history is unaffected). "
        "A copy was kept at /config/state.json.corrupt for diagnosis."
    )


# ---------------------------------------------------------------------------
# matchers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind_word", ["a list", "a number", "null"])
def test_count_recovery_warnings_matches_each_kind_word(kind_word: str) -> None:
    assert image_smoke._count_recovery_warnings(_warning_line(kind_word)) == 1


def test_count_recovery_warnings_counts_lines() -> None:
    logs = _warning_line("a list") + "\nsomething else\n" + _warning_line("null")
    assert image_smoke._count_recovery_warnings(logs) == 2


@pytest.mark.parametrize(
    "line",
    [
        "Radarr: Connection refused",
        "Connection failed -- will retry",
        "State saved",
        "State file /config/state.json could not be parsed; starting from defaults",
    ],
)
def test_count_recovery_warnings_ignores_unrelated_lines(line: str) -> None:
    assert image_smoke._count_recovery_warnings(line) == 0


def test_count_recovery_warnings_tolerates_reworded_tail() -> None:
    line = "State file /config/state.json held a list where a JSON object was expected; set aside and reset."
    assert image_smoke._count_recovery_warnings(line) == 1


@pytest.mark.parametrize(
    ("logs", "expected"),
    [
        ("Traceback (most recent call last):\n  File x", True),
        ("AttributeError: 'list' object has no attribute 'get'", True),
        ("TypeError: x", True),
        ("Radarr: Connection refused", False),
        ("Connection failed -- will retry", False),
        (_warning_line("a list"), False),
    ],
)
def test_has_crash_markers(logs: str, expected: bool) -> None:
    assert image_smoke._has_crash_markers(logs) is expected


# ---------------------------------------------------------------------------
# scripted Docker double
# ---------------------------------------------------------------------------


@dataclass
class _Script:
    events: list[tuple[str, ...]] = field(default_factory=list)
    volumes: list[str] = field(default_factory=list)
    seeded: list[tuple[str, str, bytes]] = field(default_factory=list)  # (volume, dest_name, bytes)
    start_roles: list[str] = field(default_factory=list)
    docker_calls: list[list[str]] = field(default_factory=list)
    # keyed by the role suffix: first / recovered / again
    start_raises: dict[str, Exception] = field(default_factory=dict)
    health_raises: dict[str, Exception] = field(default_factory=dict)
    logs: dict[str, str] = field(default_factory=dict)
    logs_fn: dict[str, Callable[[str], str]] = field(default_factory=dict)
    first_health_raises: Exception | None = None
    exit_code: int = 3
    state_cat: Callable[[], str] | None = None
    sha_override: Callable[[str], subprocess.CompletedProcess[str]] | None = None
    current_injected: bytes = b""
    current_volume: str = ""

    def suffix(self, name: str) -> str:
        return name.rsplit("-", 1)[-1]

    def default_logs(self, suffix: str) -> str:
        if suffix == "recovered":
            return "started\n" + _warning_line(_KIND_WORDS[self.current_injected]) + "\nRadarr: Connection refused\n"
        return "started\nRadarr: Connection refused\n"


def _install_scripted_stack(monkeypatch: pytest.MonkeyPatch) -> _Script:
    script = _Script()
    ev = script.events

    def create_volume(session: stack.HarnessSession, role: str) -> str:
        name = session.name(role)
        script.volumes.append(name)
        ev.append(("create_volume", name))
        return name

    def seed_volume(
        session: stack.HarnessSession,
        role: str,
        *,
        image: str,
        volume: str,
        config_file: Path,
        dest_name: str = "triggarr.toml",
    ) -> None:
        data = Path(config_file).read_bytes()
        script.seeded.append((volume, dest_name, data))
        if dest_name == "state.json":
            script.current_injected = data
            script.current_volume = volume
            ev.append(("inject", dest_name))
        else:
            ev.append(("seed", dest_name))

    def start_triggarr(
        session: stack.HarnessSession, *, role: str, image: str, volume: str, network: str | None
    ) -> tuple[str, int]:
        script.start_roles.append(role)
        ev.append(("start", role))
        suffix = role.rsplit("-", 1)[-1]
        if suffix in script.start_raises:
            raise script.start_raises[suffix]
        return session.name(role), 9999

    def wait_for_http_health(base: str, timeout: float, *, poll_interval: float = 1.0) -> None:
        ev.append(("wait_http_health",))
        if script.first_health_raises is not None:
            raise script.first_health_raises

    def wait_for_health_or_exit(name: str, base: str, timeout: float, *, poll_interval: float = 1.0) -> None:
        ev.append(("wait_health_or_exit", script.suffix(name)))
        error = script.health_raises.get(script.suffix(name))
        if error is not None:
            raise error

    def wait_for_exit(name: str, timeout: float, *, poll_interval: float = 0.5) -> int:
        ev.append(("wait_for_exit", script.suffix(name)))
        return script.exit_code

    def exec_in(
        name: str, args: list[str], *, user: str | None = None, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        if args[0] == "cat":
            text = script.state_cat() if script.state_cat else "{}"
            return subprocess.CompletedProcess(args, 0, text, "")
        if args[0] == "sha256sum":
            if script.sha_override is not None:
                return script.sha_override(name)
            digest = hashlib.sha256(script.current_injected).hexdigest()
            return subprocess.CompletedProcess(args, 0, f"{digest}  {args[1]}\n", "")
        raise AssertionError(f"unexpected exec {args}")

    def container_logs(name: str) -> str:
        suffix = script.suffix(name)
        ev.append(("container_logs", name))
        if suffix in script.logs_fn:
            return script.logs_fn[suffix](name)
        return script.logs.get(suffix, script.default_logs(suffix))

    def stop_and_remove(name: str) -> None:
        ev.append(("stop_and_remove", script.suffix(name)))

    def run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        script.docker_calls.append(list(args))
        ev.append(("run_docker", *args))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(image_smoke.stack, "create_volume", create_volume)
    monkeypatch.setattr(image_smoke.stack, "seed_volume", seed_volume)
    monkeypatch.setattr(image_smoke.stack, "start_triggarr", start_triggarr)
    monkeypatch.setattr(image_smoke.stack, "wait_for_http_health", wait_for_http_health)
    monkeypatch.setattr(image_smoke.stack, "wait_for_health_or_exit", wait_for_health_or_exit)
    monkeypatch.setattr(image_smoke.stack, "wait_for_exit", wait_for_exit)
    monkeypatch.setattr(image_smoke.stack, "exec_in", exec_in)
    monkeypatch.setattr(image_smoke.stack, "container_logs", container_logs)
    monkeypatch.setattr(image_smoke.stack, "stop_and_remove", stop_and_remove)
    monkeypatch.setattr(image_smoke.stack, "run_docker", run_docker)
    monkeypatch.setattr(
        image_smoke.checks, "complete_setup", lambda base, user, pw: ev.append(("complete_setup",)) or "cookie"
    )
    monkeypatch.setattr(image_smoke.checks, "check_setup_closed", lambda base: ev.append(("check_setup_closed",)))
    monkeypatch.setattr(image_smoke.checks, "login", lambda base, user, pw: ev.append(("login",)) or "cookie")
    monkeypatch.setattr(image_smoke.checks, "check_dashboard", lambda base, cookie: ev.append(("check_dashboard",)))
    monkeypatch.setattr(image_smoke.time, "sleep", lambda seconds: None)
    return script


def _run_step(script: _Script) -> dict[str, str]:
    session = stack.new_session("smoke")
    collected: dict[str, str] = {}
    image_smoke._step_f_state_recovery(session, "img", "ci-admin", "pw-secret", collected)
    return collected


def _step_error(script: _Script) -> checks.SmokeCheckError:
    session = stack.new_session("smoke")
    collected: dict[str, str] = {}
    with pytest.raises(checks.SmokeCheckError) as excinfo:
        image_smoke._step_f_state_recovery(session, "img", "ci-admin", "pw-secret", collected)
    script.collected = collected  # type: ignore[attr-defined]
    return excinfo.value


# ---------------------------------------------------------------------------
# step body
# ---------------------------------------------------------------------------


def test_step_f_runs_three_isolated_values(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.state_cat = lambda: "{}"
    collected = _run_step(script)

    assert len(script.volumes) == 3
    assert len(set(script.volumes)) == 3
    injected = [(dest, data) for _vol, dest, data in script.seeded if dest == "state.json"]
    assert injected == [("state.json", b"[]"), ("state.json", b"42"), ("state.json", b"null")]
    assert len(script.start_roles) == 9
    assert len(set(script.start_roles)) == 9
    assert len(collected) == 9


def test_step_f_sets_up_admin_before_injection_and_logs_in_after(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    _run_step(script)

    names = [
        event[0] if event[0] != "wait_health_or_exit" else f"wait_health_or_exit:{event[1]}"
        for event in script.events
    ]
    first_value = names[: names.index("create_volume", 1)]
    expected = [
        "complete_setup",
        "stop_and_remove",
        "inject",
        "wait_health_or_exit:recovered",
        "check_setup_closed",
        "login",
        "check_dashboard",
    ]
    positions = [first_value.index(item) for item in expected]
    assert positions == sorted(positions)


def test_step_f_crash_after_injection_is_state_recovery_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.health_raises["recovered"] = _exited()
    error = _step_error(script)
    assert error.reason == "state-recovery-crash"
    assert "list" in error.detail
    assert "3" in error.detail


def test_step_f_port_lookup_failure_after_injection_is_state_recovery_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.start_raises["recovered"] = IndexError("list index out of range")
    error = _step_error(script)
    assert error.reason == "state-recovery-crash"


def _docker_run_failure(returncode: int) -> subprocess.CalledProcessError:
    return subprocess.CalledProcessError(
        returncode, ["/usr/bin/docker", "run", "-d", "--name", "x", "img"], "RAW-STDOUT", "RAW-STDERR"
    )


@pytest.mark.parametrize(
    "returncode",
    [
        125,  # daemon/create error: no container was created
        127,  # created but the runtime could not start it
    ],
)
@pytest.mark.parametrize("suffix", ["recovered", "again"])
def test_step_f_docker_run_failure_is_a_setup_error_not_a_crash(
    monkeypatch: pytest.MonkeyPatch, returncode: int, suffix: str
) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.start_raises[suffix] = _docker_run_failure(returncode)
    error = _step_error(script)

    assert error.reason == "state-recovery-start-failed"
    assert "list" in error.detail
    assert str(returncode) in error.detail
    assert "RAW-STDOUT" not in error.detail
    assert "RAW-STDERR" not in error.detail
    # No exit-wait on a container that may not exist (would end as exit-timeout).
    assert ("wait_for_exit", suffix) not in script.events
    # The possibly-created container is still force-removed in cleanup.
    assert any(call[:3] == ["docker", "rm", "-f"] and call[3].endswith(f"-{suffix}") for call in script.docker_calls)


def test_step_f_port_lookup_called_process_error_is_state_recovery_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.start_raises["recovered"] = subprocess.CalledProcessError(1, ["/usr/bin/docker", "port", "x", "8080/tcp"])
    error = _step_error(script)
    assert error.reason == "state-recovery-crash"


def test_step_f_collects_logs_then_removes_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.health_raises["recovered"] = _exited()
    script.logs["recovered"] = "Traceback (most recent call last):\nAttributeError: boom\n"
    error = _step_error(script)
    assert error.reason == "state-recovery-crash"

    collected: dict[str, str] = script.collected  # type: ignore[attr-defined]
    crashed_role = next(role for role in collected if role.endswith("-recovered"))
    assert "AttributeError" in collected[crashed_role]

    crashed_name = next(e[1] for e in script.events if e[0] == "container_logs" and e[1].endswith("-recovered"))
    log_index = script.events.index(("container_logs", crashed_name))
    rm_index = script.events.index(("run_docker", "docker", "rm", "-f", crashed_name))
    assert log_index < rm_index
    assert ["docker", "volume", "rm", "-f", script.volumes[0]] in script.docker_calls


def test_step_f_first_clean_start_failure_keeps_its_own_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.first_health_raises = checks.SmokeCheckError("health-timeout", "x")
    error = _step_error(script)
    assert error.reason == "health-timeout"


@pytest.mark.parametrize("count", [0, 2])
def test_step_f_warning_count_must_be_exactly_one(monkeypatch: pytest.MonkeyPatch, count: int) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.logs["recovered"] = "started\n" + (_warning_line("a list") + "\n") * count
    error = _step_error(script)
    assert error.reason == "state-recovery-warning"


def test_step_f_traceback_in_recovered_log_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.logs["recovered"] = _warning_line("a list") + "\nTraceback (most recent call last):\n"
    error = _step_error(script)
    assert error.reason == "state-recovery-traceback"


def test_step_f_state_never_becomes_object_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    monkeypatch.setattr(image_smoke, "_STATE_REWRITE_TIMEOUT", 0.05)
    script.state_cat = lambda: "[]"
    error = _step_error(script)
    assert error.reason == "state-recovery-not-object"
    assert "list" in error.detail


def test_step_f_set_aside_copy_must_hold_injected_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.sha_override = lambda name: subprocess.CompletedProcess([], 0, "0" * 64 + "  x\n", "")
    assert _step_error(script).reason == "state-recovery-setaside"


def test_step_f_set_aside_copy_missing_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.sha_override = lambda name: subprocess.CompletedProcess([], 1, "", "No such file")
    assert _step_error(script).reason == "state-recovery-setaside"


def test_step_f_warning_on_next_restart_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.logs["again"] = _warning_line("a list") + "\n"
    assert _step_error(script).reason == "state-recovery-repeat"


def test_step_f_next_restart_crash_is_state_recovery_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_scripted_stack(monkeypatch)
    script.health_raises["again"] = _exited()
    assert _step_error(script).reason == "state-recovery-crash"


# ---------------------------------------------------------------------------
# step G: failed-upgrade backups (scripted observations, not product logic)
# ---------------------------------------------------------------------------

_BASE_FILES = ["triggarr.db", "triggarr.toml"]
_GOOD_DIGEST = "a" * 64
_BAD_DIGEST = "b" * 64


def _listing(*backups: str) -> list[str]:
    return sorted([*_BASE_FILES, *backups])


def _capped_listings() -> list[list[str]]:
    return [
        _listing(),
        _listing(_ORIGINAL),
        _listing(_ORIGINAL, T1),
        _listing(_ORIGINAL, T1, T2),
        _listing(_ORIGINAL, T1, T2, T3),
        _listing(_ORIGINAL, T2, T3, T4),
        _listing(_ORIGINAL, T3, T4, T5),
    ]


@dataclass
class _GScript:
    listings: list[list[str]] = field(default_factory=_capped_listings)
    events: list[tuple[str, ...]] = field(default_factory=list)
    start_calls: list[dict[str, str]] = field(default_factory=list)
    helper_calls: list[dict[str, Any]] = field(default_factory=list)
    docker_calls: list[list[str]] = field(default_factory=list)
    exit_codes: dict[int, int] = field(default_factory=dict)
    wait_raises: dict[int, Exception] = field(default_factory=dict)
    logs: dict[int, str] = field(default_factory=dict)
    digests: dict[str, str] = field(default_factory=dict)  # keyed by sha role
    staging_exit: int = 0
    listing_index: int = 0
    volumes: list[str] = field(default_factory=list)
    collected: dict[str, str] = field(default_factory=dict)


def _attempt_number(name: str) -> int:
    return int(name.rsplit("-", 1)[-1])


def _install_step_g_stack(monkeypatch: pytest.MonkeyPatch) -> _GScript:
    script = _GScript()
    ev = script.events

    def create_volume(session: stack.HarnessSession, role: str) -> str:
        name = session.name(role)
        script.volumes.append(name)
        return name

    def seed_volume(session: stack.HarnessSession, role: str, **kwargs: Any) -> None:
        ev.append(("seed", role))

    def start_triggarr_unpublished(session: stack.HarnessSession, *, role: str, image: str, volume: str) -> str:
        script.start_calls.append({"role": role, "volume": volume})
        ev.append(("start", role))
        return session.name(role)

    def wait_for_exit(name: str, timeout: float, *, poll_interval: float = 0.5) -> int:
        attempt = _attempt_number(name)
        ev.append(("wait_for_exit", name))
        if attempt in script.wait_raises:
            raise script.wait_raises[attempt]
        return script.exit_codes.get(attempt, 3)

    def container_logs(name: str) -> str:
        ev.append(("container_logs", name))
        return script.logs.get(_attempt_number(name), _BLOCKED_LINE + "\nApplication startup failed. Exiting.\n")

    def run_volume_helper(
        session: stack.HarnessSession, role: str, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        script.helper_calls.append({"role": role, **kwargs})
        ev.append(("helper", role))
        return subprocess.CompletedProcess([], script.staging_exit, "", "")

    def list_volume_files(session: stack.HarnessSession, role: str, *, image: str, volume: str) -> list[str]:
        ev.append(("list", role))
        listing = script.listings[min(script.listing_index, len(script.listings) - 1)]
        script.listing_index += 1
        return list(listing)

    def sha256_volume_file(
        session: stack.HarnessSession, role: str, *, image: str, volume: str, file_name: str
    ) -> str:
        ev.append(("sha", role))
        return script.digests.get(role, _GOOD_DIGEST)

    def run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        script.docker_calls.append(list(args))
        ev.append(("run_docker", *args))
        return subprocess.CompletedProcess(args, 0, "", "")

    def refuse_published_start(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("step G must not publish a port")

    monkeypatch.setattr(image_smoke.stack, "create_volume", create_volume)
    monkeypatch.setattr(image_smoke.stack, "seed_volume", seed_volume)
    monkeypatch.setattr(image_smoke.stack, "start_triggarr_unpublished", start_triggarr_unpublished)
    monkeypatch.setattr(image_smoke.stack, "start_triggarr", refuse_published_start)
    monkeypatch.setattr(image_smoke.stack, "wait_for_exit", wait_for_exit)
    monkeypatch.setattr(image_smoke.stack, "container_logs", container_logs)
    monkeypatch.setattr(image_smoke.stack, "run_volume_helper", run_volume_helper)
    monkeypatch.setattr(image_smoke.stack, "list_volume_files", list_volume_files)
    monkeypatch.setattr(image_smoke.stack, "sha256_volume_file", sha256_volume_file)
    monkeypatch.setattr(image_smoke.stack, "run_docker", run_docker)
    return script


def _run_step_g(script: _GScript) -> dict[str, str]:
    session = stack.new_session("smoke")
    script.collected = {}
    image_smoke._step_g_failed_upgrade_backups(session, "img", script.collected)
    return script.collected


def _step_g_error(script: _GScript) -> checks.SmokeCheckError:
    with pytest.raises(checks.SmokeCheckError) as excinfo:
        _run_step_g(script)
    return excinfo.value


def test_step_g_passes_on_capped_listings(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    collected = _run_step_g(script)
    assert len(script.start_calls) == 6
    assert len({call["volume"] for call in script.start_calls}) == 1
    assert len({call["role"] for call in script.start_calls}) == 6
    assert len(collected) == 6


def test_step_g_stages_with_the_fixture_script_once(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    _run_step_g(script)
    staging = [call for call in script.helper_calls if call.get("entrypoint") == "python"]
    assert len(staging) == 1
    assert staging[0]["read_only"] is False
    assert staging[0]["command"] == ["-c", _STAGE_FIXTURE.read_text(encoding="utf-8")]
    assert script.events.index(("helper", staging[0]["role"])) < script.events.index(("start", "upgrade-attempt-1"))


def test_step_g_fails_when_backups_exceed_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.listings[5] = _listing(_ORIGINAL, T1, T2, T3, T4)
    script.listings[6] = _listing(_ORIGINAL, T1, T2, T3, T4, T5)
    error = _step_g_error(script)
    assert error.reason == "upgrade-backup-cap"
    assert "4" in error.detail and "6" in error.detail


def test_step_g_fails_when_an_attempt_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.exit_codes[2] = 0
    assert _step_g_error(script).reason == "upgrade-exit-zero"


def test_step_g_fails_on_an_unrelated_startup_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.exit_codes[1] = 1
    script.logs[1] = "Default config written to /config/triggarr.toml"
    assert _step_g_error(script).reason == "upgrade-wrong-failure"


def test_step_g_fails_when_no_new_backup_name_appears(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.listings[3] = script.listings[2]
    error = _step_g_error(script)
    assert error.reason == "upgrade-backup-missing"
    assert "3" in error.detail


def test_step_g_fails_when_attempt_one_does_not_create_the_original(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.listings[1] = _listing(T1)
    assert _step_g_error(script).reason == "upgrade-original-missing"


def test_step_g_fails_when_original_differs_from_source(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.digests["upgrade-sha-original-1"] = _BAD_DIGEST
    assert _step_g_error(script).reason == "upgrade-original-mismatch"


def test_step_g_fails_when_original_changes_by_attempt_six(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.digests["upgrade-sha-original-6"] = _BAD_DIGEST
    assert _step_g_error(script).reason == "upgrade-original-changed"


def test_step_g_fails_when_original_is_gone_at_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.listings[6] = _listing(T3, T4, T5)
    assert _step_g_error(script).reason == "upgrade-original-changed"


def test_step_g_fails_when_source_database_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.digests["upgrade-sha-source-6"] = _BAD_DIGEST
    assert _step_g_error(script).reason == "upgrade-source-changed"


def test_step_g_fails_when_staging_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.staging_exit = 1
    assert _step_g_error(script).reason == "upgrade-staging-failed"
    assert script.start_calls == []


def test_step_g_collects_logs_then_removes_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.exit_codes[2] = 0
    script.logs[2] = "attempt two log text"
    error = _step_g_error(script)
    assert error.reason == "upgrade-exit-zero"
    role = "upgrade-attempt-2"
    assert script.collected[role] == "attempt two log text"
    name = next(e[1] for e in script.events if e[0] == "container_logs" and e[1].endswith("-2"))
    removals = [call for call in script.docker_calls if call[:2] == ["docker", "rm"] and call[-1] == name]
    assert removals == [["docker", "rm", name]]
    assert script.events.index(("container_logs", name)) < script.events.index(("run_docker", "docker", "rm", name))
    assert ["docker", "volume", "rm", "-f", script.volumes[0]] in script.docker_calls


def test_step_g_force_removes_a_live_container_when_wait_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    script.wait_raises[2] = checks.SmokeCheckError("exit-timeout", "x")
    error = _step_g_error(script)
    assert error.reason == "exit-timeout"
    assert "upgrade-attempt-2" in script.collected
    names = {e[1] for e in script.events if e[0] == "container_logs"}
    live_name = next(n for n in names if n.endswith("-2"))
    first_name = next(n for n in names if n.endswith("-1"))
    forced = ["docker", "rm", "-f", live_name]
    assert forced in script.docker_calls
    assert ["docker", "rm", "-f", first_name] not in script.docker_calls
    assert script.events.index(("container_logs", live_name)) < script.events.index(("run_docker", *forced))
    assert len(script.start_calls) == 2
    volume_rm = ["docker", "volume", "rm", "-f", script.volumes[0]]
    assert script.docker_calls.index(forced) < script.docker_calls.index(volume_rm)


def test_step_g_never_reruns_a_successful_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _install_step_g_stack(monkeypatch)
    _run_step_g(script)
    writable = [call for call in script.helper_calls if call.get("read_only") is False]
    assert len(writable) == 1
    assert len(script.start_calls) == 6


# ---------------------------------------------------------------------------
# wiring
# ---------------------------------------------------------------------------


def _install_recorded_steps(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> dict[str, tuple[Any, ...]]:
    """Replace identity check and every step with recorders; returns the arguments each step received."""
    seen: dict[str, tuple[Any, ...]] = {}

    def recorder(letter: str, result: Any = None) -> Callable[..., Any]:
        def record(*args: Any) -> Any:
            calls.append(letter)
            seen[letter] = args
            return result

        return record

    monkeypatch.setattr(image_smoke.stack, "assert_image_identity", lambda image, expected: None)
    monkeypatch.setattr(image_smoke, "_step_a_first_run", recorder("a"))
    monkeypatch.setattr(image_smoke, "_step_b_seeded_run", recorder("b", ("n", "v", "a", "http://x")))
    monkeypatch.setattr(image_smoke, "_step_c_restart", recorder("c", ("a2", "http://x")))
    monkeypatch.setattr(image_smoke, "_step_d_missing_static_asset", recorder("d"))
    monkeypatch.setattr(image_smoke, "_step_f_state_recovery", recorder("f"))
    monkeypatch.setattr(image_smoke, "_step_g_failed_upgrade_backups", recorder("g"))
    monkeypatch.setattr(image_smoke, "_step_e_log_hygiene", recorder("e"))
    return seen


def _id_file(tmp_path: Path) -> Path:
    path = tmp_path / "id.txt"
    path.write_text("sha256:abc\n", encoding="utf-8")
    return path


def test_run_calls_state_recovery_step(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)
    assert image_smoke._run("img", _id_file(tmp_path)) == 0
    assert "f" in calls


def test_run_runs_state_recovery_before_log_hygiene(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)
    image_smoke._run("img", _id_file(tmp_path))
    assert calls.index("d") < calls.index("f") < calls.index("e")


def test_run_passes_the_run_credentials_and_log_store_to_state_recovery(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []
    seen = _install_recorded_steps(monkeypatch, calls)
    image_smoke._run("img", _id_file(tmp_path))
    assert len(seen["f"]) == 5
    assert isinstance(seen["f"][3], str) and seen["f"][3]
    assert seen["f"][4] is seen["e"][1]


def test_run_returns_1_when_state_recovery_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def fail(*args: Any) -> None:
        raise checks.SmokeCheckError("state-recovery-crash", "x")

    monkeypatch.setattr(image_smoke, "_step_f_state_recovery", fail)
    assert image_smoke._run("img", _id_file(tmp_path)) == 1
    assert "e" not in calls


def test_main_returns_1_when_state_recovery_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def fail(*args: Any) -> None:
        raise checks.SmokeCheckError("state-recovery-crash", "x")

    monkeypatch.setattr(image_smoke, "_step_f_state_recovery", fail)
    argv = ["run", "--image", "img", "--expected-image-id-file", str(_id_file(tmp_path))]
    assert image_smoke.main(argv) == 1


def test_run_returns_1_when_state_recovery_raises_unexpected_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def boom(*args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(image_smoke, "_step_f_state_recovery", boom)
    assert image_smoke._run("img", _id_file(tmp_path)) == 1


def test_run_returns_0_when_every_step_passes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)
    assert image_smoke._run("img", _id_file(tmp_path)) == 0


# ---------------------------------------------------------------------------
# failed-upgrade helpers
# ---------------------------------------------------------------------------

T1, T2, T3, T4, T5 = (f"triggarr.v9-backup-20261130T12000000000{n}Z" for n in range(1, 6))
_ORIGINAL = "triggarr.v9-backup"
_BLOCKED_LINE = (
    "2026-11-30 | ERROR | Migration v10 failed and was rolled back; schema remains at the previous version "
    "(MigrationRecoveryError: lifetime_stats_v10 exists but lifetime_stats is missing or not in the expected "
    "shape; ...)"
)
_STAGE_FIXTURE = Path(image_smoke.__file__).resolve().parent / "fixtures" / "stage_v9_blocked_db.py"


def test_backup_names_keeps_original_and_timestamped_only() -> None:
    listing = [
        "triggarr.db",
        "triggarr.toml",
        _ORIGINAL,
        T1,
        "triggarr.v9-backup-20261130T120000000002Z.partial",
        "triggarr.v0-backup",
    ]
    assert image_smoke._backup_names(listing) == {_ORIGINAL, T1}


@pytest.mark.parametrize(
    "name",
    [
        "triggarr.v9-backup-",
        "triggarr.v9-backup-2026",
        "triggarr.v9-backup-20261130T120000000001",
        "triggarr.v10-backup",
        "xtriggarr.v9-backup",
        "triggarr.v9-backup.copy",
    ],
)
def test_backup_names_rejects_near_misses(name: str) -> None:
    assert image_smoke._backup_names([name]) == set()


def test_expected_final_backups_is_original_plus_last_three_created() -> None:
    assert image_smoke._expected_final_backups([_ORIGINAL, T1, T2, T3, T4, T5]) == {_ORIGINAL, T3, T4, T5}


def test_expected_final_backups_uses_creation_order_not_name_order() -> None:
    assert image_smoke._expected_final_backups([_ORIGINAL, T5, T1, T4, T2, T3]) == {_ORIGINAL, T4, T2, T3}


def test_expected_final_backups_with_fewer_than_three_retries() -> None:
    assert image_smoke._expected_final_backups([_ORIGINAL, T1]) == {_ORIGINAL, T1}
    assert image_smoke._expected_final_backups([_ORIGINAL]) == {_ORIGINAL}


def test_is_blocked_upgrade_failure_requires_rollback_line_and_named_table() -> None:
    assert image_smoke._is_blocked_upgrade_failure(_BLOCKED_LINE) is True
    assert image_smoke._is_blocked_upgrade_failure("Migration v10 failed and was rolled back; other reason") is False
    assert image_smoke._is_blocked_upgrade_failure("lifetime_stats_v10") is False
    assert image_smoke._is_blocked_upgrade_failure("Default config written to /config/triggarr.toml") is False
    assert image_smoke._is_blocked_upgrade_failure("") is False


def test_is_blocked_upgrade_failure_tolerates_reworded_tail() -> None:
    logs = "starting\nMigration v10 aborted, everything rolled back: table lifetime_stats_v10 is in the way\nexit"
    assert image_smoke._is_blocked_upgrade_failure(logs) is True


def test_is_blocked_upgrade_failure_rejects_blocker_named_only_on_another_line() -> None:
    # An unrelated v10 rollback must not count as the staged blocker just because
    # some other line (here the product's own leftover-discard warning) names the table.
    logs = (
        "WARNING | Discarded a leftover lifetime_stats_v10 partial copy before retrying migration v10\n"
        "ERROR | Migration v10 failed and was rolled back; schema remains at the previous version "
        "(OperationalError); restore from /config/triggarr.v9-backup if recovery is needed\n"
    )
    assert image_smoke._is_blocked_upgrade_failure(logs) is False


def test_is_blocked_upgrade_failure_rejects_rollback_and_table_split_across_lines() -> None:
    logs = "Migration v10 aborted, everything rolled back\nlater: table lifetime_stats_v10 is in the way"
    assert image_smoke._is_blocked_upgrade_failure(logs) is False


def test_stage_script_is_valid_python_and_names_the_obstacle() -> None:
    text = _STAGE_FIXTURE.read_text(encoding="utf-8")
    compile(text, "stage_v9_blocked_db.py", "exec")
    for required in ("lifetime_stats_v10", "journal_mode=WAL", "/config/triggarr.db"):
        assert required in text
    for forbidden in ("print(", "/Users/", "/home/", "TRIGGARR_"):
        assert forbidden not in text


def test_stage_script_stops_below_migration_ten_for_any_later_migration() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("stage_v9_blocked_db_under_test", _STAGE_FIXTURE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    migrations = {version: object() for version in range(1, 13)}
    module.trim_migrations(migrations)
    assert sorted(migrations) == list(range(1, 10))


def test_run_calls_failed_upgrade_backups_step(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)
    assert image_smoke._run("img", _id_file(tmp_path)) == 0
    assert "g" in calls


def test_run_runs_failed_upgrade_backups_after_state_recovery_and_before_log_hygiene(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)
    image_smoke._run("img", _id_file(tmp_path))
    assert calls.index("f") < calls.index("g") < calls.index("e")


def test_run_passes_the_log_store_to_failed_upgrade_backups(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    seen = _install_recorded_steps(monkeypatch, calls)
    image_smoke._run("img", _id_file(tmp_path))
    assert len(seen["g"]) == 3
    assert seen["g"][2] is seen["e"][1]


def test_run_returns_1_when_failed_upgrade_backups_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def fail(*args: Any) -> None:
        raise checks.SmokeCheckError("upgrade-backup-cap", "x")

    monkeypatch.setattr(image_smoke, "_step_g_failed_upgrade_backups", fail)
    assert image_smoke._run("img", _id_file(tmp_path)) == 1
    assert "e" not in calls


def test_main_returns_1_when_failed_upgrade_backups_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def fail(*args: Any) -> None:
        raise checks.SmokeCheckError("upgrade-backup-cap", "x")

    monkeypatch.setattr(image_smoke, "_step_g_failed_upgrade_backups", fail)
    argv = ["run", "--image", "img", "--expected-image-id-file", str(_id_file(tmp_path))]
    assert image_smoke.main(argv) == 1


@pytest.mark.parametrize(
    ("step_letter", "step_name", "reason"),
    [
        ("f", "_step_f_state_recovery", "state-recovery-crash"),
        ("g", "_step_g_failed_upgrade_backups", "upgrade-backup-cap"),
    ],
)
def test_run_returns_1_when_either_recovery_step_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, step_letter: str, step_name: str, reason: str
) -> None:
    calls: list[str] = []
    _install_recorded_steps(monkeypatch, calls)

    def fail(*args: Any) -> None:
        raise checks.SmokeCheckError(reason, "x")

    monkeypatch.setattr(image_smoke, step_name, fail)
    assert image_smoke._run("img", _id_file(tmp_path)) == 1


def test_step_g_removes_a_container_whose_start_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A start that creates the container but fails must still be force-removed before the volume (Codex F001)."""
    script = _install_step_g_stack(monkeypatch)
    failed: list[str] = []

    def start_fails_on_two(session: stack.HarnessSession, *, role: str, image: str, volume: str) -> str:
        script.start_calls.append({"role": role, "volume": volume})
        if role == "upgrade-attempt-2":
            failed.append(session.name(role))
            raise subprocess.CalledProcessError(125, ["docker", "run"], "", "created but failed to start")
        return session.name(role)

    monkeypatch.setattr(image_smoke.stack, "start_triggarr_unpublished", start_fails_on_two)
    with pytest.raises(subprocess.CalledProcessError):
        _run_step_g(script)

    forced = ["docker", "rm", "-f", failed[0]]
    volume_rm = ["docker", "volume", "rm", "-f", script.volumes[0]]
    assert forced in script.docker_calls
    assert script.docker_calls.index(forced) < script.docker_calls.index(volume_rm)


def test_state_rewrite_wait_covers_a_failed_first_search_cycle() -> None:
    """Step F's wait must outlast the first search cycle, which rewrites state.json (Greptile 4747168825).

    The fixture's *arr is unreachable on the default bridge, so the cycle aborts after its wanted-queue
    fetches fail. Each fetch is a GET with one retry after 2 s, each attempt bounded by request_timeout;
    allow both queues. If request_timeout or the fixture changes, this bound moves with it.
    """
    import tomllib

    from triggarr.models.config import GeneralConfig

    fixture = tomllib.loads(image_smoke._FIXTURE_PATH.read_text(encoding="utf-8"))
    timeout = fixture.get("general", {}).get("request_timeout", GeneralConfig().request_timeout)
    per_fetch = 2 * timeout + 2.0
    required = 2 * per_fetch
    assert required <= image_smoke._STATE_REWRITE_TIMEOUT
