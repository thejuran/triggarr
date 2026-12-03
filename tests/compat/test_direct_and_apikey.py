"""Non-browser clients on the shipped image: API key, Basic, and the scheduler during a sign-in burst.

These clients are deliberately not browser-style: they send no Origin, no Referer and no fetch metadata. Every
test here renders or sends credentials, so the whole module is marked credential_pages. The API key is read
through the product, registered with the sensitive-value registry at once, and never printed or asserted by
value.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import httpx
import pytest
from loguru import logger

from tests.compat import flows
from tests.compat.burst import (
    BURST_CONCURRENCY,
    BURST_LEAD_SECONDS,
    BURST_SECONDS,
    CONTROL_COUNT,
    CYCLE_INTERVAL_SECONDS,
    BurstSample,
    evaluate_burst,
    parse_cycle_completions,
)
from tests.compat.envs import CompatApp, CompatSession, open_app, open_app_on, open_net
from tests.e2e.conftest import Credentials, SensitiveRegistry
from tests.harness import checks, stack

pytestmark = pytest.mark.credential_pages

_BURST_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "triggarr-compat-burst.toml"
_APP_ORIGIN_ON_NETWORK = "http://triggarr:8484"

_KEY_IN_HTML = re.compile(r'value="([0-9a-f]{32})"')
_STATE_CHANGE = {"auth_method": "Forms"}


def _cookie_header(cookie: str) -> dict[str, str]:
    return {"Cookie": f"{flows.SESSION_COOKIE}={cookie}"}


def _sign_in(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> str:
    cookie = checks.login(app.direct_url, creds.username, creds.password)
    registry.register(cookie)
    return cookie


def _new_api_key(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> str:
    """Regenerate the key through the product and return it, registered before anything else can see it."""
    cookie = _sign_in(app, creds, registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(f"{app.direct_url}/settings/api-key/regenerate", headers=_cookie_header(cookie))
    assert response.status_code == 200, f"regenerating the key answered {response.status_code}"
    match = _KEY_IN_HTML.search(response.text)
    assert match, "the regenerated key was not shown in the answer"
    key = match.group(1)
    registry.register(key)
    return key


def _switch_to_basic(app: CompatApp, creds: Credentials, registry: SensitiveRegistry) -> None:
    """Switch the application to Basic through the product and confirm the challenge is in force."""
    cookie = _sign_in(app, creds, registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{app.direct_url}/settings/security", data={"auth_method": "Basic"}, headers=_cookie_header(cookie)
        )
        assert response.status_code == 303, f"switching to Basic answered {response.status_code}"
        challenge = client.get(f"{app.direct_url}/")
    assert challenge.status_code == 401
    assert challenge.headers.get("www-authenticate", "").startswith("Basic"), "Basic mode is not in force"


@pytest.fixture(scope="module")
def key_app(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> Iterator[CompatApp]:
    with open_app(compat_stack, credentials, sensitive_registry, trusted=False) as app:
        yield app


@pytest.fixture(scope="module")
def api_key(key_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry) -> str:
    return _new_api_key(key_app, credentials, sensitive_registry)


@pytest.fixture(scope="module")
def basic_app(
    compat_stack: CompatSession, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> Iterator[CompatApp]:
    with open_app(compat_stack, credentials, sensitive_registry, trusted=False) as app:
        _switch_to_basic(app, credentials, sensitive_registry)
        yield app


def test_api_key_read_without_origin_or_referer(key_app: CompatApp, api_key: str) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.get(f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": api_key})
    assert response.status_code == 200, f"a valid key answered {response.status_code}"


def test_api_key_state_change_without_origin_or_referer(key_app: CompatApp, api_key: str) -> None:
    """A state-changing request with only the key (no cookie, Origin or Referer) is accepted."""
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{key_app.direct_url}/settings/security", data=_STATE_CHANGE, headers={"X-Api-Key": api_key}
        )
    assert response.status_code == 303, f"a valid key on a state-changing request answered {response.status_code}"
    assert response.headers.get("location", "").endswith("/settings"), response.headers.get("location")
    blocked = flows.app_log_count(key_app.name, "cross_site_request_blocked")
    assert blocked == 0, f"the application logged {blocked} cross_site_request_blocked line(s) for a key client"


def test_wrong_api_key_is_not_accepted(key_app: CompatApp, api_key: str) -> None:
    """A wrong key is refused: 401 to a client, a redirect to the sign-in page for a browser-style Accept."""
    wrong = ("0" if not api_key.startswith("0") else "1") * 32
    assert wrong != api_key
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        as_client = client.get(f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": wrong})
        as_browser = client.get(
            f"{key_app.direct_url}/partials/stats-row", headers={"X-Api-Key": wrong, "Accept": "text/html"}
        )
        state_change = client.post(
            f"{key_app.direct_url}/settings/security", data=_STATE_CHANGE, headers={"X-Api-Key": wrong}
        )
    assert as_client.status_code == 401, f"a wrong key answered {as_client.status_code}"
    assert as_browser.status_code == 302, f"a wrong key with a browser Accept answered {as_browser.status_code}"
    assert as_browser.headers.get("location", "").startswith("/login?next="), as_browser.headers.get("location")
    assert state_change.status_code == 401, f"a wrong key on a state change answered {state_change.status_code}"


def test_basic_valid_credentials_get_200(
    basic_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.get(f"{basic_app.direct_url}/", auth=(credentials.username, credentials.password))
    assert response.status_code == 200, f"valid Basic credentials answered {response.status_code}"
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{flows.SESSION_COOKIE}="):
            sensitive_registry.register(header.partition("=")[2].partition(";")[0])


def test_basic_invalid_credentials_get_401_with_challenge(basic_app: CompatApp, credentials: Credentials) -> None:
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        wrong = client.get(f"{basic_app.direct_url}/", auth=(credentials.username, flows.WRONG_PASSWORD))
        missing = client.get(f"{basic_app.direct_url}/")
    for name, response in (("a wrong password", wrong), ("no credentials", missing)):
        assert response.status_code == 401, f"{name} answered {response.status_code}"
        assert response.headers.get("www-authenticate", "").startswith("Basic"), f"{name}: no Basic challenge"


def test_basic_state_change_without_origin_or_referer(
    basic_app: CompatApp, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Valid Basic credentials on a state-changing request, with no Origin or Referer, are accepted."""
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        response = client.post(
            f"{basic_app.direct_url}/settings/security",
            data={"auth_method": "Basic"},
            auth=(credentials.username, credentials.password),
        )
    assert response.status_code == 303, f"a state change with valid Basic credentials answered {response.status_code}"
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{flows.SESSION_COOKIE}="):
            sensitive_registry.register(header.partition("=")[2].partition(";")[0])
    blocked = flows.app_log_count(basic_app.name, "cross_site_request_blocked")
    assert blocked == 0, f"the application logged {blocked} cross_site_request_blocked line(s) for a Basic client"


def test_basic_limit_is_in_force(
    app_factory, credentials: Credentials, sensitive_registry: SensitiveRegistry
) -> None:
    """Ten wrong Basic attempts with the configured account name are 401; the eleventh is refused with 429."""
    app = app_factory.start(trusted=False)
    _switch_to_basic(app, credentials, sensitive_registry)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        answers = [
            client.get(f"{app.direct_url}/", auth=(credentials.username, flows.WRONG_PASSWORD)).status_code
            for _ in range(flows.SIGN_IN_LIMIT + 1)
        ]
    assert answers == [401] * flows.SIGN_IN_LIMIT + [429], answers


# --- Scheduled cycle during a burst of real password checks -------------------------------------------------


def _stub_times(stub_url: str) -> list[float] | None:
    """The stand-in's request times (its own monotonic clock), or None when it cannot be read right now."""
    try:
        with urllib.request.urlopen(f"{stub_url}/__control/state", timeout=2) as response:  # noqa: S310 - local http
            return [float(moment) for moment in json.load(response)["api_request_times"]]
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        logger.debug("stand-in state not readable: {kind}", kind=type(exc).__name__)
        return None


class _StubWatcher:
    """Polls the stand-in in the background from before the application starts, so the moment its first
    request arrives is known on the runner's clock to within the poll interval."""

    def __init__(self, stub_url: str) -> None:
        self._url = stub_url
        self.first_seen: float | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            times = _stub_times(self._url)
            if times and self.first_seen is None:
                self.first_seen = time.monotonic()
            self._stop.wait(0.1)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def _wait_until(condition, timeout: float, what: str):
    """Poll ``condition`` every 0.25 s; return its first truthy value or fail naming ``what``."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(0.25)
    pytest.fail(f"{what} did not happen within {timeout} s")


def _client_args(
    url: str, mode: str, *, concurrency: int, count: int | None = None, duration: int | None = None,
    username: str | None = None,
) -> list[str]:
    args = ["--url", url, "--mode", mode, "--concurrency", str(concurrency), "--vary-xff"]
    if count is not None:
        args += ["--count", str(count)]
    if duration is not None:
        args += ["--duration", str(duration)]
    if username is not None:
        args += ["--username", username]
    return args


def _time_health(base_url: str) -> tuple[int, float]:
    started = time.monotonic()
    try:
        status = httpx.get(f"{base_url}/health", timeout=10.0).status_code
    except httpx.HTTPError as exc:
        logger.debug("health request failed: {kind}", kind=type(exc).__name__)
        status = 599
    return status, time.monotonic() - started


def _is_running(container: str) -> bool:
    result = stack.run_docker(["docker", "inspect", container, "--format", "{{.State.Running}}"], check=False)
    return result.stdout.strip() == "true"


def _driver_result(container: str) -> dict:
    lines = [line for line in stack.container_logs(container).splitlines() if line.startswith("{")]
    if not lines:
        pytest.fail("the burst driver printed no result line")
    return json.loads(lines[-1])


def _measure_burst(
    mode: str,
    compat: CompatSession,
    app: CompatApp,
    watcher: _StubWatcher,
    creds: Credentials,
    registry: SensitiveRegistry,
    net_client,
    cleanup: ExitStack,
) -> BurstSample:
    url = f"{_APP_ORIGIN_ON_NETWORK}{'/login' if mode == 'forms' else '/'}"
    first_seen = _wait_until(lambda: watcher.first_seen, 30, "the first cycle's requests reaching the stand-in")
    due = first_seen + CYCLE_INTERVAL_SECONDS
    _wait_until(
        lambda: parse_cycle_completions(stack.container_logs(app.name)),
        30,
        "the first cycle's completion line",
    )
    if mode == "basic":
        _switch_to_basic(app, creds, registry)

    # Control: the account name "nobody" never reaches the password check, so this is the no-hash pace.
    control = net_client.run(
        app.net, _client_args(url, mode, concurrency=BURST_CONCURRENCY, count=CONTROL_COUNT)
    )

    wait = due - BURST_LEAD_SECONDS - time.monotonic()
    assert wait > 0, f"the control run ended {-wait:.1f} s after the burst should have started"
    time.sleep(wait)
    driver = stack.start_client(
        compat.session,
        role=f"burst-{mode}",
        image=compat.image,
        network=app.net.network,
        ip=app.net.client_ip,
        script_args=_client_args(
            url, mode, concurrency=BURST_CONCURRENCY, duration=BURST_SECONDS, username=creds.username
        ),
    )
    cleanup.callback(stack.run_docker, ["docker", "rm", "-f", driver], check=False)

    health: list[tuple[int, float]] = []
    second_seen_at: float | None = None
    seen_while_running = False
    give_up = time.monotonic() + BURST_SECONDS + 60
    while True:
        round_started = time.monotonic()
        health.append(_time_health(app.direct_url))
        done = parse_cycle_completions(stack.container_logs(app.name))
        running = _is_running(driver)
        if second_seen_at is None and len(done) >= 2:
            second_seen_at = time.monotonic()
            seen_while_running = running
        if not running:
            break
        assert time.monotonic() < give_up, "the burst driver did not finish"
        time.sleep(max(0.0, 1.0 - (time.monotonic() - round_started)))

    exit_code = stack.wait_for_exit(driver, 30)
    result = _driver_result(driver)
    return BurstSample(
        stub_times=_stub_times(app.net.stub_url) or [],
        completions=parse_cycle_completions(stack.container_logs(app.name)),
        second_completion_seen_while_driver_ran=seen_while_running,
        seconds_from_due_to_second_completion=None if second_seen_at is None else second_seen_at - due,
        health=health,
        burst_statuses={str(code): int(count) for code, count in result["statuses"].items()},
        burst_errors=int(result["errors"]),
        burst_exit_code=exit_code,
        control_statuses={str(code): int(count) for code, count in control["statuses"].items()},
        control_elapsed=float(control["elapsed"]),
        wrong_credentials_status=str(flows.COUNTED) if mode == "forms" else "401",
    )


@pytest.mark.parametrize("mode", ["forms", "basic"])
def test_cycle_completes_on_time_during_sign_in_burst(
    mode: str,
    compat_stack: CompatSession,
    credentials: Credentials,
    sensitive_registry: SensitiveRegistry,
    net_client,
) -> None:
    """While real password checks (the configured account, a wrong password) are queued, the next scheduled search
    cycle starts on time and finishes with the same grade, and the health check keeps answering promptly."""
    with ExitStack() as cleanup:
        net = cleanup.enter_context(open_net(compat_stack))
        watcher = _StubWatcher(net.stub_url)
        watcher.start()
        cleanup.callback(watcher.stop)
        # The driver's own address is the one trusted peer, so each attempt can carry its own forwarded address.
        app = cleanup.enter_context(
            open_app_on(
                compat_stack,
                net,
                credentials,
                sensitive_registry,
                trusted=False,
                trust_client=True,
                config_file=_BURST_FIXTURE,
            )
        )
        sample = _measure_burst(
            mode, compat_stack, app, watcher, credentials, sensitive_registry, net_client, cleanup
        )
    cycles_gap = None
    if len(sample.stub_times) > 1:
        ordered = sorted(sample.stub_times)
        starts = [ordered[0]] + [b for a, b in zip(ordered, ordered[1:], strict=False) if b - a > 20]
        cycles_gap = starts[1] - starts[0] if len(starts) > 1 else None
    times = sorted(seconds for _, seconds in sample.health)
    logger.info(
        "burst[{mode}]: cycle gap {gap}, completions {done}, due-to-completion {late}, health median {med:.3f} s "
        "worst {worst:.3f} s, burst answers {burst}, control {control} in {elapsed} s",
        mode=mode,
        gap=None if cycles_gap is None else round(cycles_gap, 2),
        done=sample.completions,
        late=sample.seconds_from_due_to_second_completion,
        med=times[len(times) // 2],
        worst=times[-1],
        burst=sample.burst_statuses,
        control=sample.control_statuses,
        elapsed=sample.control_elapsed,
    )
    problems = evaluate_burst(sample)
    assert not problems, "; ".join(problems)
