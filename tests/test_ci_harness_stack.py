"""Unit tests for tests/harness/stack.py: pure argv builders and lifecycle helpers.

These tests never touch a real Docker daemon -- every function that executes a
docker command is exercised against a stubbed ``stack.run_docker`` (or a
monkeypatched docker-resolution hook), so this module stays in the fast
default `pytest tests/` collection. Plan 04's local proof against a real
image lives in Task 2's verification run, not here.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from tests.harness import stack
from tests.harness.checks import SmokeCheckError
from triggarr.models.config import Settings

_FIXTURE_PATH = Path(__file__).resolve().parent / "harness" / "fixtures" / "triggarr-ci.toml"


# ---------------------------------------------------------------------------
# triggarr_run_args
# ---------------------------------------------------------------------------


def test_triggarr_run_args_shape() -> None:
    args = stack.triggarr_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-app",
        volume="triggarr-ci-smoke-abc123-config",
        network="triggarr-ci-smoke-abc123-net",
        session_id="abc123",
    )
    assert args[:3] == ["docker", "run", "-d"]
    assert args[-1] == "triggarr:ci-test"
    assert "--label" in args
    assert f"{stack.SESSION_LABEL}=abc123" in args
    assert "--cap-drop" in args
    cap_drop_index = args.index("--cap-drop")
    assert args[cap_drop_index + 1] == "ALL"
    for cap in stack.CAP_ADD:
        cap_add_indices = [i for i, value in enumerate(args) if value == "--cap-add"]
        assert any(args[i + 1] == cap for i in cap_add_indices), f"missing --cap-add {cap}"
    assert "127.0.0.1::8484" in args
    assert "triggarr-ci-smoke-abc123-config:/config" in args
    assert "PUID=1000" in args
    assert "PGID=1000" in args


def test_triggarr_run_args_never_has_entrypoint_or_privileged() -> None:
    args = stack.triggarr_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-app",
        volume="triggarr-ci-smoke-abc123-config",
        network=None,
        session_id="abc123",
    )
    assert "--entrypoint" not in args
    assert "--privileged" not in args


def test_triggarr_run_args_never_mounts_a_filesystem_path() -> None:
    args = stack.triggarr_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-app",
        volume="triggarr-ci-smoke-abc123-config",
        network=None,
        session_id="abc123",
    )
    for index, value in enumerate(args):
        if value == "-v":
            source = args[index + 1].split(":", 1)[0]
            assert not source.startswith("/"), f"-v source looks like a filesystem path: {source}"


def test_triggarr_run_args_no_network_omits_network_flag() -> None:
    args = stack.triggarr_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-firstrun",
        volume="triggarr-ci-smoke-abc123-firstrun-config",
        network=None,
        session_id="abc123",
    )
    assert "--network" not in args


def test_triggarr_run_args_no_fixed_host_port() -> None:
    args = stack.triggarr_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-app",
        volume="v",
        network=None,
        session_id="abc123",
    )
    publish_values = [value for value in args if value.startswith("127.0.0.1:")]
    assert publish_values == ["127.0.0.1::8484"]


def test_triggarr_run_args_publish_port_false_omits_port_flag() -> None:
    kwargs: dict[str, Any] = {
        "image": "triggarr:ci-test",
        "name": "triggarr-ci-smoke-abc123-app",
        "volume": "v",
        "network": None,
        "session_id": "abc123",
    }
    default = stack.triggarr_run_args(**kwargs)
    unpublished = stack.triggarr_run_args(**kwargs, publish_port=False)
    assert "-p" not in unpublished
    assert not any("127.0.0.1::" in value for value in unpublished)
    port_index = default.index("-p")
    assert unpublished == default[:port_index] + default[port_index + 2 :]


def test_triggarr_run_args_default_still_publishes_port() -> None:
    kwargs: dict[str, Any] = {
        "image": "triggarr:ci-test",
        "name": "triggarr-ci-smoke-abc123-app",
        "volume": "v",
        "network": None,
        "session_id": "abc123",
    }
    assert stack.triggarr_run_args(**kwargs, publish_port=True) == stack.triggarr_run_args(**kwargs)


# ---------------------------------------------------------------------------
# volume_helper_run_args
# ---------------------------------------------------------------------------


def _helper_args(**overrides: Any) -> list[str]:
    kwargs: dict[str, Any] = {
        "image": "triggarr:ci-test",
        "name": "h",
        "volume": "vol",
        "session_id": "abc",
        "entrypoint": "python",
        "command": ["-c", "pass"],
        "read_only": False,
    }
    kwargs.update(overrides)
    return stack.volume_helper_run_args(**kwargs)


def test_volume_helper_run_args_shape() -> None:
    assert _helper_args() == [
        "docker",
        "run",
        "--rm",
        "--name",
        "h",
        "--label",
        "org.triggarr.ci.session=abc",
        "--user",
        "0",
        "--network",
        "none",
        "-v",
        "vol:/config",
        "--entrypoint",
        "python",
        "triggarr:ci-test",
        "-c",
        "pass",
    ]


def test_volume_helper_run_args_read_only_mount() -> None:
    args = _helper_args(read_only=True)
    assert args[args.index("-v") + 1] == "vol:/config:ro"


def test_volume_helper_run_args_never_privileged_and_only_named_volume() -> None:
    args = _helper_args()
    assert "--privileged" not in args
    assert "--cap-add" not in args
    assert args.count("-v") == 1
    mount = args[args.index("-v") + 1]
    assert not mount.startswith(("/", "."))


@pytest.mark.parametrize("entrypoint", ["sh", "bash"])
def test_volume_helper_run_args_rejects_unlisted_entrypoint(entrypoint: str) -> None:
    with pytest.raises(ValueError):
        _helper_args(entrypoint=entrypoint)


# ---------------------------------------------------------------------------
# stub_run_args
# ---------------------------------------------------------------------------


def test_stub_run_args_shape() -> None:
    args = stack.stub_run_args(
        image="triggarr:ci-test",
        name="triggarr-ci-smoke-abc123-stub",
        network="triggarr-ci-smoke-abc123-net",
        session_id="abc123",
        api_key="test-stub-key",
        stub_script_path="/host/path/arr_stub.py",
    )
    assert args[:3] == ["docker", "run", "-d"]
    assert "--entrypoint" in args
    entrypoint_index = args.index("--entrypoint")
    assert args[entrypoint_index + 1] == "python"
    assert "--network-alias" in args
    alias_index = args.index("--network-alias")
    assert args[alias_index + 1] == stack.STUB_ALIAS
    assert "/host/path/arr_stub.py:/stub/arr_stub.py:ro" in args
    assert "STUB_API_KEY=test-stub-key" in args
    assert f"{stack.SESSION_LABEL}=abc123" in args
    assert "127.0.0.1::9696" in args
    assert "triggarr-ci-smoke-abc123-net" in args


def test_stub_run_args_uses_the_given_image() -> None:
    args = stack.stub_run_args(
        image="triggarr:ci-test",
        name="n",
        network="net",
        session_id="abc123",
        api_key="k",
        stub_script_path="/x/arr_stub.py",
    )
    assert "triggarr:ci-test" in args


# ---------------------------------------------------------------------------
# HarnessSession / new_session
# ---------------------------------------------------------------------------


def test_new_session_ids_are_disjoint() -> None:
    first = stack.new_session("smoke")
    second = stack.new_session("smoke")
    assert first.session_id != second.session_id
    assert first.name("app") != second.name("app")


def test_session_name_format() -> None:
    session = stack.new_session("smoke")
    session.session_id = "deadbeef0000"
    assert session.name("app") == f"{stack.NAME_PREFIX}-smoke-deadbeef0000-app"


def test_session_record_and_teardown_removes_only_its_own_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)

    session = stack.new_session("smoke")
    session.record("container", session.name("app"))
    session.record("volume", session.name("config"))
    session.record("network", session.name("net"))

    # A foreign resource this session never created -- teardown must never reference it.
    foreign_name = "triggarr-ci-smoke-deadbeefcafe-app"

    session.teardown()

    all_args = [arg for call in issued for arg in call]
    assert foreign_name not in all_args
    for call in issued:
        joined = " ".join(call)
        assert "--filter" not in joined
        assert "*" not in joined

    # Reverse-creation order: network, volume, container (network recorded last, removed first).
    kinds_in_order = []
    for call in issued:
        if "rm" in call and "volume" in call:
            kinds_in_order.append("volume")
        elif "rm" in call and "network" in call:
            kinds_in_order.append("network")
        elif "rm" in call:
            kinds_in_order.append("container")
    assert kinds_in_order == ["network", "volume", "container"]


def test_teardown_ignores_already_removed_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="Error: No such container: x")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)

    session = stack.new_session("smoke")
    session.record("container", session.name("app"))
    session.teardown()  # Must not raise.


# ---------------------------------------------------------------------------
# create_network / create_volume
# ---------------------------------------------------------------------------


def test_create_network_includes_session_label_and_records_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")

    name = stack.create_network(session, "net")

    assert name == session.name("net")
    assert any(f"{stack.SESSION_LABEL}={session.session_id}" in call for call in issued)
    assert ("network", name) in session.created


def test_create_volume_includes_session_label_and_records_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")

    name = stack.create_volume(session, "config")

    assert name == session.name("config")
    assert any(f"{stack.SESSION_LABEL}={session.session_id}" in call for call in issued)
    assert ("volume", name) in session.created


def test_create_network_does_not_record_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        raise subprocess.CalledProcessError(1, args, "", "boom")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")

    with pytest.raises(subprocess.CalledProcessError):
        stack.create_network(session, "net")
    assert session.created == []


# ---------------------------------------------------------------------------
# published_port
# ---------------------------------------------------------------------------


def test_published_port_parses_docker_port_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="0.0.0.0:54321\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    assert stack.published_port("some-name", 8484) == 54321


def test_published_port_handles_loopback_host(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="127.0.0.1:49999\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    assert stack.published_port("some-name", 9696) == 49999


# ---------------------------------------------------------------------------
# seed_volume
# ---------------------------------------------------------------------------


def test_seed_volume_creates_copies_and_removes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")
    config_file = tmp_path / "triggarr-ci.toml"
    config_file.write_text("[general]\n")

    stack.seed_volume(
        session,
        "config-seed",
        image="triggarr:ci-test",
        volume=session.name("config"),
        config_file=config_file,
    )

    flattened = [" ".join(call) for call in issued]
    assert any("container create" in call for call in flattened)
    assert any(call.startswith("docker cp ") for call in flattened)
    assert any("docker rm " in call for call in flattened)
    # Every issued argv is a plain list of strings -- never a shell string.
    for call in issued:
        assert isinstance(call, list)
        assert all(isinstance(part, str) for part in call)
    assert ("container", session.name("config-seed")) in session.created


def _recording_docker(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    return issued


def test_seed_volume_dest_name_targets_named_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    issued = _recording_docker(monkeypatch)
    session = stack.new_session("smoke")
    injected = tmp_path / "state.json"
    injected.write_text("[]")

    stack.seed_volume(
        session,
        "inject",
        image="triggarr:ci-test",
        volume=session.name("v"),
        config_file=injected,
        dest_name="state.json",
    )

    assert ["docker", "cp", str(injected), f"{session.name('inject')}:/config/state.json"] in issued


def test_seed_volume_default_dest_is_triggarr_toml(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    issued = _recording_docker(monkeypatch)
    session = stack.new_session("smoke")
    config_file = tmp_path / "c.toml"
    config_file.write_text("")

    stack.seed_volume(session, "seed", image="triggarr:ci-test", volume=session.name("v"), config_file=config_file)

    cp_calls = [call for call in issued if call[:2] == ["docker", "cp"]]
    assert len(cp_calls) == 1
    assert cp_calls[0][-1].endswith(":/config/triggarr.toml")


@pytest.mark.parametrize("bad_name", ["../x", "a/b", "", ".hidden", "a b"])
def test_seed_volume_rejects_path_like_dest_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bad_name: str
) -> None:
    issued = _recording_docker(monkeypatch)
    session = stack.new_session("smoke")
    config_file = tmp_path / "c"
    config_file.write_text("")

    with pytest.raises(ValueError):
        stack.seed_volume(
            session,
            "seed",
            image="triggarr:ci-test",
            volume=session.name("v"),
            config_file=config_file,
            dest_name=bad_name,
        )
    assert issued == []


# ---------------------------------------------------------------------------
# start_stub / start_triggarr
# ---------------------------------------------------------------------------


def test_start_triggarr_records_container_and_returns_port(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        if args[:2] == ["docker", "port"]:
            return subprocess.CompletedProcess(args, 0, stdout="0.0.0.0:40000\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")

    name, port = stack.start_triggarr(
        session, role="app", image="triggarr:ci-test", volume=session.name("config"), network=None
    )

    assert name == session.name("app")
    assert port == 40000
    assert ("container", name) in session.created


def test_start_triggarr_unpublished_records_and_never_reads_port(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _recording_docker(monkeypatch)
    session = stack.new_session("smoke")

    name = stack.start_triggarr_unpublished(session, role="attempt", image="triggarr:ci-test", volume=session.name("v"))

    assert name == session.name("attempt")
    assert ("container", name) in session.created
    assert all(call[1] != "port" for call in issued)
    run_calls = [call for call in issued if call[:2] == ["docker", "run"]]
    assert len(run_calls) == 1
    assert "-p" not in run_calls[0]
    assert "--network" not in run_calls[0]


def test_start_stub_records_container_and_returns_port(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        if args[:2] == ["docker", "port"]:
            return subprocess.CompletedProcess(args, 0, stdout="0.0.0.0:41000\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")

    name, port = stack.start_stub(
        session,
        role="stub",
        image="triggarr:ci-test",
        network=session.name("net"),
        api_key=stack.STUB_API_KEY,
        stub_script_path="/x/arr_stub.py",
    )

    assert name == session.name("stub")
    assert port == 41000
    assert ("container", name) in session.created


# ---------------------------------------------------------------------------
# assert_image_identity
# ---------------------------------------------------------------------------


def test_assert_image_identity_passes_on_match(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="sha256:abc123\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    stack.assert_image_identity("triggarr:ci-test", "sha256:abc123")  # Does not raise.


def test_assert_image_identity_fails_on_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="sha256:different\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.assert_image_identity("triggarr:ci-test", "sha256:abc123")
    assert excinfo.value.reason == "image-identity"


# ---------------------------------------------------------------------------
# wait_for_http_health / wait_for_docker_health / wait_for_exit
# ---------------------------------------------------------------------------


def test_wait_for_http_health_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    def always_fail(base: str) -> None:
        raise stack.checks.SmokeCheckError("health", "not ready")

    monkeypatch.setattr(stack.checks, "check_health", always_fail)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    with pytest.raises(stack.SmokeCheckError):
        stack.wait_for_http_health("http://127.0.0.1:1", 0.05)


def test_wait_for_http_health_retries_past_a_connection_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    """A transient connection-refused/reset OSError (e.g. mid-restart) is retried, not raised."""
    calls = {"count": 0}

    def refused_then_ok(base: str) -> None:
        calls["count"] += 1
        if calls["count"] < 2:
            raise ConnectionResetError("Connection reset by peer")

    monkeypatch.setattr(stack.checks, "check_health", refused_then_ok)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    stack.wait_for_http_health("http://127.0.0.1:1", 5.0)  # Does not raise.
    assert calls["count"] >= 2


def test_wait_for_http_health_times_out_on_repeated_connection_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    def always_refused(base: str) -> None:
        raise ConnectionResetError("Connection reset by peer")

    monkeypatch.setattr(stack.checks, "check_health", always_refused)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.wait_for_http_health("http://127.0.0.1:1", 0.05)
    assert excinfo.value.reason == "health-timeout"


def test_wait_for_http_health_succeeds_once_check_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def flaky_then_ok(base: str) -> None:
        calls["count"] += 1
        if calls["count"] < 2:
            raise stack.checks.SmokeCheckError("health", "not ready")

    monkeypatch.setattr(stack.checks, "check_health", flaky_then_ok)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    stack.wait_for_http_health("http://127.0.0.1:1", 5.0)  # Does not raise.
    assert calls["count"] >= 2


def test_wait_for_docker_health_reports_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="unhealthy\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.wait_for_docker_health("app", 1.0)
    assert excinfo.value.reason == "docker-health"


def test_wait_for_docker_health_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="healthy\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    stack.wait_for_docker_health("app", 1.0)  # Does not raise.


def test_wait_for_exit_returns_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        if "{{.State.Running}}" in args:
            return subprocess.CompletedProcess(args, 0, stdout="false\n", stderr="")
        if "{{.State.ExitCode}}" in args:
            return subprocess.CompletedProcess(args, 0, stdout="1\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    assert stack.wait_for_exit("firstrun", 1.0) == 1


def test_wait_for_exit_times_out_while_running(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="true\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    with pytest.raises(stack.SmokeCheckError):
        stack.wait_for_exit("firstrun", 0.05)


# ---------------------------------------------------------------------------
# wait_for_health_or_exit
# ---------------------------------------------------------------------------


def _inspect_docker(monkeypatch: pytest.MonkeyPatch, *, running: str, exit_code: str = "0") -> list[list[str]]:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        if "{{.State.Running}}" in args:
            return subprocess.CompletedProcess(args, 0, stdout=f"{running}\n", stderr="")
        if "{{.State.ExitCode}}" in args:
            return subprocess.CompletedProcess(args, 0, stdout=f"{exit_code}\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    return issued


def test_wait_for_health_or_exit_returns_when_healthy(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _inspect_docker(monkeypatch, running="true")
    monkeypatch.setattr(stack.checks, "check_health", lambda base: None)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    assert stack.wait_for_health_or_exit("app", "http://127.0.0.1:1", 5.0) is None
    assert issued == []


def test_wait_for_health_or_exit_raises_container_exited_with_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    _inspect_docker(monkeypatch, running="false", exit_code="3")
    sleeps: list[float] = []

    def always_refused(base: str) -> None:
        raise OSError("refused")

    monkeypatch.setattr(stack.checks, "check_health", always_refused)
    monkeypatch.setattr(stack.time, "sleep", sleeps.append)

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.wait_for_health_or_exit("app", "http://127.0.0.1:1", 5.0)
    assert excinfo.value.reason == "container-exited"
    assert "3" in excinfo.value.detail
    assert len(sleeps) <= 1


def test_wait_for_health_or_exit_keeps_polling_while_running(monkeypatch: pytest.MonkeyPatch) -> None:
    _inspect_docker(monkeypatch, running="true")
    calls = {"count": 0}

    def fail_twice(base: str) -> None:
        calls["count"] += 1
        if calls["count"] < 3:
            raise stack.checks.SmokeCheckError("health", "not ready")

    monkeypatch.setattr(stack.checks, "check_health", fail_twice)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    stack.wait_for_health_or_exit("app", "http://127.0.0.1:1", 5.0)
    assert calls["count"] == 3


def test_wait_for_health_or_exit_times_out_while_running(monkeypatch: pytest.MonkeyPatch) -> None:
    _inspect_docker(monkeypatch, running="true")

    def always_fail(base: str) -> None:
        raise stack.checks.SmokeCheckError("health", "not ready")

    monkeypatch.setattr(stack.checks, "check_health", always_fail)
    monkeypatch.setattr(stack.time, "sleep", lambda _seconds: None)

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.wait_for_health_or_exit("app", "http://127.0.0.1:1", 0.05)
    assert excinfo.value.reason == "health-timeout"


# ---------------------------------------------------------------------------
# volume helper runtime: run_volume_helper / list_volume_files / sha256_volume_file
# ---------------------------------------------------------------------------

_DIGEST = "ab" * 32


def _helper_docker(
    monkeypatch: pytest.MonkeyPatch, *, stdout: str = "", returncode: int = 0, raises: Exception | None = None
) -> list[list[str]]:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        if raises is not None:
            raise raises
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr="secret-stderr-text")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    return issued


def test_run_volume_helper_records_container_and_returns_result(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _helper_docker(monkeypatch, stdout="ok\n")
    session = stack.new_session("smoke")

    result = stack.run_volume_helper(
        session,
        "reader",
        image="triggarr:ci-test",
        volume="vol",
        entrypoint="ls",
        command=["-1A", "/config"],
        read_only=True,
    )

    assert result.stdout == "ok\n"
    assert issued == [
        stack.volume_helper_run_args(
            image="triggarr:ci-test",
            name=session.name("reader"),
            volume="vol",
            session_id=session.session_id,
            entrypoint="ls",
            command=["-1A", "/config"],
            read_only=True,
        )
    ]
    assert ("container", session.name("reader")) in session.created


def test_run_volume_helper_records_container_even_when_the_run_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    _helper_docker(monkeypatch, raises=subprocess.TimeoutExpired(["docker"], 1.0))
    session = stack.new_session("smoke")

    with pytest.raises(subprocess.TimeoutExpired):
        stack.run_volume_helper(
            session, "hung", image="triggarr:ci-test", volume="vol", entrypoint="python", command=["-c", "pass"]
        )
    assert ("container", session.name("hung")) in session.created


def test_run_volume_helper_does_not_raise_on_nonzero_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    _helper_docker(monkeypatch, returncode=1)
    session = stack.new_session("smoke")

    result = stack.run_volume_helper(
        session, "r", image="triggarr:ci-test", volume="vol", entrypoint="ls", command=["/config"]
    )
    assert result.returncode == 1


def test_list_volume_files_returns_sorted_names(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _helper_docker(monkeypatch, stdout="triggarr.toml\ntriggarr.db\n\n")
    session = stack.new_session("smoke")

    names = stack.list_volume_files(session, "ls1", image="triggarr:ci-test", volume="vol")

    assert names == ["triggarr.db", "triggarr.toml"]
    argv = issued[0]
    assert argv[argv.index("--entrypoint") + 1] == "ls"
    assert argv[-2:] == ["-1A", "/config"]
    assert argv[argv.index("-v") + 1] == "vol:/config:ro"


def test_list_volume_files_raises_on_helper_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    _helper_docker(monkeypatch, returncode=2)
    session = stack.new_session("smoke")

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.list_volume_files(session, "ls1", image="triggarr:ci-test", volume="vol")
    assert excinfo.value.reason == "volume-read"


def test_sha256_volume_file_parses_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _helper_docker(monkeypatch, stdout=f"{_DIGEST}  /config/triggarr.db\n")
    session = stack.new_session("smoke")

    digest = stack.sha256_volume_file(session, "h1", image="triggarr:ci-test", volume="vol", file_name="triggarr.db")

    assert digest == _DIGEST
    argv = issued[0]
    assert argv[argv.index("--entrypoint") + 1] == "sha256sum"
    assert argv[-1] == "/config/triggarr.db"
    assert argv[argv.index("-v") + 1] == "vol:/config:ro"


def test_sha256_volume_file_raises_when_file_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _helper_docker(monkeypatch, stdout="leaked-stdout", returncode=1)
    session = stack.new_session("smoke")

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.sha256_volume_file(session, "h1", image="triggarr:ci-test", volume="vol", file_name="triggarr.db")
    assert excinfo.value.reason == "volume-read"
    assert "triggarr.db" in excinfo.value.detail
    assert "leaked-stdout" not in excinfo.value.detail
    assert "secret-stderr-text" not in excinfo.value.detail


def test_sha256_volume_file_rejects_malformed_output(monkeypatch: pytest.MonkeyPatch) -> None:
    _helper_docker(monkeypatch, stdout="not-a-hash  /config/x\n")
    session = stack.new_session("smoke")

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.sha256_volume_file(session, "h1", image="triggarr:ci-test", volume="vol", file_name="x")
    assert excinfo.value.reason == "volume-read"


def test_sha256_volume_file_rejects_path_like_name(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _helper_docker(monkeypatch)
    session = stack.new_session("smoke")

    with pytest.raises(ValueError):
        stack.sha256_volume_file(session, "h1", image="triggarr:ci-test", volume="vol", file_name="../etc/passwd")
    assert issued == []


# ---------------------------------------------------------------------------
# exec_in / container_logs / stop_and_remove
# ---------------------------------------------------------------------------


def test_exec_in_builds_argv_with_user(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    stack.exec_in("app", ["rm", "/app/triggarr/static/css/output.css"], user="0")

    assert issued[0] == ["docker", "exec", "--user", "0", "app", "rm", "/app/triggarr/static/css/output.css"]


def test_exec_in_no_user_omits_user_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    stack.exec_in("app", ["cat", "/config/triggarr.toml"])

    assert issued[0] == ["docker", "exec", "app", "cat", "/config/triggarr.toml"]
    assert "--user" not in issued[0]


def test_container_logs_combines_stdout_and_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout="out-line\n", stderr="err-line\n")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    logs = stack.container_logs("app")
    assert "out-line" in logs
    assert "err-line" in logs


def test_stop_and_remove_issues_stop_then_rm(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    stack.stop_and_remove("app")

    assert issued[0] == ["docker", "stop", "--time", "90", "app"]
    assert issued[1] == ["docker", "rm", "app"]


# ---------------------------------------------------------------------------
# run_docker / docker resolution
# ---------------------------------------------------------------------------


def test_run_docker_raises_docker_missing_when_not_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stack, "_DOCKER_BIN", None)
    monkeypatch.setattr(stack.shutil, "which", lambda _name: None)

    with pytest.raises(stack.SmokeCheckError) as excinfo:
        stack.run_docker(["docker", "ps"])
    assert excinfo.value.reason == "docker-missing"


def test_run_docker_raises_called_process_error_on_nonzero_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stack, "_DOCKER_BIN", "/usr/bin/docker")

    def fake_subprocess_run(args: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="boom")

    monkeypatch.setattr(stack.subprocess, "run", fake_subprocess_run)

    with pytest.raises(subprocess.CalledProcessError):
        stack.run_docker(["docker", "ps"])


def test_run_docker_check_false_does_not_raise_on_nonzero_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stack, "_DOCKER_BIN", "/usr/bin/docker")

    def fake_subprocess_run(args: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="boom")

    monkeypatch.setattr(stack.subprocess, "run", fake_subprocess_run)

    result = stack.run_docker(["docker", "ps"], check=False)
    assert result.returncode == 1


def test_no_shell_true_anywhere_in_stack_module() -> None:
    source = Path(stack.__file__).read_text(encoding="utf-8")
    assert "shell=True" not in source


# ---------------------------------------------------------------------------
# Fixture: parses and validates as Settings, setup still required
# ---------------------------------------------------------------------------


def test_fixture_parses_as_toml_and_validates_as_settings() -> None:
    data = tomllib.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    try:
        settings = Settings.model_validate(data)
    except ValidationError as exc:
        pytest.fail(f"fixture does not validate as Settings: {exc}")

    assert list(settings.radarr.keys()) == ["ci-stub"]
    instance = settings.radarr["ci-stub"]
    assert instance.enabled is True
    assert instance.url == "http://arr-stub:9696"
    assert instance.api_key.get_secret_value() != ""
    assert settings.auth.needs_setup is True
    assert settings.sonarr == {}
    assert settings.lidarr == {}


@pytest.mark.parametrize("helper", ["start_triggarr", "start_triggarr_unpublished", "start_stub"])
def test_start_helpers_record_the_container_before_a_failed_run(monkeypatch: pytest.MonkeyPatch, helper: str) -> None:
    """A `docker run` that creates the container and then fails to start it must still leave the name recorded,
    so session teardown removes it (Phase 92 Codex F001 / BM IN-01)."""

    def fake_run_docker(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        if args[:2] == ["docker", "run"]:
            raise subprocess.CalledProcessError(125, args, "", "container created but failed to start")
        return subprocess.CompletedProcess(args, 0, stdout="0.0.0.0:40000\n", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake_run_docker)
    session = stack.new_session("smoke")
    calls = {
        "start_triggarr": lambda: stack.start_triggarr(
            session, role="app", image="img", volume=session.name("v"), network=None
        ),
        "start_triggarr_unpublished": lambda: stack.start_triggarr_unpublished(
            session, role="app", image="img", volume=session.name("v")
        ),
        "start_stub": lambda: stack.start_stub(
            session,
            role="app",
            image="img",
            network=session.name("net"),
            api_key=stack.STUB_API_KEY,
            stub_script_path="/x/arr_stub.py",
        ),
    }

    with pytest.raises(subprocess.CalledProcessError):
        calls[helper]()

    assert ("container", session.name("app")) in session.created


# ---------------------------------------------------------------------------
# extra_env / network_alias, proxy and client builders, addressing
# ---------------------------------------------------------------------------

_DIGEST_IMAGE = "nginx@sha256:" + "a" * 64


def _base_triggarr_kwargs() -> dict[str, Any]:
    return {
        "image": "triggarr:ci-test",
        "name": "triggarr-ci-smoke-abc123-app",
        "volume": "triggarr-ci-smoke-abc123-config",
        "network": "n",
        "session_id": "abc123",
    }


def test_triggarr_run_args_defaults_are_unchanged_by_new_options() -> None:
    kwargs = _base_triggarr_kwargs()
    assert stack.triggarr_run_args(**kwargs) == stack.triggarr_run_args(**kwargs, extra_env=None, network_alias=None)
    args = stack.triggarr_run_args(**kwargs)
    assert "--network-alias" not in args
    assert [args[i + 1] for i, v in enumerate(args) if v == "-e"] == ["PUID=1000", "PGID=1000"]


def test_triggarr_run_args_extra_env_sorted_and_before_image() -> None:
    args = stack.triggarr_run_args(
        **_base_triggarr_kwargs(),
        extra_env={"TRUSTED_PROXY_IPS": "10.213.7.250", "ROOT_PATH": "/triggarr"},
    )
    assert args[-1] == "triggarr:ci-test"
    root = args.index("ROOT_PATH=/triggarr")
    trusted = args.index("TRUSTED_PROXY_IPS=10.213.7.250")
    assert args[root - 1] == "-e"
    assert args[trusted - 1] == "-e"
    assert root < trusted < len(args) - 1


def test_triggarr_run_args_network_alias_follows_network_flag() -> None:
    args = stack.triggarr_run_args(**_base_triggarr_kwargs(), network_alias="triggarr")
    i = args.index("--network")
    assert args[i : i + 4] == ["--network", "n", "--network-alias", "triggarr"]


def test_triggarr_run_args_alias_without_network_raises() -> None:
    kwargs = _base_triggarr_kwargs() | {"network": None}
    with pytest.raises(ValueError):
        stack.triggarr_run_args(**kwargs, network_alias="triggarr")


@pytest.mark.parametrize(
    "env",
    [{"PUID": "0"}, {"PGID": "0"}, {"trusted": "x"}, {"TRUSTED_PROXY_IPS": "*"}, {"X": "a\nb"}, {"X": "a\x00b"}],
)
def test_triggarr_run_args_rejects_bad_env(env: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        stack.triggarr_run_args(**_base_triggarr_kwargs(), extra_env=env)


def test_triggarr_run_args_new_options_keep_safety_properties() -> None:
    args = stack.triggarr_run_args(
        **_base_triggarr_kwargs(), extra_env={"TRUSTED_PROXY_IPS": "10.0.0.5"}, network_alias="triggarr"
    )
    assert "--entrypoint" not in args
    assert "--privileged" not in args
    mounts = [args[i + 1] for i, v in enumerate(args) if v == "-v"]
    assert mounts == ["triggarr-ci-smoke-abc123-config:/config"]


def _proxy_kwargs() -> dict[str, Any]:
    return {
        "image": _DIGEST_IMAGE,
        "name": "p",
        "network": "n",
        "session_id": "abc123",
        "mounts": [(Path("/abs/nginx.conf"), "/etc/nginx/nginx.conf")],
        "container_ports": [443, 80],
    }


def test_proxy_run_args_shape() -> None:
    args = stack.proxy_run_args(**_proxy_kwargs())
    assert args[:3] == ["docker", "run", "-d"]
    assert args[-1] == _DIGEST_IMAGE
    assert f"{stack.SESSION_LABEL}=abc123" in args
    assert "/abs/nginx.conf:/etc/nginx/nginx.conf:ro" in args
    assert "127.0.0.1::443" in args
    assert "127.0.0.1::80" in args
    i = args.index("--network-alias")
    assert args[i + 1] == "proxy"
    assert "--ip" not in args
    for flag in ("--privileged", "--entrypoint", "--cap-add"):
        assert flag not in args


def test_proxy_run_args_ip_and_command() -> None:
    args = stack.proxy_run_args(**_proxy_kwargs(), ip="10.213.7.250", command=["caddy", "run"])
    i = args.index("--ip")
    assert args[i + 1] == "10.213.7.250"
    assert args[-3:] == [_DIGEST_IMAGE, "caddy", "run"]


@pytest.mark.parametrize("image", ["nginx:1-alpine", "nginx@sha256:abc", "nginx@sha256:" + "A" * 64, "nginx"])
def test_proxy_run_args_rejects_unpinned_image(image: str) -> None:
    with pytest.raises(ValueError):
        stack.proxy_run_args(**(_proxy_kwargs() | {"image": image}))


def test_proxy_run_args_rejects_relative_paths_ports_and_ip() -> None:
    with pytest.raises(ValueError):
        stack.proxy_run_args(**(_proxy_kwargs() | {"mounts": [(Path("rel/x.conf"), "/etc/x")]}))
    with pytest.raises(ValueError):
        stack.proxy_run_args(**(_proxy_kwargs() | {"mounts": [(Path("/abs/x.conf"), "etc/x")]}))
    with pytest.raises(ValueError):
        stack.proxy_run_args(**(_proxy_kwargs() | {"container_ports": [0]}))
    with pytest.raises(ValueError):
        stack.proxy_run_args(**_proxy_kwargs(), ip="not-an-ip")


def test_client_run_args_foreground() -> None:
    args = stack.client_run_args(
        image="img",
        name="c",
        network="n",
        session_id="abc123",
        script_path="/abs/net_client.py",
        script_args=["--url", "u"],
    )
    assert "--rm" in args
    assert "-d" not in args
    assert "-p" not in args
    i = args.index("--entrypoint")
    assert args[i + 1] == "python"
    assert "/abs/net_client.py:/client/net_client.py:ro" in args
    assert args[-4:] == ["img", "/client/net_client.py", "--url", "u"]
    assert "--ip" not in args


def test_client_run_args_detached_with_ip() -> None:
    args = stack.client_run_args(
        image="img",
        name="c",
        network="n",
        session_id="abc123",
        script_path="/abs/net_client.py",
        script_args=[],
        ip="10.213.7.9",
        detach=True,
    )
    assert "-d" in args
    assert "--rm" not in args
    assert args[args.index("--ip") + 1] == "10.213.7.9"


def _raising_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        raise subprocess.CalledProcessError(125, args, "", "boom")

    monkeypatch.setattr(stack, "run_docker", fake)


def test_start_proxy_records_before_run(monkeypatch: pytest.MonkeyPatch) -> None:
    _raising_docker(monkeypatch)
    session = stack.new_session("compat")
    with pytest.raises(subprocess.CalledProcessError):
        stack.start_proxy(
            session,
            role="proxy",
            image=_DIGEST_IMAGE,
            network="n",
            mounts=[(Path("/abs/x"), "/x")],
            container_ports=[80],
        )
    assert ("container", session.name("proxy")) in session.created


def test_start_proxy_returns_name_and_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        if args[:2] == ["docker", "port"]:
            host = {"443/tcp": "42443", "80/tcp": "42080"}[args[3]]
            return subprocess.CompletedProcess(args, 0, stdout=f"127.0.0.1:{host}\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake)
    session = stack.new_session("compat")
    name, ports = stack.start_proxy(
        session, role="proxy", image=_DIGEST_IMAGE, network="n", mounts=[], container_ports=[443, 80]
    )
    assert name == session.name("proxy")
    assert ports == {443: 42443, 80: 42080}


def test_run_client_and_start_client_record_before_run(monkeypatch: pytest.MonkeyPatch) -> None:
    _raising_docker(monkeypatch)
    session = stack.new_session("compat")
    with pytest.raises(subprocess.CalledProcessError):
        stack.run_client(session, role="c1", image="img", network="n", script_args=["--url", "u"])
    with pytest.raises(subprocess.CalledProcessError):
        stack.start_client(session, role="c2", image="img", network="n", script_args=["--url", "u"])
    assert ("container", session.name("c1")) in session.created
    assert ("container", session.name("c2")) in session.created


def test_run_client_returns_stdout_and_start_client_returns_name(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        return subprocess.CompletedProcess(args, 0, stdout='{"statuses": {}}\n', stderr="")

    monkeypatch.setattr(stack, "run_docker", fake)
    session = stack.new_session("compat")
    assert stack.run_client(session, role="c1", image="img", network="n", script_args=[]) == '{"statuses": {}}\n'
    assert stack.start_client(session, role="c2", image="img", network="n", script_args=[]) == session.name("c2")


def _stdout_docker(monkeypatch: pytest.MonkeyPatch, out: str) -> list[list[str]]:
    issued: list[list[str]] = []

    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    monkeypatch.setattr(stack, "run_docker", fake)
    return issued


def test_container_ip_parses_and_uses_single_field_format(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _stdout_docker(monkeypatch, "10.213.7.250\n")
    assert stack.container_ip("c", "net1") == "10.213.7.250"
    call = issued[0]
    assert call[:2] == ["docker", "inspect"]
    fmt = call[call.index("--format") + 1]
    assert "IPAddress" in fmt and "net1" in fmt


@pytest.mark.parametrize("out", ["", "not-an-ip\n", "{...}"])
def test_container_ip_rejects_bad_output(monkeypatch: pytest.MonkeyPatch, out: str) -> None:
    _stdout_docker(monkeypatch, out)
    with pytest.raises(ValueError):
        stack.container_ip("c", "net1")


def test_network_subnet_parses_and_rejects(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _stdout_docker(monkeypatch, "10.213.7.0/24\n")
    assert stack.network_subnet("net1") == "10.213.7.0/24"
    assert issued[0][:3] == ["docker", "network", "inspect"]
    _stdout_docker(monkeypatch, "garbage")
    with pytest.raises(ValueError):
        stack.network_subnet("net1")


def test_create_network_subnet_option(monkeypatch: pytest.MonkeyPatch) -> None:
    issued = _stdout_docker(monkeypatch, "")
    session = stack.new_session("compat")
    stack.create_network(session, "net", subnet="10.213.7.0/24")
    assert issued[0][issued[0].index("--subnet") + 1] == "10.213.7.0/24"


def test_create_network_with_free_subnet_skips_overlap(monkeypatch: pytest.MonkeyPatch) -> None:
    issued: list[list[str]] = []

    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        issued.append(args)
        if len(issued) == 1:
            raise subprocess.CalledProcessError(1, args, "", "Error: Pool overlaps with other one")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(stack, "run_docker", fake)
    session = stack.new_session("compat")
    name, subnet = stack.create_network_with_free_subnet(session, "net")
    assert name == session.name("net")
    assert subnet == issued[1][issued[1].index("--subnet") + 1]
    assert subnet != issued[0][issued[0].index("--subnet") + 1]
    assert session.created == [("network", name)]


def test_create_network_with_free_subnet_exhausts(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(args: list[str], *, check: bool = True, timeout: float | None = None) -> Any:
        raise subprocess.CalledProcessError(1, args, "", "Pool overlaps")

    monkeypatch.setattr(stack, "run_docker", fake)
    session = stack.new_session("compat")
    with pytest.raises(SmokeCheckError):
        stack.create_network_with_free_subnet(session, "net")
    assert session.created == []
