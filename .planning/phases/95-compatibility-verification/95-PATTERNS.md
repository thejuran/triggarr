# Phase 95: Compatibility Verification - Pattern Map

**Mapped:** 2026-12-02
**Files analyzed:** 24 new/modified files (plus 1 post-merge record)
**Analogs found:** 23 / 24 (the proxy example configs have no in-repo analog; README prose is the only close source)

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `tests/harness/stack.py` (add `extra_env`, `network_alias`, proxy-run builder) | utility (docker argv builder) | batch / request-response | itself: `triggarr_run_args` / `stub_run_args` (lines 134-220) | exact |
| `tests/test_ci_harness_stack.py` (extend, test-first) | test (unit, no Docker) | transform | itself, `test_triggarr_run_args_*` (lines 31-100) | exact |
| `tests/harness/arr_stub.py` (per-request timestamp) | utility (test double) | event-driven / request-response | itself: `_StubState.record_api_request` (lines 39-58, 102-134) | exact |
| `tests/compat/__init__.py`, `tests/compat/conftest.py` | config (pytest fixtures + hooks) | request-response | `tests/e2e/conftest.py` | exact |
| `tests/compat/proxies.py` (digest constants) | config | n/a | `tests/browser_boundary/engines.py` (constants module, `ENGINES_WITHOUT_CI_EVIDENCE`) | role-match |
| `tests/compat/test_direct_and_apikey.py` (COMPAT-02) | test (built-image integration) | request-response + timing | `tests/e2e/test_setup_login_logout.py` + `tests/harness/checks.py` | role-match |
| `tests/compat/test_matrix.py` (COMPAT-03, parametrized per proxy) | test (matrix, httpx + Playwright) | request-response | `tests/test_boundary_realserver.py` (assertions) + `tests/e2e` (browser) | role-match |
| `tests/compat/test_docs_in_sync.py` | test (unit) | transform | `tests/test_docs_accuracy.py`, `tests/test_boundary_verdicts.py` (reads docs as text) | role-match |
| `tests/compat/fixtures/triggarr-v2.14.0.toml` (+ regen README) | config (fixture) | file-I/O | `tests/harness/fixtures/triggarr-ci.toml` | exact |
| `tests/e2e/test_password_change_reset.py` | test (browser, credential_pages) | request-response | `tests/e2e/test_setup_login_logout.py` | exact |
| `tests/e2e/test_legacy_hash.py` | test (browser, credential_pages) | file-I/O + request-response | `tests/e2e/test_setup_login_logout.py` + `stack.seed_volume` | role-match |
| `tests/conftest.py` (`collect_ignore` for `compat`) | config | n/a | itself, lines 14-24 | exact |
| `docs/reverse-proxy/*` (nginx, nginx-host-rewrite, traefik, Caddyfile, swag-style, subpath, README) | config (docs + test input) | request-response | none in repo; README "Reverse Proxy" prose (lines 276-327) for agreement | no analog |
| `README.md` Reverse Proxy section | docs | n/a | itself, lines 276-327; guarded by `tests/test_docs_accuracy.py` | exact |
| `.github/workflows/ci.yml` new `compat-matrix` job + `ci-ready` | config (CI) | batch | `image-smoke` (249-286) + `browser-e2e` (288-355) + `browser-boundary` (388-416) | exact |
| `tests/test_github_workflows.py` (compat-matrix assertions) | test | transform | `_browser_boundary_job` tests (lines 633-700) | exact |
| `tests/test_ci_gate.py` (`ALL_JOBS`) | test | transform | itself, lines 19-30 | exact |
| `tests/test_required_jobs_no_skip.py` (mutation strings, `STEP_IF_ALLOWLIST`) | test | transform | itself, lines 105-125, 741-755 | exact |
| `.github/scripts/release-policy.cjs` (`REQUIRED_JOBS`) | config | n/a | itself, line 3 | exact |
| `.github/scripts/ci-job-consistency.cjs` (+ `.test.cjs`) | config/test | transform | itself, `STEP_IF_ALLOWLIST` line ~507; test lists lines 26-176 | exact |
| `.planning/phases/94-.../94-VERDICTS.md` rows R3, R7, R11 | docs (verdict table) | n/a | existing rows 18, 26, 30 | exact |
| `tests/test_boundary_verdicts.py` (only if row/evidence rules change) | test | transform | itself | exact |
| `.gitleaksignore` (fixture fingerprints, follow-up commit) | config | n/a | itself, header and entries lines 1-12 | exact |
| `.planning/phases/95-.../95-LIVE-WALKTHROUGH.md` (COMPAT-04, post-merge) | docs (evidence record) | n/a | `94-HUMAN-UAT.md` (named in RESEARCH) | role-match |

## Pattern Assignments

### `tests/harness/stack.py` (utility, argv builder)

**Analog:** itself. Add keyword-only `extra_env: Mapping[str, str] | None = None` and `network_alias: str | None = None`; defaults must keep every existing call and `test_ci_harness_stack.py` assertion identical.

**Current builder to extend** (lines 134-176):
```python
def triggarr_run_args(*, image, name, volume, network, session_id, publish_port=True) -> list[str]:
    args = ["docker", "run", "-d", "--name", name, "--label", f"{SESSION_LABEL}={session_id}", "--cap-drop", "ALL"]
    for cap in CAP_ADD:
        args += ["--cap-add", cap]
    puid, pgid = RUN_UID_GID.split(":")
    if publish_port:
        args += ["-p", f"127.0.0.1::{APP_PORT}"]
    args += ["-v", f"{volume}:/config", "-e", f"PUID={puid}", "-e", f"PGID={pgid}"]
    if network:
        args += ["--network", network]
    args.append(image)
    return args
```
Add `-e KEY=VALUE` pairs (sorted, for deterministic argv) before `args.append(image)`, and `--network-alias <alias>` right after `--network`. Keep the rule in the docstring: no entrypoint override, no privileged flag, only mount is the named volume (never a host path).

**Network alias precedent** (stub, lines 202-205): `"--network", network, "--network-alias", STUB_ALIAS`.

**Lifecycle pattern for a new proxy start helper** (copy `start_stub`, lines 370-395): record the container name on the session BEFORE `run_docker` (Phase 92 F001 comment), then read back the published port with `published_port(name, port)`:
```python
name = session.name(role)
args = stub_run_args(...)
session.record("container", name)
run_docker(args)
port = published_port(name, STUB_PORT)
return name, port
```
A proxy runner builder is a separate function (like `volume_helper_run_args`, lines 223-262, is separate "because the app under test must never get an entrypoint override"). Proxy containers MAY bind-mount `docs/reverse-proxy/` read-only; the Triggarr container may not. Use `-p 127.0.0.1::<port>` (ephemeral) and `_require_plain_file_name` (line 265) for any file name argument. Pin the image as `image@sha256:...` from `tests/compat/proxies.py`.

**Other helpers to reuse unchanged:** `new_session`, `create_network`, `create_volume`, `seed_volume(..., config_file=Path, dest_name=...)` (lines 295-329), `wait_for_http_health`, `assert_image_identity` (398-404), `exec_in` (481), `container_logs` (561), `stop_and_remove` (567), `published_port` (288). Resolving a container's network IP for `TRUSTED_PROXY_IPS` should go through `run_docker(["docker", "inspect", "--format", "<allowlisted go template>", name])` (never print full inspect).

---

### `tests/test_ci_harness_stack.py` (test, unit, no Docker)

**Analog:** itself (lines 31-100). Pattern: call the pure builder, assert on argv membership.
```python
args = stack.triggarr_run_args(
    image="triggarr:ci-test", name="triggarr-ci-smoke-abc123-app",
    volume="triggarr-ci-smoke-abc123-config", network="triggarr-ci-smoke-abc123-net", session_id="abc123",
)
assert args[:3] == ["docker", "run", "-d"]
assert args[-1] == "triggarr:ci-test"
assert "127.0.0.1::8484" in args
assert "PUID=1000" in args
```
Add test-first: `extra_env={"TRUSTED_PROXY_IPS": "172.18.0.5"}` yields `-e TRUSTED_PROXY_IPS=172.18.0.5`; `network_alias="triggarr"` yields `--network-alias triggarr`; defaults add neither; the existing `never_has_entrypoint_or_privileged` and `never_mounts_a_filesystem_path` tests must still pass with the new options; a proxy builder test asserts the digest-pinned image reference and read-only config mount.

---

### `tests/harness/arr_stub.py` (utility, event-driven test double)

**Analog:** itself. Extend `_StubState` (lines 39-58) to also record a monotonic timestamp per `/api/` request, and surface it in `/__control/state`.
```python
class _StubState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.up = True
        self.api_requests = 0
    def record_api_request(self) -> None:
        with self._lock:
            self.api_requests += 1
    def snapshot(self) -> tuple[bool, int]:
        with self._lock:
            return self.up, self.api_requests
```
`_handle_control_state_get` (lines 85-87) returns `{"up", "api_requests"}`; add the timestamps as an additive key so the existing `StubControl.state()` consumers (`tests/e2e/conftest.py` lines 154-157, `test_pill_polling.py`) are unaffected. Keep stdlib-only, keep `log_message` a no-op (T-82-07: never log request headers). Do not change `snapshot()`'s tuple shape without updating its callers (grep first).

---

### `tests/compat/conftest.py` (config, pytest fixtures and hooks)

**Analog:** `tests/e2e/conftest.py`. Do NOT duplicate scrub logic (RESEARCH Pitfall 8). Either import by name or hoist shared pieces to a support module that both conftests import.

**Hooks and fixtures to carry over by name** (e2e conftest lines 202-266, 274-330):
```python
def pytest_configure(config):            # registers credential_pages marker + config._e2e_sensitive_registry
def pytest_runtest_makereport(...)       # @pytest.hookimpl(wrapper=True), sets item.rep_<when>
def pytest_collection_finish(session):   # raises pytest.UsageError if credential_pages + any capture flag
def pytest_sessionfinish(session, exitstatus):  # scrub(Path(--output), registry.values)
@pytest.fixture(scope="session") def sensitive_registry(pytestconfig)
@pytest.fixture(scope="session") def e2e_image()    # pytest.fail (never skip) unless TRIGGARR_E2E_IMAGE and EXPECTED_IMAGE_ID; calls stack.assert_image_identity
@pytest.fixture(scope="session") def credentials(sensitive_registry)  # disposable password via secrets.token_urlsafe(18); registers STUB_API_KEY
```
**Session stack pattern** (lines 300-319): `new_session("...")` -> `create_network` -> `start_stub` -> `_wait_for_stub` inside `try/finally: session.teardown()`. Reuse `E2EStack`, `StubControl`, `_record_session` shapes or import them.

**Per-test container pattern** (lines 354-396): `create_volume` -> `seed_volume(config_file=<fixture>)` -> `start_triggarr(..., network=...)` -> `wait_for_http_health(timeout=30)`; on failure save redacted logs via `_save_container_logs`; teardown with `stack.stop_and_remove(name)` then `docker volume rm -f` (warn via loguru if it fails, never silent).

**Credential evidence rules:** register every cookie value, API key and reset token in `SensitiveRegistry` the moment it is read; never print or assert a secret by value. `Credentials.password` uses `field(repr=False)` so pytest tracebacks do not leak it.

---

### `tests/compat/proxies.py` (config, constants)

**Analog:** `tests/browser_boundary/engines.py` (`ENGINES`, `ENGINES_WITHOUT_CI_EVIDENCE`; imported by `tests/test_boundary_verdicts.py` line 14 so docs/tests cannot drift). Same idea: one module of truth, imported by both the matrix tests and `test_docs_in_sync.py`. Content (digests from RESEARCH, re-resolve on implementation day):
```python
NGINX = "nginx@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae"      # nginx 1.31.10 (nginx:1-alpine)
TRAEFIK = "traefik@sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17"   # Traefik 3.8.0 (traefik:v3)
CADDY = "caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"       # caddy:2-alpine, record version
```
Dependabot does not watch this module (`.github/dependabot.yml` is Dockerfile-directory based): record a refresh procedure in `docs/reverse-proxy/README.md`.

---

### `tests/compat/test_direct_and_apikey.py` (test, COMPAT-02)

**Analogs:** `tests/harness/checks.py` (stdlib HTTP helpers) and `tests/test_boundary_basic.py` / `tests/test_basic_rate_limit.py` (expected Basic behavior). Use httpx (locked 0.28.1), `verify=False` only against the throwaway cert.

**Harness helpers to call** (checks.py): `complete_setup(base, username, password) -> cookie`, `login`, `check_login_rejected`, `check_dashboard`, `check_protected_redirects_to_login`, `check_health`, `expect_failure(reason, fn, ...)`, constant `SESSION_COOKIE = "triggarr_session"`.

**Core shape (from RESEARCH, confirm routes in `routes.py` first; do not trigger a search):**
```python
r = httpx.post(f"{base}/settings", headers={"X-Api-Key": api_key})        # no Origin, no Referer
bad = httpx.get(f"{base}/", auth=(user, "wrong"))
assert bad.status_code == 401 and "basic" in bad.headers["www-authenticate"].lower()
```
**Seed config:** copy `tests/harness/fixtures/triggarr-ci.toml` and add `[auth]` (`method="Basic"`, `username`, `password_hash`, `api_key`, `session_secret`) plus `search_interval = 1` on `[radarr.ci-stub]`. All values disposable and labelled so.

**Burst test:** wait for stub timestamp t1 (first cycle runs at startup), burst with varying `X-Forwarded-For` from an explicitly trusted peer (set via the new `extra_env`, never `*`) so each attempt reaches bcrypt instead of the per-address 429; assert (a) second-cycle gap within `60 s +/- TOLERANCE` (named constant, justify in plan), (b) `/health` latency under 1 s during the burst, (c) burst responses are 401/429, never 5xx.

---

### `tests/compat/test_matrix.py` (test, COMPAT-03)

**Analogs:** assertions from `tests/test_boundary_realserver.py` (R3/R5/R7/R11 characterizations) and `tests/test_boundary_proxy.py` (R4a); browser flow from `tests/e2e/test_setup_login_logout.py`.

**Characterize-first marker convention** (test_boundary_realserver.py docstring lines 10-12): a reproduced defect is a test of the CORRECT behavior marked `xfail(strict=True, reason="REPRODUCED R<id>: ...")`; a test that passes today carries no marker. A documented-setting outcome (D-03) is tested both ways: broken default config -> 403 and log `cross_site_request_blocked`; documented config -> login works.

**Parametrization pattern** (parsers in boundary tests, `PARSERS = ("h11", "httptools")` with `@pytest.mark.parametrize("http", PARSERS)`): parametrize over proxy rows (`direct`, `nginx`, `nginx-host-rewrite`, `traefik`, `caddy`, `swag-style`, `subpath`), each loading its file from `docs/reverse-proxy/` verbatim.

**Sub-path helper to reuse** (`tests/realserver.py` lines 154-164):
```python
def proxied_path(url: str, prefix: str) -> str:
    """What a prefix-stripping reverse proxy forwards for a browser-visible root-relative address."""
```
**Existing behavior to keep asserted:** `test_slash_redirect_location_is_absolute_from_host` (R11), `test_subpath_unstripped_prefix_observation`, `test_client_addr_forwarded_host_does_not_change_origin_check` (forged `X-Forwarded-Host` is ignored; Origin is compared to Host only), `test_client_addr_trusted_proxy_browser_post_not_blocked`.

**Two real source addresses for the limiter** (no spoofed XFF): runner (bridge gateway) plus a throwaway container on the same network: `docker run --rm --network <net> --entrypoint python <image> -c ...` with structured argv, never shell-interpolated. Confirm httpx is in the shipped image first (A5).

**Secure-cookie states to test:** trusted+https -> Secure; untrusted+https -> no Secure; plain http -> no Secure. Check both `Set-Cookie` and Playwright `context.cookies()[..]["secure"]`; register cookie values in `SensitiveRegistry`, never assert them.

**Playwright against self-signed TLS:** `browser.new_context(ignore_https_errors=True)`; run with `--tracing off --screenshot off --video off` and the `credential_pages` marker.

---

### `tests/e2e/test_password_change_reset.py` and `tests/e2e/test_legacy_hash.py` (test, COMPAT-01)

**Analog:** `tests/e2e/test_setup_login_logout.py` (exact). Copy the module header, marker and fixtures.

**Imports and marker** (lines 13-22):
```python
from __future__ import annotations
import re
import pytest
from playwright.sync_api import Browser, Page, expect
from tests.e2e.conftest import Credentials, SensitiveRegistry, TriggarrContainer
pytestmark = pytest.mark.credential_pages
```
**Login + register-cookie pattern** (lines 88-96):
```python
page.goto(f"{admin_container.url}/login")
page.fill("#username", credentials.username)
page.fill("#password", credentials.password)
page.click("button[type=submit]")
expect(page).to_have_title("Dashboard - Triggarr")
for cookie in page.context.cookies():
    if cookie["name"] == "triggarr_session":
        sensitive_registry.register(cookie["value"])
```
**Logout and negative checks** (lines 115-121): `page.get_by_role("button", name="Logout").click()`, `expect(page).to_have_url(re.compile(r"/login$"))`, assert no `triggarr_session` cookie.

**Password change:** form posts to `POST /settings/password` (routes.py:2204). Server-side behavior already characterized in `tests/test_auth_routes.py` (`test_change_password_success` line 578, rotates session secret line 604, evicts other device line 677); the browser test asserts the user-visible outcome only. **Password reset:** routes `/reset/request` (2433/2456) and `/reset/confirm` (2443/2560); the token is in `/config/reset-token.txt` (routes.py ~2469) and is read via `stack.exec_in(...)` (e2e/conftest has no helper yet; add one) then immediately `sensitive_registry.register(token)`.

**Legacy-hash start:** a container built with `seed_volume(..., config_file=<committed v2.14.0 fixture>)` instead of `_CI_FIXTURE_PATH` (e2e conftest line 373 shows the call shape); login must succeed. Add an `admin_container`-like fixture variant rather than editing the existing one. The existing `admin_container` (lines 399-409) uses `checks.complete_setup` over HTTP.

**CI junit minimums:** `browser-e2e` step "Require a complete browser-suite result" has `checks = [("e2e-credential.xml", 6), ("e2e-pages.xml", 1)]` (ci.yml ~lines 326). Raise the credential minimum by the number of added credential tests and update the matching assertion in `tests/test_github_workflows.py`.

---

### `tests/compat/fixtures/triggarr-v2.14.0.toml` (config fixture)

**Analog:** `tests/harness/fixtures/triggarr-ci.toml` (header comment style, disposable values, `[radarr.ci-stub]` pointing at `http://arr-stub:9696` with `api_key = "ci-stub-key-not-a-secret"`). Generate once by running the `v2.14.0` image on a volume seeded with that fixture and calling `checks.complete_setup`, then copy `/config/triggarr.toml` out. Hash format unchanged since v2.14.0 (`bcrypt.hashpw(..., gensalt(rounds=12))`, `triggarr/models/config.py` untouched). Header comment must say disposable and give regeneration steps. Pitfall 11: gitleaks `generic-api-key` may flag it.

---

### `tests/conftest.py` (config, `collect_ignore`)

**Analog:** itself, lines 14-24. Mirror the pattern exactly:
```python
collect_ignore: list[str] = [] if os.environ.get("TRIGGARR_E2E_IMAGE") else ["e2e"]
if not os.environ.get("TRIGGARR_BROWSER_BOUNDARY"):
    collect_ignore.append("browser_boundary")
```
Add `compat` ignored unless `TRIGGARR_E2E_IMAGE` is set (same switch as e2e, since it needs the same image and Docker), keeping the "excluded from collection, never silently skipped" comment style (D-12). Note: `tests/compat/test_docs_in_sync.py` is a no-Docker unit test; either place it outside `tests/compat/` (for example `tests/test_compat_docs_in_sync.py`) so it runs in the default `test` job, or document why it is ignored by default. Recommend the former.

---

### `.github/workflows/ci.yml` (config, new `compat-matrix` job)

**Analogs:** `image-smoke` (image load) and `browser-e2e` (Playwright, credential vs pages invocations, junit gate); `browser-boundary` for the plain required-job shape.

**Image load block, copy verbatim** (lines 266-272 / 303-309):
```yaml
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          name: audited-image
          path: image
      - name: Verify and load audited image
        working-directory: image
        run: |
          sha256sum -c image.tar.sha256
          docker load -i image.tar
          test "$(docker image inspect triggarr:ci-test --format '{{.Id}}')" = "$(cat image-id.txt)"
```
**Job header and setup steps** (lines 288-302): `needs: [docker]`, `timeout-minutes` bounded (<= 20 as `browser-e2e`; the guard test pins an upper bound), `runs-on: ubuntu-latest`, pinned `actions/checkout`, `astral-sh/setup-uv`, `actions/setup-python` (3.13), `uv sync --locked --extra dev`, `uv run --no-sync playwright install --with-deps chromium`. Keep SHA-pinned actions; no `if:`, no `continue-on-error`, no `|| true`, no `paths` filter.

**Test invocation pattern** (lines 316-332): export `TRIGGARR_E2E_IMAGE: triggarr:ci-test`, set `EXPECTED_IMAGE_ID="$(cat image/image-id.txt)"`, run `uv run --no-sync pytest tests/compat -q -p no:cacheprovider --browser chromium --tracing off --screenshot off --video off --output compat-artifacts --junitxml compat.xml`. Include a "Require a complete result" step like the junit-minimum step (0 skipped/failures/errors, minimum test count).

**Proxy image pulls** (Pitfall 9): a plain shell `for` retry loop that pulls each pinned digest at job start; no `continue-on-error`. Read the digests from `tests.compat.proxies` rather than duplicating them in YAML (a second copy would drift).

**ci-ready wiring** (lines 451-464): add `compat-matrix` to `needs: [...]` AND to the inline `required = {...}` set; both must match exactly (`set(results) != required` fails otherwise).

**Optional upload step:** if an evidence upload is added, copy `browser-boundary`'s: `if: always()`, the single pinned `actions/upload-artifact@cf430e03...`, junit-only path, and add the `("compat-matrix", "<step name>", "always()")` entry to every STEP_IF_ALLOWLIST copy. Never upload traces/screenshots/directories.

---

### CI guard tests and scripts (must change together, tests first)

| File | Edit | Analog lines |
|------|------|--------------|
| `tests/test_ci_gate.py` | add `"compat-matrix"` to `ALL_JOBS` | 19-30 |
| `tests/test_github_workflows.py` | add `_compat_matrix_job()` and tests: no `if`, `timeout-minutes` bound, no `continue-on-error`, in `ci-ready.needs`, runs pytest once on `tests/compat`, forbidden strings absent (`|| true`, `continue-on-error`) | 633-700 |
| `tests/test_required_jobs_no_skip.py` | update hard-coded mutation strings (`"browser-boundary, os-scan, actionlint]"` and the long `needs:` literal) and `STEP_IF_ALLOWLIST` if an upload step is added | 105-125, 741-755 |
| `.github/scripts/release-policy.cjs` | add `'compat-matrix'` to `REQUIRED_JOBS` | line 3 |
| `.github/scripts/ci-job-consistency.cjs` | add allowlist entry only if an upload step exists | ~507-511 |
| `.github/scripts/ci-job-consistency.test.cjs` | update the literal job lists/`needs` strings and expected sets | 26-29, 62-94, 124-132, 163-176, 913-915 |

**Pattern to copy for the new workflow tests** (test_github_workflows.py lines 637-644):
```python
def test_browser_boundary_job_is_a_plain_required_job() -> None:
    job = _browser_boundary_job()
    assert "if" not in job
    assert job["timeout-minutes"] <= 20
    assert "continue-on-error" not in job
    assert "browser-boundary" in _ci_workflow()["jobs"]["ci-ready"]["needs"]
```
Run `uv run pytest tests/test_github_workflows.py tests/test_required_jobs_no_skip.py tests/test_ci_gate.py -q` and `node --test .github/scripts/*.test.cjs` (confirm the actual node invocation in the repo before documenting it).

---

### `docs/reverse-proxy/*` (config, no in-repo analog)

No existing proxy config exists in the repo. Use RESEARCH's directive list and the README guidance as the specification; each file is loaded verbatim by the tests (D-07).

**Settings the README already documents, which every file must agree with** (README 276-327): `TRUSTED_PROXY_IPS` is the proxy container's address on the shared network (not the gateway), never `*`; `ROOT_PATH=/triggarr` with the proxy stripping the prefix; direct port 8484 is not exposed.

**Directives per RESEARCH:** nginx Host-forwarding: `proxy_set_header Host $http_host;` (keeps port) plus `X-Forwarded-For $proxy_add_x_forwarded_for`, `X-Forwarded-Proto $scheme`; nginx-host-rewrite: default `$proxy_host`, expected 403 on browser POST (documented broken default); SWAG-style: independent write-up with `Host $host`, `X-Forwarded-Host`, `X-Real-IP`, `proxy_http_version 1.1`, `proxy_redirect`, variable `proxy_pass` with `resolver 127.0.0.11` and explicit `rewrite` for sub-path. Do NOT copy SWAG's GPL-3.0 `proxy.conf` verbatim. Traefik: no `forwardedHeaders.trustedIPs`; Caddy: no `trusted_proxies`; sub-path rows: Traefik `StripPrefix`, Caddy `handle_path`, nginx `rewrite`/trailing-slash `proxy_pass`. Example files use real cert paths, never test-only `verify=False` guidance.

---

### `README.md` Reverse Proxy section (docs)

**Analog:** itself (lines 276-327). Keep the existing subsections ("Proxy in another Docker container", "Proxy on the Docker host", "Example: subpath behind a reverse proxy") accurate and add a short links block to `docs/reverse-proxy/` naming the tested versions. Add the required settings: forward Host (`$http_host`), `X-Forwarded-Proto`, strip prefix. `tests/test_docs_accuracy.py` guards README claims; extend it or the new in-sync test so the README names exactly the versions in `tests/compat/proxies.py`.

---

### `94-VERDICTS.md` rows R3, R7, R11 (docs)

**Analog:** existing rows (lines 18, 26, 30). Row format is 6 cells enforced by `COLUMNS = ("row", "item", "verdict", "evidence", "settled_by", "resolution")` in `tests/test_boundary_verdicts.py`. Evidence cells must match `EVIDENCE_RE = tests/[\w/]+\.py::test_\w+` and resolve to a real test function (test at line 77), so the new `tests/compat/...::test_...` IDs must exist before the row is edited. R11 is the only row with verdict `needs deployment evidence` (settled_by `COMPAT-03 (nginx with Host rewriting)`, resolution `-`); `test_deployment_evidence_rows_name_a_phase_95_check` (line 91), `test_reproduced_rows_have_a_final_resolution` (103) and `test_sub_path_rows_exist` (180) constrain edits. `COMPAT_RE = COMPAT-0[1-4]`; `BOUNDARY_TESTS` globs only `tests/test_boundary_*.py` and `tests/test_basic_rate_limit.py`, so check whether `tests/compat/...` evidence paths resolve under the rule at line 77 before editing. Line 152 states "Phase 95, not yet observed": update it with the evidence. Run `uv run pytest tests/test_boundary_verdicts.py -q` after every edit.

---

### `.gitleaksignore`

**Analog:** itself. Entries are `<commit-sha>:<path>:generic-api-key:<line>` under a comment header "False-positive fingerprints (all generic-api-key, all confirmed test fixtures or doc prose)". The SHA must be the commit that adds the fixture, so add the entry in a follow-up commit within the same PR.

---

### `95-LIVE-WALKTHROUGH.md` (COMPAT-04, post-merge, `autonomous: false`)

**Analog:** `94-HUMAN-UAT.md` for step-per-result recording. Rules from CONTEXT/memory to copy into the executor prompt: owner types the password in the extension-driven Chrome; no cookie values or credentials in evidence; allowlist-only production reads; absolute `sudo /usr/local/bin/docker` only; never print whole `docker inspect` or container `Env`; save Settings with no changes as the state-changing request; no manual search on production; confirm image revision label matches merged `main` before starting. Needs `git add -f` under `.planning/` and rides with the next substantive PR.

## Shared Patterns

### Image identity and offline-ness
**Source:** `tests/e2e/conftest.py` lines 286-297 and `tests/harness/stack.py` lines 398-404
**Apply to:** every `tests/compat` fixture that starts the image
```python
image = os.environ.get("TRIGGARR_E2E_IMAGE"); expected_id = os.environ.get("EXPECTED_IMAGE_ID")
if not image or not expected_id:
    pytest.fail("... (D-30: the suite runs against the shipped image, never a rebuild)")
stack.assert_image_identity(image, expected_id)
```
Fail, never skip.

### Container lifecycle and teardown
**Source:** `tests/harness/stack.py` (`HarnessSession`, `record` before `run_docker`, `teardown`) and `tests/e2e/conftest.py` lines 300-319, 393-396
**Apply to:** every container, network and volume the matrix creates, including proxy and throwaway client containers. Record before running; session label `org.triggarr.ci.session`; teardown in `finally`.

### Secret hygiene in evidence
**Source:** `tests/e2e/conftest.py` (`SensitiveRegistry`, `scrub`, capture guard); `tests/harness/artifact_scan.py`; enforced by `tests/test_e2e_capture_guard.py` and `tests/test_e2e_secret_hygiene.py`
**Apply to:** all browser rows and any evidence/junit output. Register every cookie value, API key and reset token immediately; run credential pages with capture off; redact container logs before saving.

### Structured subprocess arguments
**Source:** `stack.run_docker` and argv builders (lists only, `_require_plain_file_name` for names)
**Apply to:** all `docker`, `openssl` and client-container invocations (global CLAUDE.md: no user input to subprocess without structured args). The cert fixture runs `openssl req -x509 -newkey ec -nodes -days 1 ...` via a fixed argv list with SAN `DNS:localhost,IP:127.0.0.1`.

### Characterize first, then classify
**Source:** `tests/test_boundary_realserver.py` docstring (lines 10-12), Phase 94 `xfail(strict=True, reason="REPRODUCED R<id>: ...")` convention
**Apply to:** every matrix row. A defect fix needs a regression test that fails on the unfixed code (D-02); a documented-setting outcome tests both the broken default and the fixed config (D-03).

### Logging
**Source:** project rule (loguru only; `logger.warning("...{name}...", name=...)` style in `tests/e2e/conftest.py` line 396)
**Apply to:** any new harness code. Never `print`/stdlib logging; never log secrets or cookie values.

### Trusted proxy discipline
**Source:** README 278-311; `triggarr/__main__.py` lines 29-33, 64, 80 (`TRUSTED_PROXY_IPS` default `127.0.0.1`, `*` warned)
**Apply to:** all proxy rows. Resolve the proxy container's network IP after it starts, then start Triggarr with `TRUSTED_PROXY_IPS=<that IP>`; test the untrusted case by omitting it; never use `*`. `security.py::is_secure_request` reads only the ASGI scheme; never read `X-Forwarded-Proto` in app code.

## Conventions

Derived by hand from the files read (the `gsd-tools verify conventions --derive` module was not run in this session; planner can rerun it with `--scope tests` if numeric shares are needed).

| Axis | Dominant | Share | Entropy | Status |
|------|----------|-------|---------|--------|
| File-name casing | snake_case (`test_boundary_realserver.py`, `arr_stub.py`); docs use kebab or UPPER (`94-VERDICTS.md`, `PLANNING-FORMAT.md`); CI fixture TOML is kebab (`triggarr-ci.toml`) | high in `tests/**/*.py` | low | named contract for Python; contested hotspot for non-Python fixtures and docs |
| Identifier casing | snake_case functions, PascalCase classes, UPPER_SNAKE constants | high | low | named contract |
| Export style | module-level public names, `from __future__ import annotations` in every test/harness module | high | low | named contract |
| Import style | absolute `tests.<pkg>` and `triggarr.<pkg>` imports, ruff-isort ordering | high | low | named contract |

**Contested hotspots (author's choice):** the CJS<->SDK dual resolver (`bin/lib/**` is CJS `module.exports`/`require`; `sdk/src/**` is ESM `export`/`import`) is the prototype intentional-contested split; each half is internally consistent per directory and contested only repo-wide, so match the directory's local style. For this phase the relevant analog is `.github/scripts/*.cjs` (CommonJS `require`/`module.exports`, `Object.freeze` constants); keep new edits there in the same style. Python test files stay ruff-clean (E, F, I, UP, B, SIM, line length 120).

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `docs/reverse-proxy/nginx*.conf`, `traefik-*.yml`, `Caddyfile`, `swag-style.conf`, `subpath-*` | config (proxy) | request-response | The repo ships no proxy configs; use RESEARCH directive list and README guidance, test input is the file itself |
| Throwaway second-client container for the limiter-address check | utility | request-response | No existing helper starts an ad-hoc client container; closest is `stack.volume_helper_run_args` (argv builder with `--entrypoint` allowlist) and `stub_run_args` (reuses the shipped image as a Python runner) |
| Self-signed cert generation fixture | utility | file-I/O | No cert code in the repo; `cryptography`/`trustme` are not in `uv.lock`, so use the `openssl` CLI via fixed argv |

## Metadata

**Analog search scope:** `tests/` (harness, e2e, browser_boundary, boundary and CI guard tests), `.github/workflows/ci.yml`, `.github/scripts/`, `README.md`, `triggarr/web/routes.py` (route list), `triggarr/__main__.py`, `.gitleaksignore`
**Files scanned:** about 30 read or grepped
**Pattern extraction date:** 2026-12-02
