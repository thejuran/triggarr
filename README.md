<div align="center">

# Triggarr

[![CI](https://github.com/thejuran/triggarr/actions/workflows/ci.yml/badge.svg)](https://github.com/thejuran/triggarr/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/thejuran/triggarr)](https://github.com/thejuran/triggarr/releases)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue)](https://ghcr.io/thejuran/triggarr)
[![License](https://img.shields.io/github/license/thejuran/triggarr)](LICENSE)

**Radarr, Sonarr, and Lidarr never auto-search for missing or upgrade-eligible media — Triggarr does. Scheduled searches, closed-loop grab tracking, runs in Docker.**

</div>

![Triggarr dashboard showing app cards, grab rate stats, and live recent activity](docs/screenshots/dashboard.png)

## Quick Start

```yaml
# docker-compose.yml
services:
  triggarr:
    image: ghcr.io/thejuran/triggarr:latest
    container_name: triggarr
    environment:
      - PUID=1000
      - PGID=1000
    volumes:
      - triggarr_config:/config
    ports:
      - "127.0.0.1:8484:8484"
    restart: unless-stopped

volumes:
  triggarr_config:
```

Run `docker compose up -d`, then visit [http://localhost:8484](http://localhost:8484) to complete setup.

## Features

- **Radarr, Sonarr, and Lidarr** — movies, TV shows, and music albums
- Scheduled searches for missing and upgrade-eligible media
- Multi-instance support — run multiple instances of each app with independent schedules
- Tag-based filtering — scope searches to specific tags per instance; if a configured tag can't be found or the tag list can't be loaded, Triggarr skips that queue (zero searches) and shows a warning on the dashboard card until the tag resolves again. The other queue keeps running.
- Closed-loop tracking — polls *arr history to confirm what was actually grabbed
- Web dashboard with real-time connection status, grab effectiveness stats, and search history
- In-app changelog — see what's new without leaving the UI
- Browser-based config editor — no manual TOML editing needed
- Hard max limit to cap searches per cycle (safety ceiling)
- Persistent SQLite search history (survives restarts)
- Docker-first with PUID/PGID support, or standalone pip install

## How It Works

1. Triggarr reads `triggarr.toml` at startup and builds a schedule per instance
2. On each cycle, it queries the configured *arr app for missing and upgrade-eligible items
3. It triggers a search command for a configurable batch of those items
4. It polls *arr's history to track which searches resulted in a grabbed release (closed-loop)
5. Results appear on the web dashboard in real time; history is persisted in SQLite

### Search delivery limits

Triggarr makes a duplicate search unlikely, not impossible. It cannot always tell whether an app acted on a search command.

- **Unconfirmed searches.** When Triggarr sends a search command and cannot tell whether the app acted on it (the reply timed out, the connection dropped after sending, or the app or a proxy answered with a server error such as HTTP 500, 502, 503 or 504), it does not resend the command. It records the search as "unconfirmed". An unconfirmed command may or may not have run.
- **What happens next.** Triggarr keeps watching for a download for the normal tracking window. If a download appears, the search shows as grabbed. If not, it stays "unconfirmed" in History. The instance card shows how many commands in the last cycle were unconfirmed. An unconfirmed command does not count as a failure, and it does not count toward the grab rate unless a download is detected. The one exception is the repeated-error alert (Max Consecutive Failures). In a cycle with unconfirmed commands, any accepted command resets it; when no command was accepted, the cycle counts toward it if a search command definitely failed (the app rejected it outright, for example HTTP 400, or Triggarr could not connect even after its one retry), if the app answered search commands with server errors, if a configured tag isn't found, or if the app returned malformed data (including a malformed tag list). For server errors and queue problems the alert names what happened rather than saying the searches failed; a definite command failure is reported as a failed cycle. In such a cycle, a reply that timed out or a connection that dropped after the command was sent never counts toward it on its own, and neither does a tag list that could not be loaded at all (no usable reply). Cycles without unconfirmed commands keep the existing rule: a cycle graded Failed counts toward the alert, including one where the tag list could not be loaded.
- **If the instance is removed.** When you remove an instance while one of its searches is still unconfirmed and being watched, Triggarr stops watching it. History keeps showing it as "unconfirmed" rather than "Instance removed", and its tooltip says watching stopped because the instance was removed, so whether the search ran stays unknown. Triggarr never checks or credits it again, including to a new instance added under the same name. The same happens at startup to such a search left behind by an instance removed earlier.
- **When a command is sent again.** A command is sent a second time only when the request provably never left Triggarr (the connection could not be established). Any server-error reply is final for that command: it is not sent again.
- **What is still uncertain.** If the app starts a search but its reply is lost or replaced by a server error (for example HTTP 500 or 503, or a CDN-specific code such as 520-524), Triggarr records the search as unconfirmed and does not resend it, so it will not start a second search. The one case that could still repeat is the single resend after a connection failure: Triggarr treats that request as never sent, and if that judgment were wrong the app could run the search twice. Triggarr does not ask the app afterwards whether the command arrived.

## Install

### Docker (recommended)

```yaml
# docker-compose.yml
services:
  triggarr:
    image: ghcr.io/thejuran/triggarr:latest
    container_name: triggarr
    environment:
      - PUID=1000    # Your user ID (run `id -u` to find)
      - PGID=1000    # Your group ID (run `id -g` to find)
    volumes:
      - triggarr_config:/config
    ports:
      - "127.0.0.1:8484:8484"  # Localhost only -- use Tailscale or reverse proxy for remote access
    cap_drop:
      - ALL
    cap_add:
      - CHOWN
      - DAC_OVERRIDE
      - FOWNER
      - SETUID
      - SETGID
    stop_grace_period: 90s  # > TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT (default 60s)
    restart: unless-stopped

volumes:
  triggarr_config:
```

Run `docker compose up -d`, then visit [http://localhost:8484](http://localhost:8484) to complete first-run account setup and configure your Radarr, Sonarr, and/or Lidarr connections.

The `stop_grace_period: 90s` setting gives the in-process search-cycle drain (default 60s, configurable via the `TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT` environment variable) time to complete before Docker sends SIGKILL. If you run Triggarr with `docker run` directly (no compose), pass `--stop-timeout 90`.

The drain timeout is also a persisted config field (`general.shutdown_drain_timeout`, settable in the Settings UI, default 60 s, minimum 1 s). The `TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT` environment variable **overrides** the configured value when set — the config field is the default, the env var wins. Keep `stop_grace_period` (or `--stop-timeout`) greater than the effective drain timeout so Docker does not SIGKILL mid-drain.

When `TRIGGARR_CONFIG_DIR` is unset, Triggarr uses `/config`, so `triggarr.toml`, `state.json`, and `triggarr.db` live on the mounted volume. On an empty volume, the first run exits with code 1 after writing a default `triggarr.toml` — this is expected, not a crash. Docker's `restart: unless-stopped` brings the container back up automatically. Edit the config at `/config/triggarr.toml`, then visit [http://localhost:8484](http://localhost:8484) to complete setup.

### Standalone (pip)

Requires Python 3.11+. Install directly from a tagged release of the source repository:

```bash
pip install "git+https://github.com/thejuran/triggarr@vX.Y.Z"
```

Replace `vX.Y.Z` with the release tag you want (see the [releases page](https://github.com/thejuran/triggarr/releases)). From the next release on, GitHub releases publish the Docker image only; Python wheel/sdist files are no longer attached (earlier releases keep theirs).

Set an absolute config directory before starting Triggarr:

```bash
export TRIGGARR_CONFIG_DIR="$HOME/.config/triggarr"
mkdir -p "$TRIGGARR_CONFIG_DIR"
triggarr
```

Standalone installs store `triggarr.toml`, `state.json`, and `triggarr.db` in `TRIGGARR_CONFIG_DIR`. If the config file does not exist yet, the first `triggarr` run writes a default template and exits; run `triggarr` again, then visit [http://localhost:8484](http://localhost:8484) to complete setup and configure apps.

To run in the background, use a process manager like systemd, launchd, or supervisor. A minimal systemd unit:

```ini
# /etc/systemd/system/triggarr.service
[Unit]
Description=Triggarr
After=network.target

[Service]
Type=simple
User=triggarr
Environment=TRIGGARR_CONFIG_DIR=/var/lib/triggarr
StateDirectory=triggarr
ExecStart=/usr/local/bin/triggarr
Restart=on-failure
RestartSec=10
# Give the in-process search-cycle drain (default 60s, set via
# TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT) time to complete before SIGKILL.
TimeoutStopSec=90s

[Install]
WantedBy=multi-user.target
```

`StateDirectory=triggarr` instructs systemd to create and own `/var/lib/triggarr` before the service starts, so the first boot does not fail with a missing config directory.

## Configuration Reference

Runtime config lives in `${TRIGGARR_CONFIG_DIR}/triggarr.toml`; when `TRIGGARR_CONFIG_DIR` is unset, Triggarr uses `/config/triggarr.toml` for Docker compatibility. The config directory must be an absolute path and must be set before the Triggarr process starts.

You can edit settings from the web UI at [http://localhost:8484/settings](http://localhost:8484/settings) — changes are written to the TOML file and take effect immediately without restart. Each app type is a table of named instances, so use nested tables such as `[radarr.Default]` or `[sonarr.Anime]` rather than putting connection fields directly under the app name.

```toml
# Triggarr Configuration

[general]
# Log level: debug, info, warning, error
log_level = "info"

# Hard max items searched per app per cycle. 0 = unlimited.
# When set, the limit is split proportionally between missing and cutoff searches.
hard_max_per_cycle = 0

# Optional scheduler/API tuning defaults:
# request_timeout = 30.0
# page_size = 50
# max_history_rows = 1000
# tracking_window_minutes = 60
# skip_unreleased = true

# The web setup flow creates auth.username, auth.password_hash,
# auth.api_key, and auth.session_secret. Do not copy example secrets.
[auth]
method = "Forms"                   # Forms, Basic, External, or Disabled

[radarr.Default]
url = "http://radarr:7878"          # Radarr base URL
enabled = true
api_key = "<radarr-api-key>"        # From Radarr > Settings > General > API Key
search_interval = 30                # minutes between search cycles
search_missing_count = 5            # missing movies to search per cycle
search_cutoff_count = 5             # cutoff/upgrade movies to search per cycle
missing_tag = ""                    # optional tag filter; empty = all items
cutoff_tag = ""                     # optional tag filter; empty = all items

[radarr."4K"]
url = "http://radarr-4k:7878"
enabled = false
api_key = "<radarr-4k-api-key>"
search_interval = 60
search_missing_count = 3
search_cutoff_count = 3

[sonarr.Default]
url = "http://sonarr:8989"
enabled = true
api_key = "<sonarr-api-key>"
search_interval = 30
search_missing_count = 5
search_cutoff_count = 5
missing_tag = ""
cutoff_tag = ""

[lidarr.Default]
url = "http://lidarr:8686"
enabled = false
api_key = "<lidarr-api-key>"
search_interval = 30
search_missing_count = 5            # missing albums to search per cycle
search_cutoff_count = 5             # cutoff/upgrade albums to search per cycle
```

Startup-level environment variables such as `TRIGGARR_CONFIG_DIR`, `TRUSTED_PROXY_IPS`, and `ROOT_PATH` are read by the process before the TOML settings are loaded; they are not stored in `triggarr.toml`.

Triggarr does not support OpenTelemetry export. Setting `FASTAPI_OTEL_AUTO_CONFIGURE` or an OTLP endpoint such as `OTEL_EXPORTER_OTLP_ENDPOINT` does not stop Triggarr from starting, but nothing is exported. If `FASTAPI_OTEL_AUTO_CONFIGURE=true` is set together with an OTLP endpoint, FastAPI logs a one-time startup warning that automatic telemetry configuration failed; the rest of its text depends on the exporter and protocol settings. The warning is harmless, any OpenTelemetry extra it suggests is not supported, and unsetting `FASTAPI_OTEL_AUTO_CONFIGURE` silences it.

## Screenshots

![Triggarr dashboard showing app cards, grab rate stats, and live recent activity](docs/screenshots/dashboard.png)

![Search history with filter chips for app, queue type, outcome, and title search](docs/screenshots/history.png)

![Settings page with general options and per-instance configuration for Radarr, Sonarr, and Lidarr](docs/screenshots/settings.png)

## Security Model

Triggarr includes application authentication by default. A fresh config starts in setup mode; the first browser visit redirects to `/setup`, where you create the local username/password and receive a generated API key. After setup, protected browser routes require either a signed `triggarr_session` cookie or another configured auth method.

### Authentication modes

Configured in `[auth]` as `method`:

- `Forms` (default) — browser login page, bcrypt password hash, signed 30-day session cookie, logout, password change, and login rate limiting. Changing your password rotates the session secret, which signs you out of every other browser/device while keeping the current session active.
- `Basic` — HTTP Basic credentials are accepted and can establish the same signed session cookie. A Basic request may carry a body of at most 64 KiB and must not be chunked; a larger or chunked body gets 413 (use the returned session cookie or the API key for large uploads; see [SECURITY.md](SECURITY.md)).
- `External` — Triggarr bypasses local authentication because an upstream reverse proxy or SSO layer has already authenticated and authorized the user; enable it only after direct access to port 8484 is blocked and the proxy is the sole path to Triggarr. Upstream authentication and authorization must both be enforced by the proxy — do not enable External mode unless direct access to port 8484 is also blocked.
- `Disabled` — all routes are accessible without Triggarr auth and a warning is logged periodically. Prefer `External` for reverse-proxy deployments.

Requests may also authenticate with `X-Api-Key` when `auth.api_key` is set. The setup flow and security settings page generate API keys; do not paste real keys into examples or logs.

### What IS protected

- **Application routes** are deny-by-default after setup unless auth is `External` or `Disabled`
- **API keys and auth secrets** are stored as `SecretStr`, redacted from logs, and not exposed in normal settings HTML
- **Password hashes** use bcrypt, and session cookies are signed with a generated session secret that is rotated on password change (invalidating all other sessions)
- **Sign-in attempts** are rate-limited per client IP: 10 failed attempts per 5 minutes, counted separately for the login form and for HTTP Basic (see [SECURITY.md](SECURITY.md) for the details and limits)
- **Config file** is written with `0600` permissions (owner-read/write only)
- **Config secrets** in `triggarr.toml` are plaintext on disk; protect them with file permissions and volume security
- **Docker container** drops all capabilities except CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID
- **CSRF protection** via Origin/Referer checking on mutating requests
- **Security headers** include frame denial, MIME-sniffing prevention, same-origin referrer policy, and a restrictive Content Security Policy with a per-request `script-src` nonce (no `unsafe-inline`)
- **URL validation** rejects non-HTTP schemes and blocks SSRF attempts (see below)
- **Security hardening** via `no-new-privileges` applied after privilege setup in entrypoint when the host supports it

### URL validation and SSRF protection

URL inputs are validated against an allow-list of schemes (http and https) and a block-list of cloud-metadata endpoints and link-local IP literals. This validation runs both at config load (triggarr.toml at startup) and via the web settings form.

The precise net behavior, per the implementation in `triggarr/web/validation.py` and `triggarr/models/config.py`:

"Link-local / unspecified / multicast IP literals, and known cloud-metadata hostnames/IPs are blocked BOTH at config load (triggarr.toml at startup) AND via the web settings form. Loopback IP literals (127.0.0.1, ::1) are PERMITTED at config load (relaxed variant for same-host \*arr) and blocked ONLY by the web settings form. The DNS name `localhost` is a hostname, not an IP literal, so it is NOT resolved at validation time and is PERMITTED in BOTH paths (config load and web form) — like any other unresolved DNS hostname. Arbitrary DNS hostnames are NOT resolved at validation time and remain an accepted residual risk (DNS rebinding); network-layer egress controls are the mitigation. Config-load validation applies regardless of `enabled` — no loopback/private-LAN/localhost deployment breaks, but a configured-but-unsafe URL (link-local/metadata/non-http/malformed) will now fail at startup even if the instance is disabled."

### Recommendation

Keep the compose example's localhost bind (`127.0.0.1:8484:8484`) unless Triggarr is behind Tailscale, a VPN, or a reverse proxy. For proxy/SSO deployments, set `auth.method = "External"` only after confirming the proxy enforces authentication and authorization and is the sole path to Triggarr; keep port 8484 bound to localhost or firewalled from direct clients.

### Reverse Proxy

When running Triggarr behind a reverse proxy (Nginx, Caddy, Traefik, etc.), configure `TRUSTED_PROXY_IPS` so Uvicorn accepts forwarded client and scheme headers only from that proxy. Accepted `X-Forwarded-For` values set the client IP; accepted `X-Forwarded-Proto` values become the ASGI request scheme used by scheme-aware behavior such as Secure cookie emission. Without this, Triggarr sees the proxy/default client and protocol. Keep direct access to port 8484 blocked so clients cannot send proxy headers straight to Triggarr.

Tested example configurations are in [`docs/reverse-proxy/`](docs/reverse-proxy/), with a [guide](docs/reverse-proxy/README.md) that says what each file is for. The automated compatibility tests load these exact files in front of the built image and sign in through each one in a real browser over HTTPS. They were tested with nginx 1.31.10, Traefik 3.8.0 and Caddy 2.11.9, and there are variants for SWAG-style nginx (on port 443 and on any other port) and for a sub-path. Every setup needs four things:

- Forward the original Host header with its port. In nginx this is `proxy_set_header Host $http_host;`. Traefik and Caddy do it by default.
- Send the forwarded protocol (`X-Forwarded-Proto`) and the client address (`X-Forwarded-For`).
- Set `TRUSTED_PROXY_IPS` to the proxy's own address.
- For a sub-path, set `ROOT_PATH` and have the proxy remove the prefix.

If a proxy rewrites the Host header, which nginx does when the Host line is left out, the sign-in page loads but submitting the form answers "Forbidden", because the Host header no longer matches the address in the browser. Add the Host line from `docs/reverse-proxy/nginx.conf`. `X-Forwarded-Host` is not trusted and ignored by Triggarr, so setting it does not help.

> These are startup-level environment variables read directly by the process — they are not part of `triggarr.toml` and do not use the `TRIGGARR_` prefix.

| Environment Variable | Default | Description |
|---|---|---|
| `TRUSTED_PROXY_IPS` | `127.0.0.1` | Comma-separated list of trusted proxy IPs or CIDR subnets. Set this to the IP address or subnet of your reverse proxy. **Do not use `*`** — it allows any client to fake its apparent address, which lets it evade the sign-in rate limit. |
| `ROOT_PATH` | *(empty)* | URL path prefix when Triggarr is served under a subpath (e.g. `/triggarr`). Sets the ASGI `root_path` so links and assets resolve correctly. Links, forms and redirects are paths under this prefix. Your proxy must forward requests with this prefix removed (see the sub-path example below). |

**Example: Nginx reverse proxy on the same Docker network**

```yaml
services:
  triggarr:
    image: ghcr.io/thejuran/triggarr:latest
    container_name: triggarr
    environment:
      - PUID=1000
      - PGID=1000
      - TRUSTED_PROXY_IPS=172.18.0.1       # Example only: use the proxy container's address (see below), or the network subnet if every container on it is trusted
    volumes:
      - triggarr_config:/config
    ports:
      - "127.0.0.1:8484:8484"
    restart: unless-stopped
```

#### Proxy in another Docker container

When the proxy and Triggarr share a user-defined Docker network, Triggarr sees the proxy container's own address on that network, not the network's gateway. Find it with `docker network inspect <network>`: the output lists each container with its address. Set `TRUSTED_PROXY_IPS` to that address. If the proxy's address can change when it is recreated, you can use the network's subnet instead, but only when every container on that network is trusted, because every container in the range can then supply forwarded headers. Do not use the gateway address for a proxy that runs in a container.

If the proxy is not trusted, Triggarr sees every user as coming from the proxy. Browser sign-in, saving settings and signing out still work in that setup, because every address Triggarr writes into a page or a redirect is a path on the page's own origin. What stays degraded: all users share one sign-in limit, so ten failed attempts from anyone can lock everyone out for up to five minutes, and HTTPS is not detected, so the session cookie is not marked Secure. Listing your proxy in `TRUSTED_PROXY_IPS` is still the right setup, because it restores the Secure cookie and a separate sign-in limit for each person. When a request arrives with an `X-Forwarded-For` header from an address that is not trusted, Triggarr logs `untrusted_proxy_forwarded_headers` (at most once every five minutes per address); that line names the address that sent it. Add that address to `TRUSTED_PROXY_IPS` only if it is your own reverse proxy. If it is not your proxy, a client is sending forwarded headers directly; Triggarr already ignores them, and nothing should change. Separately, when someone signs in from an `https://` page and the request reaches Triggarr as plain HTTP, Triggarr logs `insecure_session_cookie`: the cookie it just set is not marked Secure, and the fix is the same, adding your proxy to `TRUSTED_PROXY_IPS`.

Do not set `TRUSTED_PROXY_IPS=*` to get around this. Any client can then fake its address, which lets it evade the sign-in rate limit and hides the real source of failed attempts.

#### Proxy on the Docker host

If your proxy runs on the Docker host (e.g. host-networked Nginx), set `TRUSTED_PROXY_IPS` to the address your proxy uses to reach Triggarr. For a container on the default bridge network that is usually the bridge gateway, which you can read with `docker network inspect bridge`.

**Example: subpath behind a reverse proxy**

```yaml
    environment:
      - TRUSTED_PROXY_IPS=172.18.0.1       # Example only: use your proxy's address, as described above
      - ROOT_PATH=/triggarr
```

Then configure your proxy to forward `/triggarr` to Triggarr's port 8484 with the prefix removed, so Triggarr receives `/login` and not `/triggarr/login`. With the prefix removed, sign-in, setup, password reset, the health check and static files work under the prefix, and redirects carry the prefix. Do not leave the prefix in the path. Tested sub-path files for nginx, Traefik and Caddy are `subpath-nginx.conf`, `subpath-traefik-dynamic.yml` and `subpath-Caddyfile` in [`docs/reverse-proxy/`](docs/reverse-proxy/).

When no proxy is configured, the default trust list (`127.0.0.1`) ensures forwarded headers are only honored from localhost.

### Synology NAS

Synology DSM ships a stripped-down `setpriv` that doesn't support `--no-new-privileges`. Triggarr detects this automatically and skips the flag — no configuration changes needed.

## Related Projects

- [**SeedSyncarr**](https://github.com/thejuran/seedsyncarr) — sync files from your seedbox to your local media server, integrated with Sonarr and Radarr. SeedSyncarr handles the download-to-sync side; Triggarr handles the search-to-trigger side.

## Contributing / Development

```bash
uv sync --extra dev                    # Install dependencies
uv run pytest tests/ -x -q             # Run tests
uv run ruff check triggarr/ tests/     # Lint
TAILWINDCSS_VERSION=v4.2.2 uv run tailwindcss -i triggarr/static/css/input.css -o triggarr/static/css/output.css --watch  # CSS dev
docker build -t triggarr:local .       # Local Docker build
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for branch conventions, commit style, and PR checklist.
