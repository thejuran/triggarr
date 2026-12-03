"""Isolated test environments for the compatibility matrix.

An environment is one Docker network with its own subnet, one stand-in media app on it (network name
``arr-stub``), at most one application container (``triggarr``), at most one proxy (``proxy``, host 250
of the subnet) and throwaway clients at host 251. Nothing is shared between environments, so two that are
alive at the same time cannot answer for each other's names or addresses, and an application's scheduled
requests only ever reach the stand-in of its own environment.

Leaving an environment removes its proxy, application, volume, stand-in and network, in that order, also
when the test body raised. This module is plain code: no pytest fixtures, no Playwright, no product import.
"""

from __future__ import annotations

import ipaddress
import itertools
import json
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger

from tests.compat import proxies
from tests.harness import checks, stack

if TYPE_CHECKING:
    from tests.e2e.conftest import Credentials, SensitiveRegistry

PROXY_HOST = 250
CLIENT_HOST = 251
UPSTREAM_PORT = stack.APP_PORT

_STUB_SCRIPT = Path(__file__).resolve().parent.parent / "harness" / "arr_stub.py"
_CI_FIXTURE = Path(__file__).resolve().parent.parent / "harness" / "fixtures" / "triggarr-ci.toml"

_counter = itertools.count(1)


@dataclass(frozen=True)
class CompatSession:
    """What an environment needs from the test session. It holds no network, stand-in, application or proxy."""

    session: stack.HarnessSession
    image: str
    stub_api_key: str


@dataclass(frozen=True)
class EnvNet:
    """One environment's network. ``stub_url`` is the stand-in media app's control address on the host."""

    network: str
    subnet: str
    proxy_ip: str
    client_ip: str
    stub_name: str
    stub_url: str


@dataclass(frozen=True)
class CompatApp:
    name: str
    direct_url: str
    net: EnvNet


@dataclass(frozen=True)
class CompatProxy:
    name: str
    base_url: str


@dataclass(frozen=True)
class RowEnv:
    app: CompatApp
    proxy: CompatProxy
    base_url: str
    net: EnvNet


@dataclass
class _NetState:
    has_app: bool = False
    has_proxy: bool = False
    logged_containers: list[str] = field(default_factory=list)


_LIVE: dict[str, _NetState] = {}


def live_environments() -> tuple[str, ...]:
    """Network names of environments that have not been torn down."""
    return tuple(_LIVE)


def assert_no_live_environments() -> None:
    if _LIVE:
        raise AssertionError(f"environments left open: {', '.join(_LIVE)}")


def live_application_and_proxy_containers() -> tuple[str, ...]:
    """Application and proxy container names of the environments that are alive now (for failure evidence)."""
    return tuple(name for state in _LIVE.values() for name in state.logged_containers)


def _remove(args: list[str]) -> None:
    result = stack.run_docker(args, check=False)
    if result.returncode != 0 and "No such" not in (result.stderr or ""):
        err = (result.stderr or "").strip()
        logger.warning("compat teardown: {cmd} failed: {err}", cmd=" ".join(args[1:]), err=err)


def _remove_container(name: str) -> None:
    _remove(["docker", "rm", "-f", name])


def _remove_volume(name: str) -> None:
    _remove(["docker", "volume", "rm", "-f", name])


def _remove_network(name: str) -> None:
    _remove(["docker", "network", "rm", name])


def wait_for_stub(base_url: str, timeout: float, *, poll_interval: float = 0.5) -> None:
    """Poll the stand-in's control endpoint (no auth) until it answers or ``timeout`` elapses."""
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/__control/state", timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, OSError) as exc:
            last_exc = exc
        time.sleep(poll_interval)
    raise RuntimeError(f"stand-in media app did not become ready within {timeout}s: {last_exc}")


def wait_for_proxy(base_url: str, timeout: float, *, poll_interval: float = 0.5) -> None:
    """Poll ``<base>/health`` through the proxy until any status below 500 comes back (throwaway certificate)."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=3, context=context) as response:
                if response.status < 500:
                    return
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                return
            last_exc = exc
        except (urllib.error.URLError, OSError) as exc:
            last_exc = exc
        time.sleep(poll_interval)
    raise RuntimeError(f"proxy did not answer within {timeout}s: {last_exc}")


@contextmanager
def open_net(compat: CompatSession, *, on_container: Callable[[str], None] | None = None) -> Iterator[EnvNet]:
    """One environment's network and its stand-in media app; removes the stand-in, then the network."""
    n = next(_counter)
    stub_role = f"stub-{n}"
    stub_name = compat.session.name(stub_role)
    with ExitStack() as cleanup:
        network, subnet = stack.create_network_with_free_subnet(compat.session, f"net-{n}")
        _LIVE[network] = _NetState()
        cleanup.callback(_LIVE.pop, network, None)
        cleanup.callback(_remove_network, network)
        # Registered before the start: the container can exist even when the start reports failure.
        cleanup.callback(_remove_container, stub_name)
        _, stub_port = stack.start_stub(
            compat.session,
            role=stub_role,
            image=compat.image,
            network=network,
            api_key=compat.stub_api_key,
            stub_script_path=str(_STUB_SCRIPT),
        )
        if on_container is not None:
            on_container(stub_name)
        stub_url = f"http://127.0.0.1:{stub_port}"
        wait_for_stub(stub_url, timeout=30)
        net = ipaddress.ip_network(subnet)
        yield EnvNet(
            network=network,
            subnet=subnet,
            proxy_ip=str(net[PROXY_HOST]),
            client_ip=str(net[CLIENT_HOST]),
            stub_name=stub_name,
            stub_url=stub_url,
        )


@contextmanager
def open_app_on(
    compat: CompatSession,
    net: EnvNet,
    credentials: Credentials,
    registry: SensitiveRegistry,
    *,
    trusted: bool,
    root_path: str = "",
    config_file: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    trust_client: bool = False,
    on_container: Callable[[str], None] | None = None,
) -> Iterator[CompatApp]:
    """Start the shipped image on an existing environment network and complete first-run setup."""
    if trusted and trust_client:
        raise ValueError("trusted and trust_client are mutually exclusive")
    state = _LIVE.get(net.network)
    if state is None:
        raise RuntimeError(f"environment {net.network} is not open")
    if state.has_app:
        raise RuntimeError(f"environment {net.network} already has an application")
    state.has_app = True
    n = next(_counter)
    env = dict(extra_env or {})
    if root_path:
        env["ROOT_PATH"] = root_path
    if trusted:
        env["TRUSTED_PROXY_IPS"] = net.proxy_ip
    elif trust_client:
        env["TRUSTED_PROXY_IPS"] = net.client_ip
    app_role = f"app-{n}"
    volume_role = f"config-{n}"
    app_name = compat.session.name(app_role)
    volume_name = compat.session.name(volume_role)
    with ExitStack() as cleanup:
        cleanup.callback(setattr, state, "has_app", False)
        stack.create_volume(compat.session, volume_role)
        cleanup.callback(_remove_volume, volume_name)
        stack.seed_volume(
            compat.session,
            f"seed-{n}",
            image=compat.image,
            volume=volume_name,
            config_file=config_file or _CI_FIXTURE,
        )
        cleanup.callback(_remove_container, app_name)
        _, port = stack.start_triggarr(
            compat.session,
            role=app_role,
            image=compat.image,
            volume=volume_name,
            network=net.network,
            extra_env=env or None,
            network_alias=proxies.UPSTREAM_ALIAS,
        )
        state.logged_containers.append(app_name)
        cleanup.callback(state.logged_containers.remove, app_name)
        if on_container is not None:
            on_container(app_name)
        direct_url = f"http://127.0.0.1:{port}"
        stack.wait_for_http_health(direct_url, timeout=30)
        cookie = checks.complete_setup(direct_url, credentials.username, credentials.password)
        registry.register(cookie)
        del cookie
        yield CompatApp(name=app_name, direct_url=direct_url, net=net)


@contextmanager
def open_app(
    compat: CompatSession,
    credentials: Credentials,
    registry: SensitiveRegistry,
    *,
    trusted: bool,
    root_path: str = "",
    config_file: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    trust_client: bool = False,
    on_container: Callable[[str], None] | None = None,
) -> Iterator[CompatApp]:
    """A fresh environment with the application on it. ``trusted`` trusts that environment's proxy address,
    ``trust_client`` trusts its client address instead; neither leaves ``TRUSTED_PROXY_IPS`` unset."""
    if trusted and trust_client:
        raise ValueError("trusted and trust_client are mutually exclusive")
    with (
        open_net(compat, on_container=on_container) as net,
        open_app_on(
            compat,
            net,
            credentials,
            registry,
            trusted=trusted,
            root_path=root_path,
            config_file=config_file,
            extra_env=extra_env,
            trust_client=trust_client,
            on_container=on_container,
        ) as app,
    ):
        yield app


@contextmanager
def open_proxy(
    compat: CompatSession,
    app: CompatApp,
    cert_dir: Path,
    row: str,
    *,
    on_container: Callable[[str], None] | None = None,
) -> Iterator[CompatProxy]:
    """Start the row's real proxy on the application's network, loaded with the row's shipped example files."""
    layout = proxies.ROW_LAYOUT.get(row)
    if layout is None:
        raise ValueError(f"no such compatibility row: {row!r}")
    state = _LIVE.get(app.net.network)
    if state is None:
        raise RuntimeError(f"environment {app.net.network} is not open")
    if state.has_proxy:
        raise RuntimeError(f"environment {app.net.network} already has a proxy")
    mounts: list[tuple[Path, str]] = []
    for file_name, container_path in layout.files:
        host_path = proxies.CONFIG_DIR / file_name
        if not host_path.is_file():
            raise FileNotFoundError(f"example file for row {row!r} is missing: {host_path}")
        mounts.append((host_path.resolve(), container_path))
    mounts.append((cert_dir.resolve(), proxies.CERT_MOUNT))
    state.has_proxy = True
    n = next(_counter)
    role = f"proxy-{n}"
    name = compat.session.name(role)
    with ExitStack() as cleanup:
        cleanup.callback(setattr, state, "has_proxy", False)
        cleanup.callback(_remove_container, name)
        _, ports = stack.start_proxy(
            compat.session,
            role=role,
            image=layout.image.ref,
            network=app.net.network,
            mounts=mounts,
            container_ports=[proxies.HTTPS_PORT],
            ip=app.net.proxy_ip,
        )
        state.logged_containers.append(name)
        cleanup.callback(state.logged_containers.remove, name)
        if on_container is not None:
            on_container(name)
        base_url = f"https://127.0.0.1:{ports[proxies.HTTPS_PORT]}{layout.prefix}"
        wait_for_proxy(base_url, timeout=30)
        yield CompatProxy(name=name, base_url=base_url)


@contextmanager
def open_row_env(
    compat: CompatSession,
    credentials: Credentials,
    registry: SensitiveRegistry,
    cert_dir: Path,
    row: str,
    *,
    trusted: bool,
    on_container: Callable[[str], None] | None = None,
) -> Iterator[RowEnv]:
    """An environment with the application and the row's proxy; a sub-path row sets ``ROOT_PATH`` to its prefix."""
    layout = proxies.ROW_LAYOUT.get(row)
    if layout is None:
        raise ValueError(f"no such compatibility row: {row!r}")
    with (
        open_app(
            compat,
            credentials,
            registry,
            trusted=trusted,
            root_path=layout.prefix,
            on_container=on_container,
        ) as app,
        open_proxy(compat, app, cert_dir, row, on_container=on_container) as proxy,
    ):
        yield RowEnv(app=app, proxy=proxy, base_url=proxy.base_url, net=app.net)


def run_net_client(compat: CompatSession, net: EnvNet, script_args: list[str], *, ip: str | None = None) -> dict:
    """Run the wrong-password client on the environment's network (at its client address unless ``ip`` is given)
    and return its parsed JSON result line."""
    n = next(_counter)
    stdout = stack.run_client(
        compat.session,
        role=f"client-{n}",
        image=compat.image,
        network=net.network,
        script_args=script_args,
        ip=ip or net.client_ip,
    )
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("the network client printed no result")
    return json.loads(lines[-1])
