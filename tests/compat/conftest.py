"""Fixtures for the compatibility matrix: the shipped image only, capture off, nothing shared between environments.

The capture-safety hooks and the sensitive-value registry are the browser suite's own (imported, not copied),
so a credential page here is guarded exactly as there. A session holds only the image and the stand-in key;
every environment brings its own network and stand-in media app (see ``tests.compat.envs``).
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Generator, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.compat import envs
from tests.compat.envs import CompatApp, CompatProxy, CompatSession, EnvNet, RowEnv
from tests.e2e.conftest import (  # noqa: F401 -- hooks and fixtures are registered by name
    Credentials,
    SensitiveRegistry,
    _record_session,
    credentials,
    e2e_image,
    pytest_collection_finish,
    pytest_configure,
    pytest_sessionfinish,
    sensitive_registry,
)
from tests.e2e.conftest import pytest_runtest_makereport as _record_phase_report
from tests.harness import stack

_LOG_TAIL_LINES = 200


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Record the phase report as the browser suite does, and add redacted container logs to a failing report.

    The job uploads only its junit file, so a failure has to be diagnosable from the job log. Logs are read
    while the environments are still alive and are redacted with the registry before they reach the report.
    """
    report = yield from _record_phase_report(item, call)
    if report.failed and report.when in ("setup", "call"):
        registry: SensitiveRegistry | None = getattr(item.config, "_e2e_sensitive_registry", None)
        for name in envs.live_application_and_proxy_containers():
            lines = stack.container_logs(name).splitlines()[-_LOG_TAIL_LINES:]
            text = "\n".join(lines)
            report.sections.append((f"Captured container log {name}", registry.redact(text) if registry else ""))
    return report


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    """Pass pytest-playwright's defaults through, and accept the throwaway certificate."""
    return {**browser_context_args, "ignore_https_errors": True}


@pytest.fixture(scope="session")
def tls_cert_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A directory holding a one-day throwaway ``fullchain.pem`` and ``privkey.pem`` for the proxies."""
    openssl = shutil.which("openssl")
    if not openssl:
        pytest.fail("openssl is required to create the throwaway certificate and was not found on PATH")
    directory = tmp_path_factory.mktemp("compat-tls").resolve()
    key_path = directory / "privkey.pem"
    cert_path = directory / "fullchain.pem"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    # A throwaway key, read by the proxy container's own user.
    directory.chmod(0o755)
    key_path.chmod(0o644)
    cert_path.chmod(0o644)
    return directory


@pytest.fixture(scope="session")
def compat_stack(e2e_image: str) -> Iterator[CompatSession]:  # noqa: F811 -- the imported fixture, requested by name
    """The session's image and stand-in key. Environments are opened per test or per module, never here."""
    session = stack.new_session("compat")
    try:
        _record_session(session, None)
        yield CompatSession(session=session, image=e2e_image, stub_api_key=stack.STUB_API_KEY)
    finally:
        try:
            envs.assert_no_live_environments()
        finally:
            session.teardown()


@dataclass
class _AppFactory:
    compat: CompatSession
    credentials: Credentials
    registry: SensitiveRegistry
    cleanup: ExitStack

    def start(
        self,
        *,
        trusted: bool,
        root_path: str = "",
        config_file: Path | None = None,
        extra_env: dict[str, str] | None = None,
        trust_client: bool = False,
    ) -> CompatApp:
        return self.cleanup.enter_context(
            envs.open_app(
                self.compat,
                self.credentials,
                self.registry,
                trusted=trusted,
                root_path=root_path,
                config_file=config_file,
                extra_env=extra_env,
                trust_client=trust_client,
            )
        )


@dataclass
class _ProxyFactory:
    compat: CompatSession
    cert_dir: Path
    cleanup: ExitStack

    def start(self, app: CompatApp, row: str) -> CompatProxy:
        return self.cleanup.enter_context(envs.open_proxy(self.compat, app, self.cert_dir, row))


@dataclass
class _RowEnvFactory:
    compat: CompatSession
    credentials: Credentials
    registry: SensitiveRegistry
    cert_dir: Path
    cleanup: ExitStack

    def start(self, row: str, *, trusted: bool) -> RowEnv:
        return self.cleanup.enter_context(
            envs.open_row_env(self.compat, self.credentials, self.registry, self.cert_dir, row, trusted=trusted)
        )


@dataclass
class _NetClient:
    compat: CompatSession

    def run(self, net: EnvNet, script_args: list[str], *, ip: str | None = None) -> dict:
        return envs.run_net_client(self.compat, net, script_args, ip=ip)


@pytest.fixture
def app_factory(
    compat_stack: CompatSession,
    credentials: Credentials,  # noqa: F811 -- the imported fixture, requested by name
    sensitive_registry: SensitiveRegistry,  # noqa: F811
) -> Iterator[_AppFactory]:
    with ExitStack() as cleanup:
        yield _AppFactory(compat_stack, credentials, sensitive_registry, cleanup)


@pytest.fixture
def proxy_factory(compat_stack: CompatSession, tls_cert_dir: Path) -> Iterator[_ProxyFactory]:
    with ExitStack() as cleanup:
        yield _ProxyFactory(compat_stack, tls_cert_dir, cleanup)


@pytest.fixture
def row_env(
    compat_stack: CompatSession,
    credentials: Credentials,  # noqa: F811
    sensitive_registry: SensitiveRegistry,  # noqa: F811
    tls_cert_dir: Path,
) -> Iterator[_RowEnvFactory]:
    with ExitStack() as cleanup:
        yield _RowEnvFactory(compat_stack, credentials, sensitive_registry, tls_cert_dir, cleanup)


@pytest.fixture
def net_client(compat_stack: CompatSession) -> _NetClient:
    return _NetClient(compat_stack)
