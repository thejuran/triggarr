# Phase 95: Compatibility Verification - Research

**Researched:** 2026-12-02
**Domain:** Built-image compatibility testing (Docker-based reverse-proxy matrix, Playwright browser flows, scheduler-under-load timing) plus a post-merge live production check
**Confidence:** MEDIUM-HIGH (repo facts verified by reading code and running docker locally; proxy config syntax and behaviors outside the repo are [ASSUMED] until the first CI run)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Carried forward (already decided, not re-discussed)**
- **Milestone D-04:** production is reached directly, not through a proxy. Re-confirm this read-only before choosing live checks (the `cloudflared` routes are managed remotely). If a proxy or tunnel to Triggarr now exists, choose the matching COMPAT-03 checks with the owner before running them. COMPAT-03 does not depend on this fact.
- **Phase 94 D-01..D-03, SA-01:** these protections are what this phase verifies stays compatible: the Basic-auth limit, wrong-username counting and the `Sec-Fetch-Site: cross-site` rejection. They are not re-opened here.
- **Phase 94 OD-3:** `browser-boundary` is a required CI job. Phase 95 settles any engine listed in `ENGINES_WITHOUT_CI_EVIDENCE` via COMPAT-01 in that engine.

**Proxy matrix permanence**
- **D-01:** the COMPAT-03 proxy matrix ships as a **required CI job that runs on every PR**, like `browser-boundary`. It is not one-time evidence and not release-only. It uses real proxy software (nginx, Traefik, Caddy and SWAG-style nginx) in containers against the built CI image. Proxy images are pinned by digest to keep flakes down. The job must not be path-filtered or skippable (the existing `test_required_jobs_no_skip.py` rule applies).

**Defects the matrix finds**
- **D-02:** reproduced defects follow the Phase 94 rules (94 D-04/D-05):
  - Anything exploitable, or anything that blocks sign-in in a supported setup, is always fixed in Phase 95.
  - Small, contained fixes are made here, each with a regression test that fails on the unfixed code.
  - A minor issue that needs a large change stops and goes to the owner, who chooses between fixing it now and sending it to the backlog.
  - Record which items were fixed and which went to the owner.
- **D-03:** a proxy setup that works once a standard proxy setting is applied counts as **supported**, provided that setting is documented and tested. Examples of standard settings: forwarding Host or `X-Forwarded-Proto`, stripping a sub-path prefix, setting `TRUSTED_PROXY_IPS`. Triggarr's code changes only when no reasonable proxy setting works, or when the proxy's default setup would be unsafe.

**Live production walkthrough (COMPAT-04)**
- **D-04:** **The owner logs in and Claude inspects.** Claude opens the owner's Chrome to the LAN URL through the browser extension, and the owner types the password. The password never passes through Claude: it is not typed by Claude, not put in env vars or commands, and not logged. Claude then checks the cookie flags over plain HTTP, makes the state-changing request, logs out, and confirms scheduled cycles continue. Each step is recorded with screenshots and results. Recorded evidence must not include cookie values or credentials.
- **D-05:** the live state-changing request is **saving Settings with no changes**. It is a real browser write through the cross-site and Origin protection, with no effect on the media apps. Do not trigger a manual search on production.
- **D-06:** **Claude redeploys after the owner says go.** Once #72, #75 and the Phase 95 PR are merged and the owner gives the go-ahead, Claude runs the standard `ssh nas 'cd /volume1/docker && sudo /usr/local/bin/docker compose pull triggarr && sudo /usr/local/bin/docker compose up -d triggarr'`. Before starting the walkthrough, Claude confirms the running image matches the merged `main` commit. Production reads are allowlist-only, and anything outside the plan is a stop-and-ask.

**Proxy documentation**
- **D-07:** **Ship tested example config files** in the repository: nginx, nginx with Host rewriting, Traefik, Caddy, SWAG-style nginx and sub-path. The CI matrix loads these exact files, so the docs cannot drift from what is tested. The README keeps a short Reverse Proxy section that links to them and names the proxy versions tested. Any proxy setting a setup needs (D-03) appears in its example file and the linked docs.

### Claude's Discretion
- Where the example configs live (for example `docs/reverse-proxy/`), how they are named, and how the README links to them. The existing README guidance on `TRUSTED_PROXY_IPS` and sub-paths must stay accurate.
- How HTTPS is provided in the matrix (for example self-signed certs generated in CI) so the Secure cookie flag can be checked.
- Which browser engine(s) run the matrix's browser-style login. Chromium is enough unless D-06 fallback rows need another engine.
- The pre-v2.15 hash fixture. Preferred: a settings file created by the released v2.14.0 image and committed as a fixture, never a live credential.
- How "a scheduled cycle completes on time during a sign-in burst" is staged (the existing `tests/harness/arr_stub.py` stack) and what timing tolerance is used. The tolerance should be justified in the plan.
- How the new CI job is split or combined with `image-smoke`/`browser-e2e`, as long as D-01 holds.
- Where the COMPAT-04 walkthrough record lives in the phase directory and what it looks like.

### Deferred Ideas (OUT OF SCOPE)
None. The discussion stayed within the phase scope.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| COMPAT-01 | Browser first-run setup, login, logout, password change and password reset on the built image, including a start from a pre-v2.15 settings file | Existing `browser-e2e` covers only setup/login/wrong-password/logout (4 tests in `tests/e2e/test_setup_login_logout.py`). **Password change and password reset have no browser test today** and must be added. The pre-v2.15 hash is plain bcrypt `$2b$12$` and the format did not change (see Legacy Hash). |
| COMPAT-02 | API-key without Origin/Referer, Basic 200/401+`WWW-Authenticate`, scheduled cycle on time during a sign-in burst | `tests/harness/stack.py`, `checks.py`, `arr_stub.py` provide a built-image stack. Needs a seeded config with `auth.method="Basic"` and a way to observe cycle timing (see Burst Staging). |
| COMPAT-03 | Real-server matrix: direct HTTP, nginx +/- Host rewriting, Traefik, Caddy, SWAG-style nginx, sub-path | New required CI job, proxies as pinned-digest containers driven by harness code; example configs under `docs/reverse-proxy/` loaded verbatim by the tests (D-07). |
| COMPAT-04 | After merge: re-confirm how production is reached, redeploy, recorded live walkthrough | Post-merge, non-autonomous plan; follows D-04..D-06 and the live-sandbox rules in memory (allowlist-only reads, stop-and-ask). |
</phase_requirements>

## Summary

Phase 95 adds almost no product code by design. Its work is (a) extending the built-image browser suite with the two flows it does not yet cover (password change, password reset) and a legacy-hash start, (b) a new required CI job that runs the COMPAT-02 and COMPAT-03 checks against the audited image, (c) a set of tested proxy example configs plus README changes, and (d) a post-merge live walkthrough. The strongest finding is a **probable real defect-or-documentation gap that the matrix will hit immediately**: Triggarr's Origin check compares the browser's `Origin` against the request `Host` header only (`triggarr/web/middleware.py::_same_origin`, deliberately ignoring `X-Forwarded-Host`, pinned by `test_trusted_proxy_forged_forwarded_host_is_not_trusted`). An nginx proxy with default settings sends `Host: triggarr:8484` (nginx's `$proxy_host`), so every browser form POST, including the login form, gets 403. That is the "nginx with Host rewriting" row. Under D-03 this is "supported once Host is forwarded", so the outcome is a documented required setting (`proxy_set_header Host $host`) and a test of both behaviors, not a code change, as long as the matrix confirms it.

A second likely finding: the standard SWAG `proxy.conf` sets `Host $host`, and nginx's `$host` carries **no port**. On a non-standard HTTPS port (for example 8443) the browser's Origin is `https://host:8443` while Host is `host`, which normalizes to port 443, so every POST is refused. The remedy is `$http_host`, which keeps the port. This also dictates how CI must publish the proxy ports (see Pitfall 2).

The R3, R7 and R11 rows from Phase 94 are settled by named matrix tests. R11 (`/login/` slash redirect, absolute Location from the Host header) is the only one still `needs deployment evidence`; the others are `reproduced` and already fixed, and the matrix only adds a "confirmed behind a real proxy" note. D-06 browser-engine fallback is not needed: `ENGINES_WITHOUT_CI_EVIDENCE` is empty and `browser-boundary` passed in CI with all three engines on PR #75.

**Primary recommendation:** Add one new required job `compat-matrix` (needs `docker`, loads the audited image, no path filter, listed in `ci-ready`) running a new `tests/compat/` pytest package that drives the image and pinned-digest nginx/Traefik/Caddy containers through the existing `tests/harness/stack.py` helpers (extended for env vars and network aliases). Extend `browser-e2e` for COMPAT-01. Test-first throughout: write each matrix row as a characterization test, record the observed behavior, and only then decide docs-only versus code fix (D-03).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| TLS termination, `X-Forwarded-Proto/For`, Host handling, prefix stripping | Reverse proxy (outside Triggarr) | -- | Triggarr only reads what the proxy and uvicorn deliver; D-03 says proxy settings are the user's job once documented |
| Client address and scheme resolution | uvicorn `ProxyHeadersMiddleware` (`forwarded_allow_ips` = `TRUSTED_PROXY_IPS`) | App (`request.client.host`, `request.url.scheme`) | `security.py::is_secure_request` must keep reading only the ASGI scheme, never headers |
| Origin / Sec-Fetch-Site check | API / Backend (`OriginCheckMiddleware`) | Browser (sends the headers) | Compares Origin to Host only; no forwarded-host trust |
| Rate limiting by client address | API / Backend (`rate_limit.py`) | uvicorn (supplies the address) | Result depends on trusted-proxy config |
| Session cookie Secure flag | API / Backend (`is_secure_request`) | Proxy (must send `X-Forwarded-Proto: https`) | |
| Off-loop bcrypt | API / Backend (`auth.py::_run_bounded`) | -- | Phase 93; COMPAT-02 verifies the scheduler is not starved |
| Scheduled search cycle | Backend (APScheduler on the same event loop) | Stub *arr (test double) | First run at startup, then every `search_interval` minutes (`scheduler.py` lines 984-990) |
| Test orchestration | CI runner (pytest + Docker CLI + Playwright) | -- | Same pattern as `browser-e2e` and `image-smoke` |
| Live production check | Owner's browser + `ssh nas` read-only | Claude (inspects) | D-04..D-06 |

## Standard Stack

### Core (no new Python dependencies)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| pytest + pytest-asyncio (asyncio_mode=auto) | locked in uv.lock | test runner | Project convention (CLAUDE.md) |
| playwright / pytest-playwright | 1.65.1 / 0.10.0 [VERIFIED: uv.lock] | real-browser login and POST through each proxy; reads `context.cookies()` for the Secure flag | Already used by `browser-e2e` and `browser-boundary` |
| httpx | 0.28.1 [VERIFIED: uv.lock] | non-browser clients (API key, Basic, raw login POST) with `verify=False` for the self-signed cert | Already a dependency |
| `tests/harness/stack.py`, `checks.py`, `arr_stub.py` | in repo | session-labelled Docker networks, volumes, containers, teardown | Reuse; extend `triggarr_run_args`/`start_triggarr` with `extra_env` and `network_alias` (today it has neither) |
| openssl CLI | on GitHub ubuntu runners [ASSUMED] | generate a throwaway self-signed cert with `subjectAltName` for `localhost` and `127.0.0.1` | `cryptography` and `trustme` are NOT in uv.lock; do not add a dependency for this |

### Proxy images (pinned by digest, D-01)
Digests resolved on 2026-12-02 with `docker buildx imagetools inspect` (multi-arch index digests) [VERIFIED: docker registry, run in this session]:

| Proxy | Tag at resolution | Version observed | Index digest |
|-------|------------------|------------------|--------------|
| nginx | `nginx:1-alpine` | nginx/1.31.10 [VERIFIED: ran container] | `sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae` |
| Traefik | `traefik:v3` | 3.8.0 [VERIFIED: ran container] | `sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17` |
| Caddy | `caddy:2-alpine` | not yet printed (the version command did not finish in this session; the planner's first task should record it) | `sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0` |

The planner must re-resolve these on the day of implementation and write `image@sha256:...` references in one Python constants module (`tests/compat/proxies.py`) together with a human-readable version comment. README "names the proxy versions tested" (D-07) should be generated from or checked against that same module by a test, so the docs cannot drift.

Dependabot's docker ecosystem only watches `Dockerfile`-style files in configured directories (`.github/dependabot.yml`), so digests in a Python constants module will not receive update PRs. Record a refresh procedure in the docs (or add a small scheduled-check later; out of scope here).

### SWAG-style nginx (no linuxserver/swag image)
SWAG's `proxy.conf` is distributed under GPL-3.0 [CITED: github.com/linuxserver/docker-swag, proxy.conf.sample header fetched 2026-12-02]. Do not copy it verbatim into this repo. Write an independent "SWAG-style" `nginx` config that sets the same effective directives. The directives that matter to Triggarr in SWAG's file are: `proxy_set_header Host $host;` (no port), `X-Forwarded-For $proxy_add_x_forwarded_for`, `X-Forwarded-Proto $scheme`, `X-Forwarded-Host $host`, `X-Real-IP $remote_addr`, `proxy_http_version 1.1`, `proxy_redirect http:// $scheme://`, plus SWAG subfolder confs using `set $upstream_app ...; proxy_pass $upstream_proto://$upstream_app:$upstream_port;` with `resolver.conf` (variable `proxy_pass` needs a `resolver`, Docker's embedded DNS `127.0.0.11`) [CITED: linuxserver/reverse-proxy-confs sonarr.subfolder.conf.sample]. Note that a variable `proxy_pass` without a URI does NOT strip the location prefix, so the sub-path variant needs an explicit `rewrite /triggarr(.*) $1 break;` [ASSUMED: standard nginx behavior, to be confirmed by the sub-path test].

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Driving proxies from Python harness (`docker run`) | docker compose in the workflow | Harness reuses session labels, teardown and per-test isolation already proven in `browser-e2e`; compose would need a second teardown path and cannot be parametrized per row. Use the harness. |
| `openssl` CLI | Caddy `tls internal` | Different TLS path per proxy would make the matrix uneven; one cert mounted into all four is simpler. |
| Linuxserver SWAG image | SWAG-style nginx | Locked by CONTEXT specifics (needs real domain and certs). |

**Installation:** none. No new Python or npm packages. Container images only (see table above).

**Version verification:** `uv.lock` read directly for Python packages; proxy versions by running the pinned images.

## Package Legitimacy Audit

No external Python/npm packages are added by this phase. The only new external artifacts are three official Docker Hub library images (`nginx`, `traefik`, `caddy`, all Docker Official Images) pinned by digest.

| Package | Registry | Age | Downloads | Source Repo | slopcheck | Disposition |
|---------|----------|-----|-----------|-------------|-----------|-------------|
| nginx | Docker Hub (official image) | years | very high | github.com/nginx/nginx | n/a (not a PyPI/npm package) | Approved (digest-pinned) |
| traefik | Docker Hub (official image) | years | very high | github.com/traefik/traefik | n/a | Approved (digest-pinned) |
| caddy | Docker Hub (official image) | years | very high | github.com/caddyserver/caddy | n/a | Approved (digest-pinned) |

**Packages removed due to slopcheck [SLOP] verdict:** none (slopcheck not applicable; no Python/npm packages recommended).
**Packages flagged as suspicious [SUS]:** none.

## Architecture Patterns

### System Architecture Diagram

```
 CI runner (pytest + Playwright Chromium + httpx)
        |
        |  one per-test or per-row docker network (session-labelled, torn down by stack.py)
        v
 [browser / httpx client on runner] --https://127.0.0.1:<port>--> [proxy container: nginx | traefik | caddy | swag-style]
        |                                                               | (config file = docs/reverse-proxy/<name> mounted read-only, verbatim)
        |                                                               | X-Forwarded-For/Proto, Host (kept or rewritten), prefix strip (sub-path row)
        |                                                               v
        |                                              [triggarr container, alias "triggarr":8484]
        |                                               env: TRUSTED_PROXY_IPS=<proxy IP or subnet>, ROOT_PATH=/triggarr (sub-path row)
        |                                               config volume seeded from fixture TOML (pre-set auth for fast login)
        |                                                               |
        |                                                               v
        |                                              [arr-stub container] (empty queues; counts API requests)
        |
        +--(second client = throwaway container on the same network, using the triggarr image's python + httpx)
              gives a second real source address for the rate-limiter-address check

 Direct row: runner --http://127.0.0.1:<published port>--> [triggarr container]  (no proxy; TRUSTED_PROXY_IPS default)
 COMPAT-02 row: runner --> [triggarr, auth.method=Basic or Forms] + burst of sign-ins + stub request timestamps
```

### Recommended Project Structure
```
docs/reverse-proxy/
├── README.md                 # what each file is, tested versions, required settings table
├── nginx.conf                # Host forwarded (Host $host / $http_host), X-Forwarded-*, TLS
├── nginx-host-rewrite.conf   # default nginx behavior (Host = $proxy_host); documents the 403 and the fix
├── traefik-static.yml, traefik-dynamic.yml
├── Caddyfile
├── swag-style.conf           # SWAG-style include set, written independently (GPL note)
└── subpath-nginx.conf        # prefix stripped; ROOT_PATH
tests/compat/
├── conftest.py               # imports the e2e hooks/fixtures by name (see Pitfall 8), cert fixture, proxy fixtures
├── proxies.py                # digest-pinned image refs + versions (single source of truth)
├── test_direct_and_apikey.py # COMPAT-02 (API key, Basic, burst)
├── test_matrix_<proxy>.py    # or one parametrized module: COMPAT-03
└── fixtures/                 # pre-v2.15 triggarr.toml (COMPAT-01) if shared
tests/e2e/test_password_change_reset.py   # COMPAT-01 additions (credential_pages)
tests/e2e/test_legacy_hash.py             # COMPAT-01 legacy-hash start
```
The exact location of the example configs is Claude's discretion (CONTEXT); `docs/reverse-proxy/` is the suggestion.

### Pattern 1: Characterize first, then classify (TDD, Phase 94 pattern)
**What:** For every matrix row write the test of the *documented* behavior. If it passes on unfixed code, it is a regression guard. If it fails, mark it strict-xfail (the Phase 94 convention, `pytest.mark.xfail(strict=True)`), record it in a Phase 95 verdict record, and then apply D-02/D-03: documented proxy setting (test both the broken default and the fixed config, no code change) versus a code fix (test must fail on unfixed code first).
**When to use:** all COMPAT-03 rows. This is where "test-first applies" in this phase.
**Why:** `tests/test_boundary_verdicts.py` already enforces row structure for 94-VERDICTS.md. Settling R3/R7/R11 means editing that table so that test keeps passing (R11 must stop being `needs deployment evidence` only if its evidence resolves to a real test).

### Pattern 2: Extend the harness, do not fork it
`stack.triggarr_run_args` builds the shipped-image `docker run` argv with no `-e` beyond PUID/PGID and no network alias. Add keyword-only `extra_env: Mapping[str, str] | None` and `network_alias: str | None` (default None preserves every existing call; `tests/test_ci_harness_stack.py` already tests this builder and must be extended test-first). Never mount host paths into the Triggarr container (existing rule: "the only mount is the named config volume"); proxy containers may bind-mount the example config directory read-only.

### Pattern 3: One real address per client
To see the limiter's address for two clients, use two real source IPs: the runner (appears to the proxy as the Docker bridge gateway for published ports) and a throwaway container on the same network. `docker run --rm --network <net> --entrypoint python <triggarr image> -c "<httpx script>"` works with no extra image, because httpx is in the shipped image's locked dependency set [ASSUMED: httpx is a runtime dependency; confirm with `docker run ... pip show httpx`]. Passing arguments to that script must be structured (argv), never string-interpolated shell.

### Anti-Patterns to Avoid
- **Spoofed `X-Forwarded-For` from the test client to simulate a second user.** Nginx appends to client-supplied XFF and uvicorn picks the rightmost untrusted entry, so it proves nothing and masks real behavior. Use real source addresses.
- **`TRUSTED_PROXY_IPS=*` in matrix rows.** README forbids it. The harness must resolve the proxy container's address (`docker inspect` format string for the network IP, allowlisted field) and set `TRUSTED_PROXY_IPS` to it, then test the untrusted case by omitting it.
- **Path-filtering or `if:` on the new job**; `test_required_jobs_no_skip.py` will reject it.
- **Reading `X-Forwarded-Proto` in app code** for cookie decisions (forbidden by `security.py`).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| TLS certs | a custom CA tool | `openssl req -x509 -newkey ec -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost,IP:127.0.0.1` via `subprocess.run([...])` with a fixed argv | One cert for all proxies; Chromium launched through Playwright with `ignore_https_errors=True` |
| Container lifecycle | new docker wrappers | `tests/harness/stack.py` (`run_docker`, `new_session`, `HarnessSession.teardown`, `stop_and_remove`) | Session labels and teardown are already proven; orphan cleanup |
| Browser credential-capture safety | new evidence handling | `credential_pages` marker, `SensitiveRegistry`, `scrub()` (tests/e2e/conftest.py, `tests/harness/artifact_scan.py`) | `test_e2e_capture_guard.py` / `test_e2e_secret_hygiene.py` enforce it |
| Seeding a settings file | hand-written bcrypt | `checks.complete_setup` against a v2.14.0 container once, committing the produced TOML | Guarantees a real pre-v2.15 hash |
| Scheduler observation | log scraping | stub request timestamps (extend `arr_stub.py`) | Logs are unstable; the stub is already the *arr |
| Proxy docs drift | prose-only docs | tests load `docs/reverse-proxy/*` verbatim (D-07) | The doc IS the test input |

**Key insight:** every piece of risk in this phase is configuration drift between what is documented and what a proxy actually sends. Using the documented files as test inputs removes that class of drift.

## Runtime State Inventory

Not a rename/refactor/migration phase. The only upgrade-shaped concern is the settings-file hash created before v2.15. Findings:

| Category | Items Found | Action Required |
|----------|-------------|-----------------|
| Stored data | `triggarr.toml` `[auth] password_hash` (bcrypt, `$2b$12$...`). `git diff v2.14.0 HEAD` touches only 8 files under `triggarr/` (`auth.py`, `__main__.py`, `disconnect.py`, `middleware.py`, `rate_limit.py`, `routes.py`, two templates); `triggarr/models/config.py` is unchanged and `hash_password`/`verify_password` still use `bcrypt.hashpw(..., gensalt(rounds=12))` [VERIFIED: git diff + auth.py read]. So the hash format and config schema are identical. | None to migrate. Add a regression test that a v2.14.0-produced file logs in on the new image. |
| Live service config | None for the matrix (CI only). Production: `cloudflared` routes managed remotely (D-04). | Read-only re-confirm in COMPAT-04. |
| OS-registered state | None. | None. |
| Secrets/env vars | `session_secret` and `api_key` live in the same TOML; an existing session cookie signed with the old secret should keep validating. | Optional extra assertion: a cookie minted by the v2.14.0 container is still accepted (do not store the cookie value; derive it in-test). |
| Build artifacts | None. | None. |

## Common Pitfalls

### Pitfall 1: nginx default Host rewriting makes every browser POST a 403 (the R7 matrix row)
**What goes wrong:** `proxy_pass http://triggarr:8484;` alone sends `Host: triggarr:8484` (nginx `$proxy_host`). Browser Origin is `https://example`. `_same_origin` compares Origin host and port to the Host header, so login POST returns 403 "Forbidden".
**Why it happens:** by design; `X-Forwarded-Host` is deliberately not trusted (R7 tests prove a forged one is ignored).
**How to avoid:** document `proxy_set_header Host $http_host;` (keeps the port; `$host` drops it, see Pitfall 2). Test both configs: Host-rewriting config -> POST 403 and the app logs `cross_site_request_blocked rule=origin`; Host-forwarding config -> login works. This is D-03 "supported with a documented setting", not a code change. Escalate to the owner only if the matrix shows the *default* setup is unsafe or no reasonable setting works.
**Warning signs:** 403 on `/login` POST while GET works; log line `cross_site_request_blocked`.

### Pitfall 2: SWAG `Host $host` drops the port, and CI port choice interacts with it
**What goes wrong:** with HTTPS on a non-standard port, Origin is `https://h:8443`; `Host $host` sends `h`; normalized Host port = 443; mismatch -> 403.
**How to avoid:** document `$http_host` for non-standard ports. For CI, either (a) publish the proxy on 443/80 on the runner (docker daemon runs as root, so binding low ports is fine on GitHub-hosted Ubuntu [ASSUMED]) so SWAG's `$host` row passes unmodified, and add an explicit non-standard-port row demonstrating the 403 and the `$http_host` fix, or (b) run every row on a published ephemeral port and treat `Host $host` as the documented-to-fail case. Recommendation: (b) for the nginx/Traefik/Caddy rows (Host forwarded with port) plus one explicit SWAG row on 443 if it binds; otherwise record the SWAG row as "documented limitation, `$http_host` required off port 443" with a test of both. Planner must decide after a first CI run shows whether 443 binds.
**Warning signs:** works on `:443`, fails on any other port.

### Pitfall 3: Traefik / Caddy trust of incoming forwarded headers
Traefik overwrites/ignores client `X-Forwarded-*` unless the entrypoint lists `forwardedHeaders.trustedIPs`; Caddy (v2) only passes through client `X-Forwarded-*` from `trusted_proxies`. The default for both is to set them itself, which is what the matrix wants. Do not add trust settings to the example files. [ASSUMED from memory of both projects' docs; the matrix's address assertions will confirm or refute.] Traefik `passHostHeader` defaults to true; set `false` only in the deliberate Host-rewrite variant if the planner wants a Traefik rewrite row.

### Pitfall 4: `TRUSTED_PROXY_IPS` must match the address Triggarr actually sees
Proxy container IP on a user-defined network (README says exactly this). In CI, resolve the IP after the proxy starts and start (or restart) Triggarr with it, or start Triggarr with the network subnet. Race: Docker IP assignment order; resolve the proxy first, then start Triggarr. Direct published-port access from the runner arrives from the bridge gateway, not from the proxy, which is fine for the direct row.

### Pitfall 5: Secure cookie only via HTTPS plus `X-Forwarded-Proto`
Secure is set only when `request.url.scheme == "https"`. Behind TLS-terminating proxies this requires (1) the proxy sending `X-Forwarded-Proto: https` and (2) the proxy address trusted. Test three states: trusted+https -> Secure; untrusted+https -> no Secure (documented in README); plain http -> no Secure. Verify with both the `Set-Cookie` header (httpx) and Playwright `context.cookies()[...]["secure"]`. Cookie values must never be printed or asserted by value (register them in `SensitiveRegistry`).

### Pitfall 6: R11 `/login/` slash redirect is a Starlette redirect using the Host header
Observed on a bare server: `307` with absolute `Location: http://127.0.0.1:<port>/login` (`test_slash_redirect_location_is_absolute_from_host`). Behind nginx with default `proxy_redirect default` the Location may be rewritten; with a Host-forwarding proxy and trusted `X-Forwarded-Proto` it should come out as the public `https://host/login`. Outcome is unknown until run; characterize first. If a documented Host/forwarding setting yields a correct redirect, R11 becomes `ruled out`; if no setting does and it breaks sign-in, it is a D-02 fix; if it merely affects a rarely typed URL it is minor (owner decision if large).

### Pitfall 7: Sub-path row
README: proxy must strip the prefix; app needs `ROOT_PATH=/triggarr`. Phase 94 recorded an unmarked observation: with the prefix left in the path, `/triggarr/health` returns 401 (`test_subpath_unstripped_prefix_observation`). The matrix row should (a) assert full login/POST/logout flow under `https://host/triggarr/` on nginx (and ideally Traefik StripPrefix and Caddy `handle_path`), (b) keep that unstripped observation documented. Cookie path is `/` so the cookie works for the prefix; watch for redirects that lose the prefix (R3 fixes) and for `next=` handling.

### Pitfall 8: Reusing the e2e conftest from a second test directory
Capture-safety hooks (`pytest_collection_finish`, `pytest_sessionfinish`) and fixtures live in `tests/e2e/conftest.py` and only apply under that directory. For `tests/compat/` import the hook functions and fixtures by name into `tests/compat/conftest.py` (pytest registers `pytest_*` names found in a conftest namespace) [MEDIUM: standard pytest behavior; verify with `test_e2e_capture_guard.py`-style probe]. Run credential-rendering tests with `--tracing off --screenshot off --video off` exactly like `browser-e2e`, in a separate pytest invocation from any capture-on run. Alternative: move shared pieces to `tests/e2e_support.py`; planner decides, but do not duplicate the scrub logic.

### Pitfall 9: Image identity and offline ordering
The job must `sha256sum -c`, `docker load`, compare `docker image inspect --format '{{.Id}}'` with `image-id.txt` exactly like `image-smoke`/`browser-e2e`, and the tests should call `stack.assert_image_identity` (D-30 pattern). Proxy images are pulled from Docker Hub at run time; anonymous pull rate limits on shared runner IPs can flake the job [ASSUMED]. Mitigation: pull each pinned digest once at job start with a bounded retry (a plain shell `for` loop, no `continue-on-error`, which the no-skip guard forbids).

### Pitfall 10: Burst tolerance and cost
bcrypt cost 12 is roughly 0.2-0.4 s per hash on CI hardware [ASSUMED]; `HASH_CONCURRENCY_MAX = 2`. A one-address burst hits the 10-attempt limiter (429s are cheap and hash nothing), so it does not load the hasher. See Burst Staging.

### Pitfall 11: Gitleaks and fixtures
The job `secrets` runs gitleaks over full history. A committed `triggarr.toml` fixture with `password_hash`, `api_key`, `session_secret` may trip `generic-api-key`. Generate obviously disposable values, and expect to add a fingerprint to `.gitleaksignore` (existing practice for test fixtures; entries are `commit:path:rule:line` and need the commit that adds the fixture, so add the ignore in a follow-up commit within the same PR once the SHA exists). Flag in the plan.

### Pitfall 12: Adding a required job touches many files
Wiring a new job into `ci-ready` requires coordinated edits (all tests-first via the existing guard tests): `.github/workflows/ci.yml` (job, `ci-ready.needs`, the inline `required = {...}` set), `tests/test_ci_gate.py::ALL_JOBS`, `tests/test_required_jobs_no_skip.py` (hard-coded mutation strings around lines 741 and 748, and `STEP_IF_ALLOWLIST` if an always-upload step is added), `tests/test_github_workflows.py` (add `compat-matrix` assertions modelled on the `browser-boundary` ones at lines 633-700), `.github/scripts/release-policy.cjs::REQUIRED_JOBS`, `.github/scripts/ci-job-consistency.cjs` (STEP_IF_ALLOWLIST at ~line 511 if applicable) and `.github/scripts/ci-job-consistency.test.cjs` (several literal job lists). Run `node --test .github/scripts/*.test.cjs` locally [ASSUMED command; check `package.json`/CI for the actual node test invocation]. Branch protection requires the single "CI ready" check, so no repo-settings change is needed [ASSUMED from `release-policy.cjs` listing `CI ready`].

## Code Examples

### Seeded config for Basic and legacy-hash runs (TOML shape from `AuthConfig`)
```toml
# Source: triggarr/models/config.py::AuthConfig (fields: method, username, password_hash, api_key, session_secret)
[auth]
method = "Basic"                    # "Forms" for COMPAT-01
username = "compat-admin"
password_hash = "$2b$12$...."       # produced by a v2.14.0 container, disposable password
api_key = "<32 hex chars, disposable>"
session_secret = "<disposable>"

[radarr.ci-stub]
url = "http://arr-stub:9696"
api_key = "ci-stub-key-not-a-secret"
enabled = true
search_interval = 1                 # minutes; first run is at startup, then every minute (scheduler.py:984-990)
```

### Producing the legacy fixture once (documented, repeatable)
```bash
# Run a released v2.14.0 container on a fresh volume seeded with tests/harness/fixtures/triggarr-ci.toml,
# complete /setup over HTTP (checks.complete_setup), then copy the resulting /config/triggarr.toml out.
# The committed copy must use a disposable password that appears only as a test constant.
docker pull ghcr.io/thejuran/triggarr:v2.14.0   # tag exists locally and in git (git tag: v2.14.0)
```
Because tests must not need the network or an old image at run time, commit the produced file; keep the generation steps in a docstring or `tests/compat/fixtures/README` so it can be regenerated.

### Matrix row skeleton (httpx, non-browser)
```python
# Sketch only; planner writes the real helpers. Secrets never printed or asserted by value.
resp = httpx.post(f"{base}/login", data={"username": u, "password": p}, verify=False,
                  headers={"Origin": base}, follow_redirects=False)
set_cookie = resp.headers.get_list("set-cookie")
assert any("triggarr_session=" in c and "secure" in c.lower() for c in set_cookie)   # https row
```

### Basic and API key checks (COMPAT-02)
```python
# Source: triggarr/web/middleware.py (X-Api-Key at line ~319; Basic challenge: 401 + WWW-Authenticate 'Basic realm="Triggarr"' at ~352)
r = httpx.post(f"{base}/settings", headers={"X-Api-Key": api_key})              # no Origin, no Referer -> allowed
b = httpx.get(f"{base}/", auth=(user, pw))                                      # 200
bad = httpx.get(f"{base}/", auth=(user, "wrong"))                               # 401 + WWW-Authenticate
assert bad.status_code == 401 and "basic" in bad.headers["www-authenticate"].lower()
```
(Pick a real API-key-protected route and a safe state-changing one; the planner should read `routes.py` for the exact endpoint and expected status so the test does not trigger a search.)

## Burst Staging (COMPAT-02, discretion item)

Design: container with `search_interval = 1`, `arr-stub` extended to record a monotonic timestamp per `/api/` request (small test-code change). First cycle fires at startup (T0), second at about T0 + 60 s.

1. Wait for the first cycle (stub timestamp t1).
2. Start a burst starting about 10 s before the expected second cycle and lasting past it: many concurrent wrong-password logins, plus Basic wrong-password requests.
3. The burst must actually reach bcrypt, otherwise it proves nothing: the per-address limiter returns 429 after 10 attempts without hashing. Use many source addresses, e.g. start this container with `TRUSTED_PROXY_IPS` set to the runner-visible bridge gateway or the test subnet and send varying `X-Forwarded-For` values from a trusted peer (test-only configuration, direct to the image; document why `*` is not needed because the trusted peer is explicit), or accept that the cheapest honest burst is limited and also assert `/health` latency. Recommendation: trusted peer + varying XFF (limiter table 10,000 addresses, 10 attempts each), burst size sized so total bcrypt work exceeds the cycle margin (for example 200 distinct addresses x 1 attempt on 2 hash slots is about 20-40 s of hashing).
4. Assertions: (a) second-cycle stub timestamp within `60 s +/- tolerance` of the first; (b) `/health` answered in under 1 s while the burst runs (this directly detects a blocked loop, and is more sensitive than the 60 s cycle); (c) sign-in requests in the burst return 401/429, never 5xx.
5. Tolerance: justify in the plan. Suggested 5 s: APScheduler interval jitter on an idle loop is well under 1 s; a bcrypt hash blocking the loop (the pre-Phase-93 defect) would delay by whole seconds per queued hash, so 5 s is both safe against CI noise and sensitive to the regression. Make the tolerance a named constant and record it with the evidence [ASSUMED numbers; calibrate on first CI runs and record them].

Alternative if wall time matters: the job budget is generous (browser-e2e is 20 min); one 2-3 minute test is fine.

## Live Production Check (COMPAT-04) rules gathered

- Runs only after the Phase 95 PR is merged (and #72, #75 merged first, in that order per verdict note (i) and memory); plan must be `autonomous: false`, post-merge. Owner says "go" before redeploy (D-06); never infer it.
- Redeploy command (CLAUDE.md global and D-06), absolute docker path only: `ssh nas 'cd /volume1/docker && sudo /usr/local/bin/docker compose pull triggarr && sudo /usr/local/bin/docker compose up -d triggarr'`. Production compose tracks `:main` on purpose (memory). Confirm the main-branch image has actually been published for the merge commit before pulling, then compare the running image's `org.opencontainers.image.revision` label (set by CI, ci.yml build step) to the merged commit via an allowlisted `docker inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}'`. Never print the whole `docker inspect` or container `Env` (the `cloudflared` container carries a tunnel token; the 81-08 password leak is the precedent).
- Re-confirm D-04 read-only: compose file has no proxy service, `triggarr` publishes 8484, cloudflared routes (remotely managed) do not point at 8484. Because routes are managed in Cloudflare, the container side cannot prove it; the plan should say what evidence is accepted (compose + listening ports + the owner's statement or the Cloudflare dashboard checked by the owner). If a proxy/tunnel now reaches Triggarr, stop and choose matching COMPAT-03 checks with the owner.
- Memory rules to put in the executor prompt verbatim: stop-and-ask on any setting outside the plan; allowlist-only reads of non-secret keys, never whole config files; owner runs sudo-requiring gates in the owner's own terminal; never run bm-sdk STATE/ROADMAP writers from executors; production reads must be structurally unable to search (a GET-only, path-allowlisted probe if any script is used).
- Password handling (D-04): owner types it in the extension-driven Chrome; Claude never types, stores, logs or passes it. Cookie flags observation without values: the Chrome extension cannot be assumed to read HttpOnly cookies. Suggested method: owner (or Claude) opens DevTools Application > Cookies and the screenshot is cropped to the Name, Path, HttpOnly, Secure and SameSite columns with the Value column hidden or masked [ASSUMED feasible; this is an open question]. Expected result over plain HTTP on the LAN: HttpOnly yes, SameSite Lax, Secure NO, path `/`.
- State-changing request (D-05): save Settings with no changes from the browser, then confirm acceptance (UI success state, and an allowlisted log read that shows no `cross_site_request_blocked`). Do not trigger Search Now.
- Scheduled cycles continue: confirm by an allowlisted read of cycle log lines or the dashboard's last-cycle timestamps over at least one interval, not by triggering one.
- Evidence record: `95-LIVE-WALKTHROUGH.md` in the phase directory (suggested), per-step result, screenshots with no cookie values or credentials, run/commit identifiers. It rides with the next substantive PR (no docs-only PRs, CLAUDE.md; `.planning/` needs `git add -f`, memory).
- `docs/owner-cli-acceptance.md` is approval transport only; it does not authorize any live action.

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| bcrypt on the event loop | bounded worker-thread hashing (`_run_bounded`, 2 slots) | Phase 93 | COMPAT-02 must prove the scheduler is not starved |
| No Basic limit, Origin string-compared | limiter, `_same_origin` normalizes case/default ports, `Sec-Fetch-Site: cross-site` refusal | Phase 94 | Matrix verifies these hold behind real proxies |
| Prose-only proxy docs | tested example configs loaded by CI | This phase (D-07) | Docs cannot drift |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `openssl` is present on GitHub ubuntu runners | Standard Stack | Cert fixture fails; fallback: generate with Python `ssl`-free approach is unavailable, so would need a small apt step or a container (`alpine/openssl`) |
| A2 | Binding host ports 80/443 works on GitHub-hosted runners via the docker daemon | Pitfall 2 | SWAG `$host` row must use the documented-limitation variant |
| A3 | Traefik and Caddy by default set (not trust) client `X-Forwarded-*` | Pitfall 3 | Address assertions fail; add config or document |
| A4 | SWAG-style sub-path needs an explicit `rewrite` to strip the prefix | Standard Stack | Sub-path row config differs |
| A5 | httpx is part of the shipped image's runtime deps (usable by a client container) | Pattern 3 | Need another client container image or host-side second address |
| A6 | Docker Hub anonymous pull limits may flake the job | Pitfall 9 | Retry loop unnecessary |
| A7 | bcrypt cost 12 ~ 0.2-0.4 s on CI, 5 s tolerance is both safe and sensitive | Burst Staging | Tolerance retuned after first runs |
| A8 | Cookie flags can be shown without values via a cropped DevTools Cookies screenshot | Live Production Check | Need an alternative evidence method; owner decision |
| A9 | `pytest_*` hook names imported into a conftest namespace are registered | Pitfall 8 | Use a shared support module instead |
| A10 | The branch-protection required check is only "CI ready" | Pitfall 12 | Repo settings need a manual update |
| A11 | nginx default `proxy_pass` sends `Host: $proxy_host` and results in 403 on browser POST | Pitfall 1 | Matrix test will show; row semantics change |

## Open Questions (RESOLVED)

All five questions are resolved by the locked decisions in 95-CONTEXT.md and the approach selected in the plans (plan revision of 2026-12-02). Nothing here is left for execution to decide.

1. **How far does the "default nginx" 403 go in the product story?**
   - Known: a default nginx proxy_pass sends a Host that the Origin check refuses; per D-03 a documented setting makes it supported.
   - **RESOLVED:** D-03 settles this and it is not put to the owner again. A setup that works once a standard, documented, tested proxy setting is applied counts as supported, and forwarding Host is one of the standard settings D-03 names. Plan 95-05 Task 2 pins what nginx's default does (the negative case, shipped as `nginx-host-rewrite.conf`), and plan 95-05 Task 1 proves the documented setting on the shipped `nginx.conf`. Plan 95-08 Task 1 records the outcome as `HOST_REWRITE_DEFAULT: document-setting` without a checkpoint. Plan 95-10 states the symptom ("Forbidden" on sign-in) and the fix in the guide and the README. Making Triggarr trust `X-Forwarded-Host` is out of scope for this phase and is not offered as an alternative anywhere. If the documented setting did not work, that would be a sign-in-blocking defect in a supported setup and a mandatory fix under D-02 (routed by plan 95-09), not an owner question.
2. **Can the SWAG row run on port 443 in CI?**
   - **RESOLVED:** it does not need to, and no fixed host port is bound (assumption A2 is not relied on). Every proxy listens on 443 inside its container and is published on a Docker-assigned loopback port. Plan 95-05 Task 3 covers both cases with shipped files: `swag-style.conf` (`Host $host`) is exercised as a standard-port deployment by a browser-style client that addresses the site as `https://localhost`, which is exact because `$host` never carries the port; the same file in a real browser on the non-standard published port is pinned as the negative case; and `swag-style-custom-port.conf` (`Host $http_host`), the corrected SWAG-style file itself, is loaded by the matrix as its own row and exercised in a real browser on the non-standard port (sign-in, saving Settings, sign-out, Secure cookie, cross-site refusal, slash redirect, per-client sign-in allowance). The row is declared in plan 95-03 Task 1 (`swag-style-custom-port` in `ROW_LAYOUT`); the CI job in plan 95-07 fixes no host port.
3. **Where does the matrix get a second client address for the limiter check?**
   - **RESOLVED:** a throwaway container started from the shipped image on the environment's own network at a fixed address (host 251 of that network's subnet), running `tests/harness/net_client.py`. That script uses the standard library only, so assumption A5 (httpx inside the image) is not needed. It is built in plan 95-01 Task 2 (`net_client.py`) and Task 1 (`client_run_args`, `run_client`, `start_client`); plan 95-03 Task 2 gives every environment its own network and client address (`EnvNet.client_ip`, `run_net_client`), and plan 95-03 Task 3 pins the expected sign-in limit sequences for shared and separate allowances before any row uses them.
4. **Cookie-flag evidence method for production without recording values** (A8).
   - **RESOLVED:** no developer-tools screenshot is taken, because that table shows the cookie's value. Plan 95-14 (context block "How the cookie's flags are shown without its value", used by its Task 3) shows HttpOnly by the session working while `document.cookie` does not contain `triggarr_session`, shows "not Secure" by the session working with `location.protocol` equal to `http:`, and records SameSite and Path from the owner's own reading of their browser, as text. This follows D-04 (recorded evidence must not include cookie values or credentials). Assumption A8 is replaced by this method.
5. **Does the `main`-tagged image get published automatically on merge, and when?**
   - **RESOLVED:** yes. `.github/workflows/release.yml` runs on `workflow_run` of the CI workflow, `types: [completed]`, `branches: [main]`, and publishes only when that CI run succeeded for a same-repository push to `main`; it then tags the image `main` (and `dev`). So the image exists some minutes after CI finishes on the merge commit, not at the moment of merge. Plan 95-13 Task 1 does not assume it: it requires a successful CI run and a successful release-workflow run for the exact deploy commit before any pull, and stops if the release run is missing. Plan 95-13 Task 3 then compares the running container's `org.opencontainers.image.revision` label with that commit and stops on a mismatch (D-06).

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Docker (local dev) | harness, proxies | yes | 29.9.3 (`docker info` OK) | none needed |
| Docker on CI runner | job | yes (existing jobs use it) | ubuntu-latest | -- |
| Docker Hub access for proxy images | matrix | yes locally (pulled traefik, resolved digests) | -- | retry loop; digests recorded |
| openssl | certs | yes locally (`/opt/homebrew/bin/openssl`); CI [ASSUMED] | -- | alpine/openssl container |
| Playwright Chromium | browser rows | installed by existing CI step pattern | pytest-playwright 0.10.0 | -- |
| `ssh nas` + passwordless docker | COMPAT-04 only | per global CLAUDE.md | -- | none; stop-and-ask |
| ghcr `v2.14.0` image | one-time fixture generation | image `v2.12.x` present locally; `v2.14.0` tag exists in git, pull required | -- | build from the `v2.14.0` tag |

**Missing dependencies with no fallback:** none identified for the automated work.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest (asyncio_mode=auto), pytest-playwright 0.10.0, httpx 0.28.1 |
| Config file | `pyproject.toml` (pytest section); e2e suites use their own conftests |
| Quick run command | `uv run pytest tests/ -x -q` (excludes `tests/e2e` and `tests/browser_boundary` by `collect_ignore`; confirm in `tests/conftest.py` for `tests/compat`, which must also be ignored by default because it needs Docker) |
| Full suite command | `uv run pytest tests/ -x -q` plus the Docker-backed suites below |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| COMPAT-01 | setup, login, logout on built image | e2e (browser) | `TRIGGARR_E2E_IMAGE=triggarr:ci-test EXPECTED_IMAGE_ID=$(cat image/image-id.txt) uv run pytest tests/e2e -m credential_pages --browser chromium --tracing off --screenshot off --video off` | yes (4 tests) |
| COMPAT-01 | password change in browser | e2e | same, new `tests/e2e/test_password_change_reset.py` | no, Wave 0 |
| COMPAT-01 | password reset in browser (token via `docker exec cat /config/reset-token.txt`, registered in `SensitiveRegistry`) | e2e | same | no, Wave 0 |
| COMPAT-01 | start from pre-v2.15 settings file, then login | e2e | same, new `tests/e2e/test_legacy_hash.py` + committed fixture | no, Wave 0 |
| COMPAT-01 | CI junit minimum counts raised (`browser-e2e` "Require a complete browser-suite result": credential min 6, pages min 1) | CI wiring | `uv run pytest tests/test_github_workflows.py -q` | needs update |
| COMPAT-02 | API key without Origin/Referer succeeds | built-image integration | `uv run pytest tests/compat/test_direct_and_apikey.py -q` (needs `TRIGGARR_E2E_IMAGE`/`EXPECTED_IMAGE_ID`) | no, Wave 0 |
| COMPAT-02 | Basic 200 valid, 401 + `WWW-Authenticate` invalid | same | same | no, Wave 0 |
| COMPAT-02 | cycle on time during burst; `/health` latency bound | same | same | no, Wave 0 (stub timestamps need extension of `arr_stub.py`) |
| COMPAT-03 | per proxy: browser login, state-changing POST, Secure flag over HTTPS, limiter address (trusted vs untrusted, two real sources) | matrix | `uv run pytest tests/compat -q --browser chromium --tracing off --screenshot off --video off` | no, Wave 0 |
| COMPAT-03 | sub-path login/POST/redirects under prefix; unstripped-prefix observation | matrix | same | no, Wave 0 |
| COMPAT-03 | example configs exist, are the files loaded by the tests, README names tested versions | unit | `uv run pytest tests/test_docs_accuracy.py tests/compat/test_docs_in_sync.py -q` | partially (docs accuracy exists) |
| COMPAT-03 | new job wired, not skippable, in `ci-ready` | unit | `uv run pytest tests/test_github_workflows.py tests/test_required_jobs_no_skip.py tests/test_ci_gate.py -q` and `node --test .github/scripts/` [ASSUMED] | update existing |
| 94 rows R3, R7, R11 | marked settled with evidence | unit | `uv run pytest tests/test_boundary_verdicts.py -q` | yes (must keep passing after edit) |
| COMPAT-04 | live walkthrough recorded | manual-only, post-merge, owner present | none (justification: needs production, owner's password, and the owner's browser) | n/a |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/test_ci_harness_stack.py tests/test_github_workflows.py tests/test_boundary_verdicts.py -x -q` (fast, no Docker) and `uv run ruff check triggarr/ tests/`.
- **Per wave merge:** `uv run pytest tests/ -x -q` plus a local Docker run of the compat/e2e suites against `triggarr:local` (`docker build -t triggarr:local .`, then set `TRIGGARR_E2E_IMAGE` and `EXPECTED_IMAGE_ID=$(docker image inspect triggarr:local --format '{{.Id}}')`).
- **Phase gate:** full suite green and all required CI jobs green on the PR head (compat-matrix, browser-e2e, browser-boundary, image-smoke), before `/bm:verify-work`.

### Wave 0 Gaps
- [ ] `tests/test_ci_harness_stack.py` extension (test-first) for `extra_env` and `network_alias` in `triggarr_run_args`.
- [ ] `tests/compat/` package: `conftest.py`, `proxies.py`, cert fixture, proxy runner fixtures, stub timestamp extension (`arr_stub.py`).
- [ ] Legacy fixture produced from v2.14.0 and committed; gitleaks handling (Pitfall 11).
- [ ] Example configs under `docs/reverse-proxy/` and README Reverse Proxy section rewrite.
- [ ] Workflow wiring and the guard-test edits listed in Pitfall 12.
- [ ] Update `tests/conftest.py` `collect_ignore` so `tests/compat` only runs via its own job or env switch (mirror the `browser_boundary` mechanism).

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes (login, Basic, API key, password change/reset flows are what is verified) | existing bcrypt + limiter; no new crypto |
| V3 Session Management | yes (cookie flags, logout clears) | `triggarr_session` HttpOnly, SameSite=Lax, Secure iff https scheme |
| V4 Access Control | yes (public path allowlist behind prefix) | `AuthMiddleware` |
| V5 Input Validation | limited | existing; matrix sends only well-formed requests |
| V6 Cryptography | no new use | never hand-roll; fixtures use disposable values |
| V14 Configuration | yes (proxy example configs, TLS, trust list) | documented `TRUSTED_PROXY_IPS`, never `*` |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Spoofed `X-Forwarded-For` to evade the sign-in limit | Spoofing / Elevation | trust only explicit proxy IPs; matrix asserts a trusted proxy's real client address wins and untrusted headers are ignored; never `*` |
| Cross-site POST with no Origin/Referer | Tampering (CSRF) | `Sec-Fetch-Site` rule + Origin/Host compare; matrix confirms same-origin proxied browser POST is allowed and cross-site is refused |
| Credentials or cookies in evidence (screenshots, traces, logs, junit, live walkthrough) | Information disclosure | `credential_pages` capture-off, `SensitiveRegistry`/`scrub()`, hygiene tests; live record has no values |
| Secrets in container logs/env during live checks | Information disclosure | allowlist-only reads; never print `docker inspect` Env or whole config |
| Example config encouraging unsafe setup (trusting `*`, exposing 8484) | Elevation | example files bind Triggarr only on the proxy's network; no `*` |
| TLS verification disabled in tests leaking into docs | Spoofing | `verify=False` only in test code against the throwaway cert; docs show real cert paths |

Plan-level CLAUDE.md rules also apply: never pass user input to `subprocess` without structured argv (all `docker`/`openssl` calls use argv lists and fixed or validated names, as `stack.py` does), no secrets hardcoded (fixture values are disposable and labelled as such), loguru only, SecretStr discipline unchanged (no product code change expected).

## Project Constraints (from CLAUDE.md)

- Python 3.11+, ruff (E, F, I, UP, B, SIM), line length 120; `uv run ruff check triggarr/ tests/`.
- SecretStr for API keys; `.get_secret_value()` only at HTTP client init; loguru with redacting sink (no print / stdlib logging) in any driver code; harness drivers already log through loguru.
- Atomic write-then-rename for config/state; Pydantic validation before any config write; TOML comments preserved in defaults.
- pytest-asyncio with `asyncio_mode=auto`.
- Deep review: offer `/deep-review` before pushing to main or tagging a release. After every BM code-review run, run the independent Codex pass on the exact checkpoint commit (read-only, fixed template, one retry), record every checkpoint per `docs/review-checkpoint-record.md`, classify the PR per `docs/review-classification-policy.md`; vibe-check only at HIGH risk, started automatically right after BM and Codex, trusted heads only.
- Feature branch, one PR per phase, no docs-only PRs, planning commits ride in the phase PR; batch pushes; do not weaken CI or push to main; never merge or approve acceptance on the owner's behalf; owner merges when told (single plain `gh pr merge --merge --match-head-commit`).
- `.planning/` is exclude-matched: use `git add -f`. Follow `docs/PLANNING-FORMAT.md` for STATE/ROADMAP edits; do not use words "await", "complete", "done" in an in-review status line (Roadmaps page regex). Executors commit on the phase branch, not worktrees.
- Merge main as a commit; run the publication gate before committing Codex evidence.
- Global rules: parameterized queries only; no user input to subprocess without structured args; never log sensitive data; resources released on every path; no floating promises/swallowed exceptions.
- Live-check rules (memory): stop-and-ask outside the approved list; allowlist-only reads; owner runs sudo gates; never bm-sdk STATE writers from executors; absolute `sudo /usr/local/bin/docker` only.

## Sources

### Primary (HIGH confidence)
- Repo code read directly: `triggarr/web/middleware.py`, `security.py`, `routes.py`, `auth.py`, `__main__.py`, `models/config.py`, `search/scheduler.py`; `.github/workflows/ci.yml`; `tests/harness/*`, `tests/e2e/*`, `tests/realserver.py`, `tests/browser_boundary/*`, `tests/test_boundary_*`, `tests/test_ci_gate.py`, `tests/test_required_jobs_no_skip.py`, `tests/test_github_workflows.py`; README Reverse Proxy section; Phase 94 `94-VERDICTS.md`, `94-HUMAN-UAT.md`.
- `git diff v2.14.0 HEAD --stat -- triggarr` (hash-format and config-model unchanged).
- Local `docker buildx imagetools inspect` and `docker run ... version` (nginx 1.31.10, Traefik 3.8.0, digests).
- `uv.lock` (playwright 1.65.1, pytest-playwright 0.10.0, httpx 0.28.1, bcrypt 5.0.0; no cryptography or trustme).

### Secondary (MEDIUM confidence)
- linuxserver/docker-swag `proxy.conf.sample` (version 2026/10/20) and linuxserver/reverse-proxy-confs `sonarr.subfolder.conf.sample` (fetched 2026-12-02): directive set and subfolder pattern; both GPL-3.0.

### Tertiary (LOW confidence)
- Proxy default-behavior claims for Traefik, Caddy and nginx `$host`/`$proxy_host` handling come from training knowledge (assumptions A3, A4, A11); Context7 was not queried in this session. The first CI matrix run is the verification.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH for the in-repo pieces, MEDIUM for proxy image behavior (digests verified; config syntax not yet exercised).
- Architecture: HIGH for CI wiring and harness reuse, MEDIUM for the burst design and tolerance.
- Pitfalls: HIGH for the Origin/Host analysis (read from code), MEDIUM for proxy-specific behavior.

**Research date:** 2026-12-02
**Valid until:** 2026-12-16 for proxy digests/versions (re-resolve at implementation); repo findings valid until the branch changes.
