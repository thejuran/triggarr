# Changelog

## v2.14.0 (2026-12-01)

Reliability: Triggarr keeps your settings, saved state and search history correct when a disk write fails, a reply from your *arr app is lost, or startup or shutdown goes wrong partway.

There is no v2.13.0: the v2.13 work (CI and review process) reached users in v2.12.1.

* Features:

  * Unconfirmed searches. If Triggarr sends a search command and can't tell whether Radarr, Sonarr or Lidarr acted on it (the reply timed out, the connection dropped after sending, or the app or a proxy answered with a server error), it no longer sends the command again. The search is marked "unconfirmed" in History, and the instance card shows how many commands in the last cycle were unconfirmed. If a download shows up later, the search is credited as grabbed as usual. Unconfirmed commands never mark a cycle as Failed, though in a cycle where no command was accepted, server errors from the app still count toward the repeated-error alert (Max Consecutive Failures). A command that never left Triggarr because it could not connect is still retried once. See "What is still uncertain" in the README.

  * Removed instances' searches. When you remove a Radarr, Sonarr or Lidarr instance, its searches that were still waiting for a grab are marked "Instance removed". They stay in History, stop counting toward the pending-search limit, and are never credited to a new instance you add under the same name. A search that was still unconfirmed when its instance was removed keeps showing "unconfirmed", because whether it ran stays unknown.

* Fixes:

  * Removing an instance no longer half-applies if the settings file can't be saved. The instance stays and keeps working, and its row shows an error saying it was not removed.

  * A Save Settings from a browser tab opened before you added or removed an instance is now refused with a "Settings not saved" notice, instead of bringing back a removed instance or deleting one. A save rejected for a bad value now says so instead of looking successful. Instance names ending in `_` save correctly.

  * A damaged `state.json` no longer stops Triggarr from starting. Valid JSON that isn't an object (for example `[]`, `42` or `null`), bytes that aren't valid text, an impossibly long number, and extremely deep nesting now reset to default state with a warning, like malformed JSON already did. The bad file is kept as `state.json.corrupt` before the reset.

  * Database backups taken before an upgrade no longer pile up if the upgrade keeps failing and the container restarts in a loop. Triggarr keeps the original backup plus the 3 most recent.

  * If startup fails partway, Triggarr closes the database and connections it had opened and exits promptly instead of hanging. At shutdown, one connection that fails to close no longer stops the others from closing.

* Security:

  * The Docker image upgrades `libzstd1` (CVE-2026-124851). The image build fails if the fixed version is not installed.

* Upgrade notes:

  * On first start after upgrading, Triggarr marks every still-pending search that can no longer be matched to a configured instance as "Instance removed". That includes old searches from instances you removed before this release, and a few very old searches that predate instance IDs, even if their instance still exists. The log shows one line per app with how many it closed. No backup is taken for this step, and these searches age out of History normally.

  * Reload any Triggarr settings tab that was open before the upgrade. A save from it will otherwise be refused once.

  * Instance `id` values in `triggarr.toml` are managed by Triggarr. Don't edit or remove them by hand.

  * OpenTelemetry export is not supported. Setting `FASTAPI_OTEL_AUTO_CONFIGURE` or an OTLP endpoint does not stop Triggarr from starting, but nothing is exported (see the README).

* Internal:

  * CI now checks on the published image itself that Triggarr recovers from a state file that isn't a JSON object and from repeated failed upgrades. Each check was shown to fail when its fix is removed.

  * Dependency updates: loguru 0.8.0 (was 0.7.3), FastAPI 0.162.5 (was 0.162.4).

## v2.12.1 (2026-11-14)

Security updates for the Docker image and its dependencies, plus two small fixes to Refresh counts and the dashboard cards.

* Security:

  * `opentelemetry-api` updated to 1.45.2 (CVE-2026-126360). The v2.12.0 image contained 1.45.1, installed as a dependency of FastAPI.

  * The Docker image upgrades `zlib1g` (CVE-2026-76844, CVE-2026-85091). The image build fails if the fixed version is not installed.

* Fixes:

  * Refresh counts no longer marks an instance as disconnected when one record from Radarr, Sonarr or Lidarr is malformed. The bad record is skipped and logged, and the instance stays connected.

  * On a dashboard card with no failed searches, skipped-record and unevaluated rows are no longer labelled as failures: the card says "skipped record(s)" or "detail(s)". A red Failed card always says "failure reason(s)".

* Improvements:

  * The Docker image installs its Python dependencies from the project lockfile with hash checking, so the published image runs the same versions that were tested.

  * Dependency updates in the image: FastAPI 0.162.4 (v2.12.0 shipped 0.158.1), Starlette 1.10.0 (was 1.9.0), python-multipart 0.0.33 (was 0.0.32). Every other library in the image stays at the version v2.12.0 shipped.

* Upgrade notes:

  * Python wheel and sdist files are no longer attached to GitHub releases. The Docker image is the release deliverable.

* Internal:

  * Before publishing, the build pipeline starts the exact image it will publish, runs browser regression tests against it, and rejects a release tag that disagrees with the package version.

  * Image OS-package scanning, workflow linting and grouped dependency updates were added, and `:main`/`:dev` images are published without repository write permission.

## v2.12.0 (2026-10-21)

Search correctness and trustworthy feedback: Triggarr now searches only what you scoped it to, grades every cycle honestly, survives bad records from your *arr apps, and credits Sonarr grabs to the right search exactly once.

* Features:

  * Correct Sonarr grab attribution. A grab is credited only to a search for the same series and season, each grab counts once, ever, and each episode counts once. See "How Sonarr grab counts change" below.

  * Sonarr v5 support, verified on isolated v5 and v4 test instances. v5 grab history no longer names a grab's season, so Triggarr looks it up in Sonarr's episode data and never guesses. Multi-season packs and alternate episode ordering are covered by tests but not yet verified live.

  * Honest cycle outcomes. Each instance's last cycle is graded Success, Partial, Failed or Nothing needed on the dashboard.

  * Tag-scoped searches stay in scope. If a queue's tag can't be found, that queue is skipped rather than searching your whole library.

  * More robust cycles. One malformed record from Radarr, Sonarr or Lidarr no longer stops a cycle, and a Sonarr season is searched at most once per cycle.

  * Permanent instance IDs. Renaming an instance keeps its history and stats.

* Security:

  * Reset tokens never appear in the in-app log viewer, and *arr errors are always logged with secrets removed.

  * certifi updated to 2026.10.19 (PYSEC-2026-4320).

* Fixes:

  * The dashboard's connection indicator no longer re-requests itself in a loop.

  * The fourth stats card is titled "Average time to grab", which is what it always showed.

  * The version badge shows the real version again. v2.11.1 builds showed "v2.11.0" and offered v2.11.1 as an update.

* How Sonarr grab counts change:

  * Until now, Sonarr grab tracking ignored the season, so a grab for Season 3 could be credited to a search for Season 1 of the same show. It could also credit the same grab more than once, to more than one search or again on a later check. And it counted grab events rather than episodes, so an episode grabbed twice (for example a re-grabbed season pack) counted twice.

  * Your existing totals don't drop. Triggarr doesn't recalculate the past. Sonarr's lifetime "episodes found" and "upgraded" totals keep their current values and grow correctly from now on.

  * New Sonarr grabs will usually add up more slowly than before, because the over-counting has stopped, not because fewer episodes are found.

  * Sonarr stats that include pre-upgrade data are labeled. Grab rate, the lifetime episode total and average time to grab carry "Includes historical estimates" or "Lifetime — includes historical estimates". A note reads "Attribution corrected on <date>. Earlier results may include misattributed or double-counted grabs." Fresh installs see neither.

  * Searches still pending at upgrade time stop being tracked. They show "Legacy — tracking discontinued" in history and are left out of the grab rate from then on.

  * Radarr and Lidarr counting is unchanged; the season problem was Sonarr-only. Stats now follow the instance, not its name, so renaming an instance keeps its stats.

* Upgrade notes:

  * Tag-scoped queues no longer fall back to searching your whole library. If a queue's configured tag can't be found in Radarr, Sonarr, or Lidarr (for example a stale or mistyped tag name), or the tag list can't be loaded, Triggarr now skips that queue instead. The dashboard card names the skipped queue and the reason. A skipped queue that is turned on makes the cycle grade Failed, or Partial when the other queue got at least one search accepted. Only Failed cycles count toward the consecutive-failure alert; a Partial cycle resets it, so an instance that keeps skipping one queue while the other's searches are accepted will not raise that alert. After upgrading, check each instance's tags and fix or clear any tag that no longer exists. A tag you create in the *arr app is picked up on the next cycle.

  * Right after upgrading, the tag-scoped progress lines that use a saved scoped count — Missing on Radarr, Sonarr, and Lidarr cards, and Cutoff Unmet on Sonarr cards — show "—" instead of a number until the first search cycle or count refresh under this version. Counts saved by earlier versions can't be confirmed to match the queue's tag, so Triggarr doesn't display them. Radarr and Lidarr Cutoff Unmet lines keep showing their cutoff count.

  * Sonarr attribution correction changes the database to schema version 10 and writes a stable `id` into each instance in `triggarr.toml` on the first start after upgrading. The config directory must be writable for that start; if Triggarr cannot save the file, it logs why and does not start. Read-only config mounts and single-file bind mounts of `triggarr.toml` are not supported.

  * After this upgrade, recover from problems by deploying a newer build, not an older one. Do not start an older image against the upgraded database: it double-counts lifetime grabs and writes searches the corrected tracker cannot pick up again. Restoring the pre-upgrade database is an emergency-only step that loses history and tracking since the upgrade — see [Upgrading past Sonarr attribution](docs/operations/upgrade-sonarr-attribution-v10.md).

## v2.11.0 (2026-06-04)

Smarter search ordering — Triggarr now prioritizes items it has never searched before.

* Features:

  * Never-searched-first search queue — instead of walking each *arr's wanted/cutoff list with a blind position cursor, Triggarr now remembers which items it has already searched (per instance, per queue) and prioritizes never-tried items each cycle. When everything eligible has been searched, the pass completes and the cycle starts fresh. Newly-added items jump to the front automatically. A failed search still counts as "tried" so a single broken item can never starve the queue, and the per-card "X of N" progress on the dashboard now reflects real within-pass progress.

* Internal:

  * The integer search cursor (`missing_cursor`/`cutoff_cursor`) and the old batch-slicing helper were replaced by an ordered per-instance searched-log and a single pure dispatch function shared across Radarr, Sonarr, and Lidarr. Existing `state.json` files upgrade automatically — the legacy cursor keys are stripped on load, no manual migration needed. Behavior is unchanged on a cold start, and the count-only "Refresh counts" path remains fully independent of the search queue.

## v2.10.0 (2026-06-04)

Password recovery, per-card count refresh, and a configurable shutdown drain timeout.

* Features:

  * Password recovery flow — operators can now reset the admin password without SSH access. A "Forgot password?" link appears on the login page once initial setup is complete; a single-use, 15-minute token is written to the config directory (logged at startup, never returned over HTTP). Confirming the reset rotates the session secret and signs in automatically, invalidating all other active sessions.

  * Per-card count refresh — each app card now has a "Refresh counts" button that fetches current missing/cutoff counts from *arr and updates the dashboard without triggering a search cycle. Counts update instantly; last-searched time and the consecutive-failure counter are unchanged.

  * Configurable shutdown drain timeout — the graceful-shutdown drain (how long Triggarr waits for an in-flight search cycle to finish before forcing close) is now a persisted config field (`general.shutdown_drain_timeout`, settable in Settings, default 60 s, minimum 1 s). The `TRIGGARR_SHUTDOWN_DRAIN_TIMEOUT` environment variable overrides the configured value when set.

## v2.9.0 (2026-06-02)

Security hardening, a search-reliability fix, and a documentation overhaul.

* Security:

  * URL validation for *arr instances now applies at config-load time, not only when saving settings via the web UI. Cloud-metadata and link-local addresses are blocked on startup; loopback addresses are permitted for same-host deployments.

* Fixes:

  * Fixed the manual-search failure counter not incrementing or resetting after a manual cycle, which could prematurely pause a recovered instance or suppress its paused state when searches were triggered from the UI.

* Documentation:

  * Full README rewrite: benefit-led introduction, accurate Quick Start, corrected pip install and systemd unit instructions, tag-filtering fail-open behavior documented.
  * SECURITY.md updated to reflect v2.8/v2.8.1 hardening and clarify the at-rest plaintext credential caveat.

## v2.8.1 (2026-05-31)

Security patch release: password changes now invalidate other sessions.

* Security:

  * Changing your password now logs out all other active sessions. The session secret is rotated on every password change, so any other browser or device that was signed in is immediately signed out — the one you change it from stays logged in. This makes a password change an effective way to lock out a session you think may be compromised.

## v2.8.0 (2026-06-01)

Hardening & Observability — a reliability-focused release. Triggarr is now sturdier under load and failure, gives you a clearer at-a-glance picture of whether searches are actually working, and tightens security around the web UI. No changes to how you configure or run it.

* Features:

  * The dashboard now shows a "Last OK" time on each app card — the last time a search cycle actually completed successfully. If it's been too long (more than twice your search interval), the time turns amber so you can spot a silently stuck connection at a glance. It still shows even when an app is unreachable, which is exactly when you want to know.

* Improvements:

  * Tag lists are now cached for an hour instead of being re-fetched every single cycle, so tag-filtered searches put less load on Radarr/Sonarr/Lidarr. Saving an instance's settings refreshes its tags immediately.
  * Searches now keep running smoothly through unexpected hiccups instead of quietly stopping, and Triggarr now warns you in the log if the same app keeps failing cycle after cycle.
  * Shutdowns wait a little longer for an in-progress search to finish cleanly, and tell you which one was still running if it has to force-close.
  * The search history database now stays bounded even if download tracking gets stuck, so it can't quietly balloon over time.

* Security:

  * The web UI's content security policy is stricter (inline scripts are gone), reducing the browser-side attack surface.
  * Settings now reject an *arr URL that has an API key pasted into it, and flag a too-short or unsaved session secret on startup.
  * Login handling is more defensive against malformed credentials.

* Fixes:

  * Fixed a bug where saving Settings silently reset the General options (including "Skip Unreleased Movies") because the Save button wasn't tied to those fields. General settings now save correctly.

## v2.7.3 (2026-05-08)

Security patch release for a high-severity multipart parser advisory.

* Security:

  * Require `python-multipart>=0.0.27` to remediate GHSA-pp6c-gr5w-3c5g / CVE-2026-42561, a denial-of-service issue in multipart part header parsing.
  * Refresh `uv.lock` so locked installs resolve `python-multipart 0.0.27`.
  * Docker installs now enforce the patched dependency floor through `pyproject.toml`.

## v2.7.2 (2026-05-06)

Portable config directory and documentation refresh.

* Improvements:

  * Custom config directory deployments now behave more consistently, including migration marker handling.
  * Documentation now better reflects current Docker, pip, authentication, reverse proxy, and multi-instance configuration behavior.
  * Radarr, Sonarr, and Lidarr examples have been refreshed to match the current named-instance config format.
  * Reverse proxy guidance now more clearly explains `ROOT_PATH`, `TRUSTED_PROXY_IPS`, and secure cookie behavior.
  * Release automation has been tightened so container publishing only runs from successful main-branch CI.

* Fixes:

  * Fixed a config migration marker path issue when Triggarr is launched with a runtime config path.
  * Removed generated agent/runtime files from the source tree so releases stay cleaner.

## v2.7.1 (2026-04-18)

Dashboard Scale Refresh — pixel-exact port of the finalized AIDesigner artifact. Spacious header with vendored Phosphor icons, scaled stat cards, refined app cards with colored borders, card-based activity rail, updated log viewer, and cleaned-up favicon.

* Features:

  * Vendor Phosphor Icons locally (~144KB woff2, no CDN dependency) with new color tokens for app-type identity
  * Three-zone header with `py-4` padding, icon-paired nav at `text-[15px]`, `gap-6` center alignment, pipe-separated logout with sign-out icon, and Geist Mono version badge
  * "Connection Stable" status pill with pulsing green dot auto-refreshing every 30s via htmx
  * Stat cards scaled to 32px hero numbers with Phosphor icons per app type (chart-line-up / film-strip / television / music-notes / clock-countdown) and colored-dot subtitles
  * Grab Rate card: three horizontal per-app mini progress bars (Radarr orange, Sonarr blue, Lidarr green) with proportional fills
  * App cards: app-type colored left borders (orange / blue / green / red), sectioned header / body / footer layout, recessed Missing/Cutoff sub-cards, full-width Search Now with app-colored hover accent
  * Activity rail: card-based entries with speech bubble pointers, double-circle timeline dots, position-based opacity fading, font-mono app badges with colored dot indicators
  * Log viewer: Phosphor icon controls (terminal-window / pause / corners-out), "System Logs" title, TAILING border-container badge in font-mono, GRAB row highlighting, font-mono level filter with "Level: X" format
  * Cleaned SVG favicon master + regenerated raster bundle (16 / 32 / 180 / 192 / 512) — SVG-primary `<link>` with legacy fallbacks; 24×24 app icon rendered beside "Triggarr" logo text in header

* Fixes:

  * Close HDR-06 — favicon 16×16 white-dot anti-aliasing artifact (originally regressed Mar 11) eliminated by sourcing all rasters from the clean SVG master
  * Refresh stale `output.css` missing Phase 62 `--font-mono` alias (detected during milestone audit)

## v2.7.0 (2026-04-07)

* Features:

  * Add Lidarr support — search missing and upgrade-eligible albums, grab tracking, tag filtering
  * Lidarr instances configurable in settings UI with independent schedules and batch sizes
  * Dashboard shows Lidarr cards with health, queue sizes, and effectiveness stats
  * Search history includes Lidarr entries with per-instance filtering
  * Add in-app changelog — click the version in nav bar to see what's new

* Fixes:

  * Fix Lidarr tracking HTTP 400 — eventType must be integer (1), not string
  * Fix Lidarr badge in dashboard search log showing green instead of Sonarr blue
  * Fix redundant instance badge showing when instance name matches app name (case-insensitive)
  * Move add-instance forms outside main form to fix Save Settings button
  * Gate Docker build on tests and lint passing

## v2.5.2 (2026-03-13)

* Fixes:

  * Use preconfigured Jinja2 Environment for autoescape (security hardening)
  * Sync version string to v2.5.2

## v2.5.1 (2026-03-09)

* Fixes:

  * Change default port to 8484 (6868 conflicts with Profilarr)

## v2.5.0 (2026-03-09)

* Features:

  * Change default port from 8080 to 6868
  * CI: add main tag to all releases

* Fixes:

  * Upgrade Pygments to 2.20.0 (Dependabot security advisory)
  * Redact pydantic ValidationError from HTTP response (CodeQL finding)

## v2.4.1 (2026-03-09)

* Fixes:

  * Address all 42 code review findings from deep review

## v2.4.0 (2026-03-09)

* Features:

  * Add non-Docker pip install release support
  * Add TRUSTED_PROXY_IPS and ROOT_PATH reverse proxy configuration

## v2.3.1 (2026-03-08)

* Features:

  * Add total_items library count to dashboard cards
  * Show git hash for dev builds, semantic version for releases
  * Group version and update badge together in nav bar

* Fixes:

  * Replace ReDoS-vulnerable regex with str.split (security)
  * Resolve all 10 CodeQL security alerts
  * Prevent Sonarr episode stats double-counting on expired partials

## v2.3.0 (2026-03-08)

* Features:

  * Multi-instance support — configure multiple Radarr, Sonarr instances
  * Per-instance round-robin cursors with independent state
  * Tag name → ID resolution via *arr API for tag-based search filtering
  * Per-instance scoped observability in dashboard and search history
  * Version display in nav bar with GitHub update checker

* Fixes:

  * Apply 8 deep review fixes with passing tests

## v2.2.1 (2026-03-08)

* Fixes:

  * Allow missing/cutoff count of 0 in settings UI
  * Auto-create GitHub Release on tag push

## v2.2.0 (2026-03-08)

* Features:

  * Skip unreleased media filter with eligible counts and dashboard skip badges
  * Auto-migration from v2.1 config format

* Fixes:

  * Use per-item history endpoints for accurate grab tracking
  * Sonarr dashboard stats now use consistent episode units
  * Enable proxy_headers for HTTPS reverse proxy support

## v2.0.0 (2026-03-07)

* Features:

  * Closed-loop tracking — polls *arr history after searches, correlates grabs, updates outcomes
  * Outcome badges in search history (grabbed, partial, unresolved)
  * Grab effectiveness stats on dashboard
  * Rename from original project name to Triggarr

## v1.2.0 (2026-02-24)

* Features:

  * Search diagnostics and dashboard observability
  * History UI with filtering and pagination
  * SQLite persistence for search history

## v1.1.0 (2026-02-24)

* Features:

  * CI/CD pipeline with GitHub Actions
  * GHCR publishing with Docker multi-stage build
  * Hard max per-cycle cap
  * README documentation

## v1.0.0 (2026-02-24)

* Features:

  * Round-robin search engine with per-app cursors
  * Season-level Sonarr search
  * Dark theme web UI with FastAPI + htmx + Tailwind CSS v4
  * Settings editor with masked API keys
  * CSRF protection via Origin checking
  * Docker multi-stage build with PUID/PGID support
  * SSRF validation for configured URLs
