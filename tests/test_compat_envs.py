"""The compatibility environment lifecycle, proven with a recording stand-in for Docker."""

from __future__ import annotations

import dataclasses
import itertools
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.compat import envs, proxies
from tests.e2e.conftest import Credentials, SensitiveRegistry
from tests.harness import stack


class FakeSession:
    def name(self, role: str) -> str:
        return f"fake-{role}"


class FakeDocker:
    """Records what ``envs`` asks of ``tests.harness.stack`` and hands out distinct names, subnets and ports."""

    def __init__(self) -> None:
        self.counter = itertools.count(1)
        self.removed: list[str] = []
        self.app_starts: list[dict[str, Any]] = []
        self.proxy_starts: list[dict[str, Any]] = []
        self.stub_starts: list[dict[str, Any]] = []
        self.client_runs: list[dict[str, Any]] = []
        self.networks: list[tuple[str, str]] = []
        self.fail_proxy_start = False

    def create_network(self, session: Any, role: str) -> tuple[str, str]:
        n = next(self.counter)
        entry = (f"net-{n}", f"10.213.{n}.0/24")
        self.networks.append(entry)
        return entry

    def create_volume(self, session: Any, role: str) -> str:
        return session.name(role)

    def seed_volume(self, *args: Any, **kwargs: Any) -> None:
        return None

    def start_stub(self, session: Any, **kwargs: Any) -> tuple[str, int]:
        self.stub_starts.append(kwargs)
        return session.name(kwargs["role"]), 41000 + len(self.stub_starts)

    def start_triggarr(self, session: Any, **kwargs: Any) -> tuple[str, int]:
        self.app_starts.append(kwargs)
        return session.name(kwargs["role"]), 42000 + len(self.app_starts)

    def start_proxy(self, session: Any, **kwargs: Any) -> tuple[str, dict[int, int]]:
        self.proxy_starts.append(kwargs)
        if self.fail_proxy_start:
            raise subprocess.CalledProcessError(1, ["docker", "run"], "", "boom")
        return session.name(kwargs["role"]), {443: 43000 + len(self.proxy_starts)}

    def run_client(self, session: Any, **kwargs: Any) -> str:
        self.client_runs.append(kwargs)
        return json.dumps({"statuses": {"401": 1}, "errors": 0, "elapsed": 0.1}) + "\n"

    def run_docker(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert args[0] == "docker"
        self.removed.append(args[-1])
        return subprocess.CompletedProcess(args, 0, "", "")


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeDocker:
    docker = FakeDocker()
    monkeypatch.setattr(stack, "create_network_with_free_subnet", docker.create_network)
    monkeypatch.setattr(stack, "create_volume", docker.create_volume)
    monkeypatch.setattr(stack, "seed_volume", docker.seed_volume)
    monkeypatch.setattr(stack, "start_stub", docker.start_stub)
    monkeypatch.setattr(stack, "start_triggarr", docker.start_triggarr)
    monkeypatch.setattr(stack, "start_proxy", docker.start_proxy)
    monkeypatch.setattr(stack, "run_client", docker.run_client)
    monkeypatch.setattr(stack, "run_docker", docker.run_docker)
    monkeypatch.setattr(stack, "wait_for_http_health", lambda *a, **k: None)
    monkeypatch.setattr(envs, "wait_for_stub", lambda *a, **k: None)
    monkeypatch.setattr(envs, "wait_for_proxy", lambda *a, **k: None)
    monkeypatch.setattr(envs.checks, "complete_setup", lambda *a, **k: "cookie-value")
    config_dir = tmp_path / "reverse-proxy"
    config_dir.mkdir()
    for layout in proxies.ROW_LAYOUT.values():
        for file_name, _ in layout.files:
            (config_dir / file_name).write_text("# example\n")
    monkeypatch.setattr(proxies, "CONFIG_DIR", config_dir)
    yield docker
    assert envs.live_environments() == ()


@pytest.fixture
def compat() -> envs.CompatSession:
    return envs.CompatSession(session=FakeSession(), image="triggarr:test", stub_api_key="stub-key")  # type: ignore[arg-type]


@pytest.fixture
def creds() -> Credentials:
    return Credentials(username="admin", password="pw-not-real")


@pytest.fixture
def registry() -> SensitiveRegistry:
    return SensitiveRegistry()


@pytest.fixture
def cert_dir(tmp_path: Path) -> Path:
    path = tmp_path / "certs"
    path.mkdir()
    return path


def _env_of(start: dict[str, Any]) -> dict[str, str]:
    return dict(start.get("extra_env") or {})


def test_overlapping_environments_share_nothing(fake, compat, creds, registry) -> None:
    with (
        envs.open_app(compat, creds, registry, trusted=True) as first,
        envs.open_app(compat, creds, registry, trusted=True) as second,
    ):
        assert first.net.network != second.net.network
        assert first.net.subnet != second.net.subnet
        assert first.net.stub_name != second.net.stub_name
        assert first.name != second.name
        assert {s["network"] for s in fake.stub_starts} == {first.net.network, second.net.network}
        assert len(fake.stub_starts) == 2
        assert [s["network"] for s in fake.app_starts] == [first.net.network, second.net.network]
        assert all(s["network_alias"] == "triggarr" for s in fake.app_starts)
        assert set(envs.live_environments()) == {first.net.network, second.net.network}


def test_proxy_and_client_addresses_come_from_the_environments_own_subnet(fake, compat, creds, registry) -> None:
    with envs.open_app(compat, creds, registry, trusted=True) as first, envs.open_app(
        compat, creds, registry, trusted=True
    ) as second:
        assert first.net.proxy_ip == "10.213.1.250"
        assert first.net.client_ip == "10.213.1.251"
        assert second.net.proxy_ip == "10.213.2.250"
        assert second.net.client_ip == "10.213.2.251"


def test_trust_settings_name_exactly_one_address(fake, compat, creds, registry) -> None:
    with envs.open_app(compat, creds, registry, trusted=True) as app:
        assert _env_of(fake.app_starts[-1])["TRUSTED_PROXY_IPS"] == app.net.proxy_ip
    with envs.open_app(compat, creds, registry, trusted=False, trust_client=True) as app:
        assert _env_of(fake.app_starts[-1])["TRUSTED_PROXY_IPS"] == app.net.client_ip
    with envs.open_app(compat, creds, registry, trusted=False):
        assert "TRUSTED_PROXY_IPS" not in _env_of(fake.app_starts[-1])
    for start in fake.app_starts:
        assert _env_of(start).get("TRUSTED_PROXY_IPS") != "*"


def test_trusting_proxy_and_client_together_is_refused(fake, compat, creds, registry) -> None:
    with pytest.raises(ValueError), envs.open_app(compat, creds, registry, trusted=True, trust_client=True):
        pass
    assert fake.networks == []


def test_teardown_order_is_proxy_application_volume_stand_in_network(fake, compat, creds, registry, cert_dir) -> None:
    with envs.open_row_env(compat, creds, registry, cert_dir, "nginx", trusted=True) as env:
        net = env.net.network
    assert len(fake.removed) == 5
    proxy, app, volume, stub, network = fake.removed
    assert proxy.startswith("fake-proxy-")
    assert app.startswith("fake-app-")
    assert volume.startswith("fake-config-")
    assert stub.startswith("fake-stub-")
    assert network == net


def test_teardown_happens_when_the_body_raises(fake, compat, creds, registry, cert_dir) -> None:
    with pytest.raises(KeyError, match="boom"), envs.open_row_env(
        compat, creds, registry, cert_dir, "nginx", trusted=True
    ):
        raise KeyError("boom")
    kinds = [name.split("-")[1] if name.startswith("fake-") else "network" for name in fake.removed]
    assert kinds == ["proxy", "app", "config", "stub", "network"]


def test_a_failed_proxy_start_still_removes_everything_else(fake, compat, creds, registry, cert_dir) -> None:
    fake.fail_proxy_start = True
    with pytest.raises(subprocess.CalledProcessError), envs.open_row_env(
        compat, creds, registry, cert_dir, "nginx", trusted=True
    ):
        pytest.fail("the body must not run")
    kinds = [name.split("-")[1] if name.startswith("fake-") else "network" for name in fake.removed]
    assert kinds == ["proxy", "app", "config", "stub", "network"]


def test_a_second_proxy_in_one_environment_is_refused(fake, compat, creds, registry, cert_dir) -> None:
    with envs.open_app(compat, creds, registry, trusted=True) as app, envs.open_proxy(compat, app, cert_dir, "nginx"):
        with pytest.raises(RuntimeError), envs.open_proxy(compat, app, cert_dir, "caddy"):
            pytest.fail("the body must not run")
        assert len(fake.proxy_starts) == 1


def test_a_second_application_on_one_network_is_refused(fake, compat, creds, registry) -> None:
    with envs.open_net(compat) as net, envs.open_app_on(compat, net, creds, registry, trusted=False):
        with pytest.raises(RuntimeError), envs.open_app_on(compat, net, creds, registry, trusted=False):
            pytest.fail("the body must not run")
        assert len(fake.app_starts) == 1


def test_live_environments_lists_open_ones_and_assert_names_a_leak(fake, compat, creds, registry) -> None:
    assert envs.live_environments() == ()
    envs.assert_no_live_environments()
    with envs.open_net(compat) as net:
        assert envs.live_environments() == (net.network,)
        with pytest.raises(AssertionError, match=net.network):
            envs.assert_no_live_environments()
    assert envs.live_environments() == ()


def test_net_client_runs_on_the_given_environments_network(fake, compat, creds, registry) -> None:
    with envs.open_net(compat) as first, envs.open_net(compat) as second:
        result = envs.run_net_client(compat, first, ["--url", "http://triggarr:8484/login"])
        envs.run_net_client(compat, second, ["--count", "1"])
        envs.run_net_client(compat, second, ["--count", "1"], ip="10.213.9.9")
    assert result["statuses"] == {"401": 1}
    assert fake.client_runs[0]["network"] == first.network
    assert fake.client_runs[0]["ip"] == first.client_ip
    assert fake.client_runs[1]["network"] == second.network
    assert fake.client_runs[1]["ip"] == second.client_ip
    assert fake.client_runs[2]["ip"] == "10.213.9.9"


def test_subpath_row_sets_root_path_and_the_base_url_ends_with_it(fake, compat, creds, registry, cert_dir) -> None:
    with envs.open_row_env(compat, creds, registry, cert_dir, "subpath-nginx", trusted=True) as env:
        assert env.base_url.endswith(proxies.SUBPATH_PREFIX)
        assert _env_of(fake.app_starts[-1])["ROOT_PATH"] == proxies.SUBPATH_PREFIX
    with envs.open_row_env(compat, creds, registry, cert_dir, "nginx", trusted=True) as env:
        assert not env.base_url.endswith("/")
        assert "ROOT_PATH" not in _env_of(fake.app_starts[-1])


def test_proxy_mounts_only_the_rows_example_files_and_the_certificates(fake, compat, creds, registry, cert_dir) -> None:
    with envs.open_row_env(compat, creds, registry, cert_dir, "traefik", trusted=True):
        start = fake.proxy_starts[-1]
    mounts = {container: host.name for host, container in start["mounts"]}
    assert mounts == {
        "/etc/traefik/traefik.yml": "traefik-static.yml",
        "/etc/traefik/dynamic.yml": "traefik-dynamic.yml",
        "/certs": "certs",
    }
    assert start["image"] == proxies.TRAEFIK.ref
    assert start["ip"] == "10.213.1.250"
    assert start["container_ports"] == [proxies.HTTPS_PORT]


def test_a_missing_example_file_is_named(fake, compat, creds, registry, cert_dir) -> None:
    (proxies.CONFIG_DIR / "Caddyfile").unlink()
    with pytest.raises(FileNotFoundError, match="Caddyfile"), envs.open_row_env(
        compat, creds, registry, cert_dir, "caddy", trusted=True
    ):
        pytest.fail("the body must not run")


def test_an_unknown_row_is_refused(fake, compat, creds, registry, cert_dir) -> None:
    with (
        envs.open_app(compat, creds, registry, trusted=True) as app,
        pytest.raises(ValueError, match="no-such-row"),
        envs.open_proxy(compat, app, cert_dir, "no-such-row"),
    ):
        pytest.fail("the body must not run")


def test_the_session_object_holds_no_network_or_addresses() -> None:
    fields = {f.name for f in dataclasses.fields(envs.CompatSession)}
    assert fields == {"session", "image", "stub_api_key"}
    for name in ("network", "proxy_ip", "client_ip"):
        assert not hasattr(envs.CompatSession, name)


def test_the_returned_cookie_is_registered_never_kept(fake, compat, creds, registry) -> None:
    with envs.open_app(compat, creds, registry, trusted=False):
        assert "cookie-value" in registry.values
