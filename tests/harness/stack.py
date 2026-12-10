"""Docker argv builders and lifecycle helpers for the shipped-image smoke driver.

Every helper that talks to the Docker CLI goes through :func:`run_docker`,
a single ``subprocess.run`` wrapper invoked with list arguments and
``shell=False`` -- never a shell string. Argv builders
(:func:`triggarr_run_args`, :func:`stub_run_args`, :func:`volume_helper_run_args`) are pure functions with no
side effects, so Plan 04's unit tests exercise them without a Docker daemon.

Naming and isolation (D-33 amendment B): every resource a :class:`HarnessSession`
creates is named ``triggarr-ci-<kind>-<session_id>-<role>`` and labelled
``org.triggarr.ci.session=<session_id>``. There is no fixed network, container,
volume name or host port anywhere in this module -- every host port is
Docker-assigned on 127.0.0.1 and read back with :func:`published_port`.
Teardown removes only the exact names a session recorded as created, in
reverse creation order, and never deletes anything by a name prefix or a
broad selector.
"""

from __future__ import annotations

import ipaddress
import random
import re
import shutil
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from tests.harness import checks
from tests.harness.checks import SmokeCheckError

SESSION_LABEL = "org.triggarr.ci.session"
NAME_PREFIX = "triggarr-ci"
STUB_ALIAS = "arr-stub"
STUB_PORT = 9696
APP_PORT = 8484
CAP_ADD: tuple[str, ...] = ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID")
STUB_API_KEY = "ci-stub-key-not-a-secret"  # Disposable, never a real credential (D-27).
RUN_UID_GID = "1000:1000"
VOLUME_HELPER_ENTRYPOINTS: tuple[str, ...] = ("python", "ls", "sha256sum")

_PLAIN_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]*")
_DIGEST_IMAGE = re.compile(r"[a-z0-9./_-]+@sha256:[0-9a-f]{64}")
_RESERVED_ENV_KEYS = frozenset({"PUID", "PGID"})
CLIENT_SCRIPT_PATH = Path(__file__).resolve().parent / "net_client.py"
_SUBNET_CANDIDATES = 16

_DOCKER_BIN: str | None = None


def _resolve_docker() -> str:
    """Resolve the docker binary once via shutil.which; missing docker is a hard stop."""
    global _DOCKER_BIN
    if _DOCKER_BIN is None:
        resolved = shutil.which("docker")
        if not resolved:
            raise SmokeCheckError("docker-missing", "docker binary not found on PATH")
        _DOCKER_BIN = resolved
    return _DOCKER_BIN


def run_docker(
    args: list[str], *, check: bool = True, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a docker CLI command built as a plain argv list.

    ``args[0]`` is expected to be the literal string "docker" (what every argv
    builder in this module produces); it is swapped for the resolved absolute
    path before executing. Always ``subprocess.run`` with a list and
    ``shell=False`` -- never a shell string (T-82-16).
    """
    docker_bin = _resolve_docker()
    full_args = [docker_bin, *args[1:]] if args and args[0] == "docker" else args
    result = subprocess.run(full_args, capture_output=True, text=True, shell=False, timeout=timeout)
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, full_args, result.stdout, result.stderr)
    return result


@dataclass
class HarnessSession:
    """Tracks every resource one harness run creates, for exact-name teardown.

    ``created`` only ever grows after a create command has actually
    succeeded -- a failed create is never recorded, so teardown can't be
    asked to remove something that was never made.
    """

    kind: str
    session_id: str
    created: list[tuple[str, str]] = field(default_factory=list)

    def name(self, role: str) -> str:
        """Return this session's unique name for a given role (network/container/volume)."""
        return f"{NAME_PREFIX}-{self.kind}-{self.session_id}-{role}"

    def record(self, resource_kind: str, name: str) -> None:
        """Record a resource this session created, for later exact-name removal."""
        self.created.append((resource_kind, name))

    def teardown(self) -> None:
        """Remove only the exact resources this session recorded, in reverse creation order.

        Never uses a name-prefix match or a broad selector to find what to
        delete -- an "already removed" result (no such container/volume/
        network) is expected and silently ignored; any other failure is
        logged as a warning so a leaked resource is still observable.
        """
        for resource_kind, name in reversed(self.created):
            if resource_kind == "container":
                cmd = ["docker", "rm", "-f", name]
            elif resource_kind == "volume":
                cmd = ["docker", "volume", "rm", "-f", name]
            elif resource_kind == "network":
                cmd = ["docker", "network", "rm", name]
            else:  # pragma: no cover - defensive, every caller uses a known kind
                logger.warning("teardown: unknown resource kind {kind} for {name}", kind=resource_kind, name=name)
                continue
            result = run_docker(cmd, check=False)
            if result.returncode != 0 and "No such" not in (result.stderr or ""):
                logger.warning(
                    "teardown: failed to remove {kind} {name}: {stderr}",
                    kind=resource_kind,
                    name=name,
                    stderr=(result.stderr or "").strip(),
                )


def new_session(kind: str) -> HarnessSession:
    """Create a fresh HarnessSession with a CSPRNG session id; two calls never collide."""
    import secrets as _secrets

    return HarnessSession(kind=kind, session_id=_secrets.token_hex(6))


def triggarr_run_args(
    *,
    image: str,
    name: str,
    volume: str,
    network: str | None,
    session_id: str,
    publish_port: bool = True,
    extra_env: Mapping[str, str] | None = None,
    network_alias: str | None = None,
) -> list[str]:
    """Build the argv that starts the shipped image through its real entrypoint.

    No explicit entrypoint override, no privileged flag, and the only mount is
    the named config volume -- never a filesystem path. The port-less form
    (``publish_port=False``) is for starts that are expected to exit at once.
    ``extra_env`` adds validated environment variables (never ``PUID``/``PGID``,
    never a trust-everything ``TRUSTED_PROXY_IPS``); ``network_alias`` names the
    container on the given network so a proxy can reach it.
    """
    if network_alias is not None and not network:
        raise ValueError("network_alias requires a network")
    env_args: list[str] = []
    for key in sorted(extra_env or {}):
        value = (extra_env or {})[key]
        if not _ENV_KEY.fullmatch(key) or key in _RESERVED_ENV_KEYS:
            raise ValueError(f"environment key not allowed: {key!r}")
        if "\n" in value or "\x00" in value or "\r" in value:
            raise ValueError(f"environment value for {key} contains a control character")
        if key == "TRUSTED_PROXY_IPS" and value.strip() == "*":
            raise ValueError("TRUSTED_PROXY_IPS must never trust every address")
        env_args += ["-e", f"{key}={value}"]
    if network_alias is not None:
        _require_plain_file_name(network_alias)
    args: list[str] = [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--label",
        f"{SESSION_LABEL}={session_id}",
        "--cap-drop",
        "ALL",
    ]
    for cap in CAP_ADD:
        args += ["--cap-add", cap]
    puid, pgid = RUN_UID_GID.split(":")
    if publish_port:
        args += ["-p", f"127.0.0.1::{APP_PORT}"]
    args += [
        "-v",
        f"{volume}:/config",
        "-e",
        f"PUID={puid}",
        "-e",
        f"PGID={pgid}",
        *env_args,
    ]
    if network:
        args += ["--network", network]
        if network_alias is not None:
            args += ["--network-alias", network_alias]
    args.append(image)
    return args


def proxy_run_args(
    *,
    image: str,
    name: str,
    network: str,
    session_id: str,
    mounts: Sequence[tuple[Path, str]],
    container_ports: Sequence[int],
    ip: str | None = None,
    network_alias: str = "proxy",
    command: Sequence[str] = (),
) -> list[str]:
    """Build the argv that starts a real reverse proxy from a digest-pinned image.

    Separate from :func:`triggarr_run_args` because the app under test must never
    get a host-path mount. Every mount is read-only, every port is published on
    127.0.0.1 only, and the image must be pinned by sha256 digest.
    """
    if not _DIGEST_IMAGE.fullmatch(image):
        raise ValueError(f"proxy image must be pinned as name@sha256:<64 hex>: {image!r}")
    _require_plain_file_name(network_alias)
    args: list[str] = [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--label",
        f"{SESSION_LABEL}={session_id}",
        "--network",
        network,
        "--network-alias",
        network_alias,
    ]
    if ip is not None:
        args += ["--ip", str(ipaddress.ip_address(ip))]
    for host_path, container_path in mounts:
        if not host_path.is_absolute():
            raise ValueError(f"proxy mount host path must be absolute: {host_path}")
        if not container_path.startswith("/"):
            raise ValueError(f"proxy mount container path must be absolute: {container_path!r}")
        args += ["-v", f"{host_path}:{container_path}:ro"]
    for port in container_ports:
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise ValueError(f"invalid container port: {port!r}")
        args += ["-p", f"127.0.0.1::{port}"]
    args.append(image)
    args += list(command)
    return args


def client_run_args(
    *,
    image: str,
    name: str,
    network: str,
    session_id: str,
    script_path: str,
    script_args: Sequence[str],
    ip: str | None = None,
    detach: bool = False,
) -> list[str]:
    """Build the argv for a throwaway client container running the wrong-password sender.

    The image is used only as a Python runner; the stdlib-only script is mounted
    read-only. Arguments stay separate argv elements and no port is published.
    """
    args: list[str] = [
        "docker",
        "run",
        "-d" if detach else "--rm",
        "--name",
        name,
        "--label",
        f"{SESSION_LABEL}={session_id}",
        "--network",
        network,
    ]
    if ip is not None:
        args += ["--ip", str(ipaddress.ip_address(ip))]
    args += [
        "-v",
        f"{script_path}:/client/net_client.py:ro",
        "--entrypoint",
        "python",
        image,
        "/client/net_client.py",
        *script_args,
    ]
    return args


def stub_run_args(
    *,
    image: str,
    name: str,
    network: str,
    session_id: str,
    api_key: str,
    stub_script_path: str,
) -> list[str]:
    """Build the argv that starts the stub *arr service on the session's network.

    Reuses the given (already stdlib-capable) image with its command replaced
    by the stub script, mounted read-only -- no package install needed since
    the stub is stdlib-only.
    """
    return [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--label",
        f"{SESSION_LABEL}={session_id}",
        "--network",
        network,
        "--network-alias",
        STUB_ALIAS,
        "-v",
        f"{stub_script_path}:/stub/arr_stub.py:ro",
        "-e",
        f"STUB_API_KEY={api_key}",
        "-p",
        f"127.0.0.1::{STUB_PORT}",
        "--entrypoint",
        "python",
        image,
        "/stub/arr_stub.py",
        "--host",
        "0.0.0.0",
        "--port",
        str(STUB_PORT),
    ]


def volume_helper_run_args(
    *,
    image: str,
    name: str,
    volume: str,
    session_id: str,
    entrypoint: str,
    command: list[str],
    read_only: bool,
) -> list[str]:
    """Build the argv for a short-lived helper container on the session's named volume.

    A helper on the same named volume is the only way to stage or read a volume
    whose app container has exited. It runs as root with no network, mounts
    nothing but the named volume, and is a separate builder from
    :func:`triggarr_run_args` because the app under test must never get an
    entrypoint override.
    """
    if entrypoint not in VOLUME_HELPER_ENTRYPOINTS:
        raise ValueError(f"volume helper entrypoint not allowed: {entrypoint!r}")
    mount = f"{volume}:/config:ro" if read_only else f"{volume}:/config"
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--label",
        f"{SESSION_LABEL}={session_id}",
        "--user",
        "0",
        "--network",
        "none",
        "-v",
        mount,
        "--entrypoint",
        entrypoint,
        image,
        *command,
    ]


def _require_plain_file_name(value: str) -> str:
    """Return value when it is a plain file name; refuse anything that could form a path."""
    if not _PLAIN_FILE_NAME.fullmatch(value):
        raise ValueError(f"not a plain file name: {value!r}")
    return value


def create_network(session: HarnessSession, role: str, *, subnet: str | None = None) -> str:
    """Create a session-labelled Docker network and record it on success.

    A user-set ``subnet`` is what allows a fixed ``--ip`` on a container.
    """
    name = session.name(role)
    cmd = ["docker", "network", "create", "--label", f"{SESSION_LABEL}={session.session_id}"]
    if subnet is not None:
        cmd += ["--subnet", str(ipaddress.ip_network(subnet))]
    run_docker([*cmd, name])
    session.record("network", name)
    return name


def create_network_with_free_subnet(session: HarnessSession, role: str) -> tuple[str, str]:
    """Create a network on the first free ``10.213.N.0/24`` and return (name, subnet).

    Tries a random starting N and the next 15 values; a create that fails with
    ``Pool overlaps`` moves to the next candidate, any other failure propagates.
    """
    start = random.randrange(0, 256)  # noqa: S311 - address spreading, not security
    last_error = ""
    for offset in range(_SUBNET_CANDIDATES):
        subnet = f"10.213.{(start + offset) % 256}.0/24"
        try:
            return create_network(session, role, subnet=subnet), subnet
        except subprocess.CalledProcessError as exc:
            if "Pool overlaps" not in (exc.stderr or ""):
                raise
            last_error = (exc.stderr or "").strip()
    raise SmokeCheckError("network-subnet", f"no free subnet among {_SUBNET_CANDIDATES} candidates: {last_error}")


def network_subnet(network: str) -> str:
    """Return the network's first IPAM subnet (single-field format, validated)."""
    _require_plain_file_name(network)
    result = run_docker(
        ["docker", "network", "inspect", network, "--format", "{{range .IPAM.Config}}{{.Subnet}}{{\"\\n\"}}{{end}}"]
    )
    lines = result.stdout.strip().splitlines()
    return str(ipaddress.ip_network(lines[0].strip() if lines else ""))


def container_ip(name: str, network: str) -> str:
    """Return the container's IP address on the given network (single-field format, validated)."""
    _require_plain_file_name(network)
    result = run_docker(
        ["docker", "inspect", name, "--format", f"{{{{(index .NetworkSettings.Networks \"{network}\").IPAddress}}}}"]
    )
    return str(ipaddress.ip_address(result.stdout.strip()))


def create_volume(session: HarnessSession, role: str) -> str:
    """Create a session-labelled Docker volume and record it on success."""
    name = session.name(role)
    run_docker(["docker", "volume", "create", "--label", f"{SESSION_LABEL}={session.session_id}", name])
    session.record("volume", name)
    return name


def published_port(name: str, container_port: int) -> int:
    """Read back the Docker-assigned host port for container_port/tcp on the named container."""
    result = run_docker(["docker", "port", name, f"{container_port}/tcp"])
    first_line = result.stdout.strip().splitlines()[0]
    return int(first_line.rsplit(":", 1)[-1])


def seed_volume(
    session: HarnessSession,
    role: str,
    *,
    image: str,
    volume: str,
    config_file: Path,
    dest_name: str = "triggarr.toml",
) -> None:
    """Seed an already-created, session-labelled volume via a throwaway, never-started container.

    docker container create (volume at /config) -> docker cp the file to
    /config/<dest_name> -> docker rm. No entrypoint override is needed
    because the container is only created, never started. The default seeds
    the config; other names inject a file exactly as found on disk.
    """
    _require_plain_file_name(dest_name)
    name = session.name(role)
    run_docker(
        [
            "docker",
            "container",
            "create",
            "--name",
            name,
            "--label",
            f"{SESSION_LABEL}={session.session_id}",
            "-v",
            f"{volume}:/config",
            image,
        ]
    )
    session.record("container", name)
    run_docker(["docker", "cp", str(config_file), f"{name}:/config/{dest_name}"])
    run_docker(["docker", "rm", name])


def start_triggarr(
    session: HarnessSession,
    *,
    role: str,
    image: str,
    volume: str,
    network: str | None,
    extra_env: Mapping[str, str] | None = None,
    network_alias: str | None = None,
) -> tuple[str, int]:
    """Start the shipped image under test; record the container and return (name, host_port)."""
    name = session.name(role)
    args = triggarr_run_args(
        image=image,
        name=name,
        volume=volume,
        network=network,
        session_id=session.session_id,
        extra_env=extra_env,
        network_alias=network_alias,
    )
    # Record before running: `docker run` can create the container and then fail to start it,
    # and teardown must still know the name (Phase 92 Codex F001). Removing a name that was
    # never created is tolerated by teardown.
    session.record("container", name)
    run_docker(args)
    port = published_port(name, APP_PORT)
    return name, port


def start_triggarr_unpublished(session: HarnessSession, *, role: str, image: str, volume: str) -> str:
    """Start the image under test with no published port; record the container and return its name.

    For starts that are expected to exit within a second: ``docker port`` on an
    already-exited container returns nothing, so the port is never read.
    """
    name = session.name(role)
    args = triggarr_run_args(
        image=image, name=name, volume=volume, network=None, session_id=session.session_id, publish_port=False
    )
    # Record before running: `docker run` can create the container and then fail to start it,
    # and teardown must still know the name (Phase 92 Codex F001). Removing a name that was
    # never created is tolerated by teardown.
    session.record("container", name)
    run_docker(args)
    return name


def start_stub(
    session: HarnessSession,
    *,
    role: str,
    image: str,
    network: str,
    api_key: str,
    stub_script_path: str,
) -> tuple[str, int]:
    """Start the stub *arr service on the session's network; record and return (name, host_port)."""
    name = session.name(role)
    args = stub_run_args(
        image=image,
        name=name,
        network=network,
        session_id=session.session_id,
        api_key=api_key,
        stub_script_path=stub_script_path,
    )
    # Record before running: `docker run` can create the container and then fail to start it,
    # and teardown must still know the name (Phase 92 Codex F001). Removing a name that was
    # never created is tolerated by teardown.
    session.record("container", name)
    run_docker(args)
    port = published_port(name, STUB_PORT)
    return name, port


def start_proxy(
    session: HarnessSession,
    *,
    role: str,
    image: str,
    network: str,
    mounts: Sequence[tuple[Path, str]],
    container_ports: Sequence[int],
    ip: str | None = None,
    command: Sequence[str] = (),
) -> tuple[str, dict[int, int]]:
    """Start a digest-pinned proxy; record it and return (name, {container_port: host_port})."""
    name = session.name(role)
    args = proxy_run_args(
        image=image,
        name=name,
        network=network,
        session_id=session.session_id,
        mounts=mounts,
        container_ports=container_ports,
        ip=ip,
        command=command,
    )
    # Record before running so teardown knows the name even if the start fails (Phase 92 Codex F001).
    session.record("container", name)
    run_docker(args)
    return name, {port: published_port(name, port) for port in container_ports}


def run_client(
    session: HarnessSession,
    *,
    role: str,
    image: str,
    network: str,
    script_args: Sequence[str],
    ip: str | None = None,
) -> str:
    """Run the wrong-password client to completion and return its stdout (raises on non-zero exit)."""
    name = session.name(role)
    args = client_run_args(
        image=image,
        name=name,
        network=network,
        session_id=session.session_id,
        script_path=str(CLIENT_SCRIPT_PATH),
        script_args=script_args,
        ip=ip,
    )
    session.record("container", name)
    return run_docker(args).stdout


def start_client(
    session: HarnessSession,
    *,
    role: str,
    image: str,
    network: str,
    script_args: Sequence[str],
    ip: str | None = None,
) -> str:
    """Start the wrong-password client detached; record it and return its container name."""
    name = session.name(role)
    args = client_run_args(
        image=image,
        name=name,
        network=network,
        session_id=session.session_id,
        script_path=str(CLIENT_SCRIPT_PATH),
        script_args=script_args,
        ip=ip,
        detach=True,
    )
    session.record("container", name)
    run_docker(args)
    return name


def assert_image_identity(image: str, expected_id: str) -> None:
    """Refuse to continue unless the image under test has exactly the expected image ID (D-30)."""
    result = run_docker(["docker", "image", "inspect", image, "--format", "{{.Id}}"])
    actual = result.stdout.strip()
    expected = expected_id.strip()
    if actual != expected:
        raise SmokeCheckError("image-identity", f"expected {expected}, got {actual}")


def wait_for_http_health(base: str, timeout: float, *, poll_interval: float = 1.0) -> None:
    """Poll checks.check_health until it passes or timeout elapses.

    While the server is still starting up (or mid-restart, between the old
    process closing its socket and the new one binding it), a connection
    attempt can legitimately fail with a connection-refused/reset OSError
    (urllib.error.URLError is itself an OSError subclass) rather than a
    well-formed SmokeCheckError -- that is an expected transient condition
    during polling, not a terminal failure, so it is retried exactly like a
    SmokeCheckError until the deadline.
    """
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            checks.check_health(base)
            return
        except (SmokeCheckError, OSError) as exc:
            last_exc = exc
            time.sleep(poll_interval)
    raise SmokeCheckError("health-timeout", f"did not become healthy within {timeout}s: {last_exc}")


def wait_for_health_or_exit(name: str, base: str, timeout: float, *, poll_interval: float = 1.0) -> None:
    """Poll health until it passes, failing at once if the container has already exited.

    A crashed start must be reported as a crash, with its exit code, and not as
    a health timeout that spends the whole wait on a container that is gone.
    Transient connection errors while the container is still running are
    retried exactly like :func:`wait_for_http_health`.
    """
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            checks.check_health(base)
            return
        except (SmokeCheckError, OSError) as exc:
            last_exc = exc
        running = run_docker(["docker", "inspect", name, "--format", "{{.State.Running}}"], check=False)
        if running.stdout.strip() == "false":
            code_result = run_docker(["docker", "inspect", name, "--format", "{{.State.ExitCode}}"], check=False)
            code = code_result.stdout.strip()
            raise SmokeCheckError("container-exited", f"{name} exited with code {code} before becoming healthy")
        time.sleep(poll_interval)
    raise SmokeCheckError("health-timeout", f"did not become healthy within {timeout}s: {last_exc}")


def wait_for_docker_health(name: str, timeout: float, *, poll_interval: float = 2.0) -> None:
    """Poll docker inspect's State.Health.Status until "healthy", "unhealthy", or timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = run_docker(["docker", "inspect", name, "--format", "{{.State.Health.Status}}"], check=False)
        status = result.stdout.strip()
        if status == "healthy":
            return
        if status == "unhealthy":
            raise SmokeCheckError("docker-health", f"{name} reported unhealthy")
        time.sleep(poll_interval)
    raise SmokeCheckError("docker-health", f"{name} did not become healthy within {timeout}s")


def wait_for_exit(name: str, timeout: float, *, poll_interval: float = 0.5) -> int:
    """Poll docker inspect until the container stops running, then return its exit code."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = run_docker(["docker", "inspect", name, "--format", "{{.State.Running}}"], check=False)
        if result.stdout.strip() == "false":
            code_result = run_docker(["docker", "inspect", name, "--format", "{{.State.ExitCode}}"])
            return int(code_result.stdout.strip())
        time.sleep(poll_interval)
    raise SmokeCheckError("exit-timeout", f"{name} did not exit within {timeout}s")


def exec_in(
    name: str, args: list[str], *, user: str | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run a command inside a running container via docker exec, as a plain argv list."""
    cmd = ["docker", "exec"]
    if user is not None:
        cmd += ["--user", user]
    cmd += [name, *args]
    return run_docker(cmd, check=check)


def run_volume_helper(
    session: HarnessSession,
    role: str,
    *,
    image: str,
    volume: str,
    entrypoint: str,
    command: list[str],
    read_only: bool = True,
    timeout: float = 120.0,
) -> subprocess.CompletedProcess[str]:
    """Run a short-lived helper container on the named volume and return its result.

    Records the container even when the run did not succeed, unlike the create
    helpers: it is ``--rm``, teardown ignores "No such container", and a helper
    that hung past the timeout must still be removed. Every call site passes a
    distinct ``role``. A non-zero exit is returned, not raised.
    """
    name = session.name(role)
    args = volume_helper_run_args(
        image=image,
        name=name,
        volume=volume,
        session_id=session.session_id,
        entrypoint=entrypoint,
        command=command,
        read_only=read_only,
    )
    try:
        return run_docker(args, check=False, timeout=timeout)
    finally:
        session.record("container", name)


def list_volume_files(session: HarnessSession, role: str, *, image: str, volume: str) -> list[str]:
    """List the file names in a volume's /config (works after its container exited); sorted.

    Every call site passes a distinct ``role``.
    """
    result = run_volume_helper(
        session, role, image=image, volume=volume, entrypoint="ls", command=["-1A", "/config"], read_only=True
    )
    if result.returncode != 0:
        raise SmokeCheckError("volume-read", f"could not list volume {volume} (exit {result.returncode})")
    return sorted(line for line in result.stdout.splitlines() if line)


def sha256_volume_file(session: HarnessSession, role: str, *, image: str, volume: str, file_name: str) -> str:
    """Return the sha256 hex digest of /config/<file_name> in a volume (works after its container exited).

    Every call site passes a distinct ``role``. Failure details carry the file
    name and exit code only, never the helper's output.
    """
    _require_plain_file_name(file_name)
    result = run_volume_helper(
        session,
        role,
        image=image,
        volume=volume,
        entrypoint="sha256sum",
        command=[f"/config/{file_name}"],
        read_only=True,
    )
    tokens = result.stdout.split()
    if result.returncode != 0 or not tokens or not _SHA256_HEX.fullmatch(tokens[0]):
        raise SmokeCheckError("volume-read", f"could not hash {file_name} (exit {result.returncode})")
    return tokens[0]


def container_logs(name: str) -> str:
    """Return a container's combined stdout+stderr logs (never raises; tolerant of a missing container)."""
    result = run_docker(["docker", "logs", name], check=False)
    return (result.stdout or "") + (result.stderr or "")


def stop_and_remove(name: str) -> None:
    """Stop a container with the README's 90s grace period, then remove it."""
    run_docker(["docker", "stop", "--time", "90", name])
    run_docker(["docker", "rm", name])
