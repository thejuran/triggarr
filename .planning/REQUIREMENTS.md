# Requirements: Triggarr v2.15 Authentication Safety & Responsiveness

**Defined:** 2026-11-30
**Core Value:** Reliably trigger searches in Radarr, Sonarr, and Lidarr for missing and upgrade-eligible media on a schedule, with closed-loop feedback — without exposing credentials or expanding attack surface.

**Sources:** the Authentication Safety & Responsiveness scope agreed in ROADMAP.md, the owner's scope confirmation and product decisions of 2026-11-30, and the v2.15 research in `.planning/research/` (SUMMARY.md, 2026-11-30).

**Standing rules for the whole milestone:**
- No new runtime package, no new auth mode, no new user-facing setting, no change to the bcrypt hash format or cost (12).
- Keep the single-process architecture; keep `BaseHTTPMiddleware` for the auth middleware.
- Evidence first: every fix lands with a regression test that fails on the unfixed code. Review items that do not reproduce are recorded as ruled out with their evidence, not silently dropped.
- Existing invariants hold: API keys and passwords never in logs, responses or HTML; SecretStr discipline; sanitized logging; config validated before every write.
- If any review finds an active credential exposure or exploitable bypass, its fix is pulled forward into its own early plan instead of waiting for its phase.

**Owner decisions recorded 2026-11-30:**
- D-01: Basic auth gets its own failed-attempt limit (RLIM-02).
- D-02: The username-timing difference is accepted and documented, not equalized (RLIM-03). Revisit if multi-user support is ever added.
- D-03: Cross-site browser requests are rejected by `Sec-Fetch-Site` now, following OWASP CSRF guidance, without waiting for a reproduced attack (BNDRY-02).
- D-04: The owner's own production deployment is reached directly, not through a reverse proxy. This fact only decides which live checks are possible after merge (COMPAT-04); it does not narrow what the milestone supports. Users run Triggarr both directly and behind reverse proxies (SWAG, Traefik, nginx, Caddy, sub-paths), and every requirement here applies to all supported deployments. Established 2026-11-30 by a read-only inspection: the `triggarr` container publishes port 8484 on the `docker_default` network, the compose file has no reverse-proxy service, and the only tunnel (`cloudflared`, host network) routes to other services, not to port 8484. Phase 95 re-confirms this before choosing live checks, because the tunnel's routes are managed remotely and can change.

## v1 Requirements

Requirements for this milestone. Each maps to exactly one roadmap phase.

### Password Hashing

- [ ] **HASH-01**: While a password is being checked or hashed (login, first-run setup, password change, password reset, Basic-auth request), other web requests and scheduled searches keep running.
  - Acceptance: a test that measures event-loop responsiveness (heartbeat or event-ordering, not absolute wall-clock thresholds) during a real cost-12 check fails on the pre-change code and passes after; a concurrent `/health` request completes while a login check is in progress.
- [ ] **HASH-02**: Sign-in results are unchanged by the move.
  - Acceptance: a password hash created before this milestone still verifies; new hashes keep the same format and cost; passwords longer than 72 bytes behave exactly as today on every path; wrong passwords are still rejected on every path; password change and reset keep their current protection against two concurrent changes (the existing lock scope and re-check are not weakened); the existing auth test suite passes unmodified.
- [ ] **HASH-03**: Only a small fixed number of password checks run at once (at most 2, fewer on a single-core host).
  - Extra requests wait their turn; they are not rejected because the check capacity is busy.
  - A slot stays occupied until its underlying hash operation has actually finished, even if the request that started it is cancelled or the client disconnects. A disconnect therefore cannot free a slot early and push more than the cap into concurrent hashing.
  - When the hash finishes, the slot is always released, so a cancelled or disconnected request never leaks a slot permanently.
  - Acceptance: tests show (a) never more than the cap running at once under a burst, (b) a cancelled request's slot remains occupied until its hash completes and is then released, (c) after a burst with disconnects, full capacity is available again.

### Sign-in Rate Limits

- [ ] **RLIM-01**: The login form allows at most 10 failed attempts per 5 minutes per client address, even when many wrong guesses arrive at the same moment.
  - Each attempt atomically reserves one unit of allowance before its password check starts (no other request can interleave between the allowance check and the reservation).
  - On success the attempt's own reservation is released; a success never erases other requests' failures or reservations. On failure the reservation is kept and counts as a failure for the window.
  - Reservations still in flight count against the allowance. A request that arrives when the remaining allowance is fully used by failures plus in-flight reservations is refused immediately with the existing "too many attempts" response, without running a password check. If an in-flight attempt then succeeds, its released unit becomes available again.
  - A reservation made before the check is kept as a failure if the request is cancelled or the client disconnects before the check result is known, so disconnecting cannot buy free guesses.
  - Acceptance: 25-30 concurrent wrong passwords from one address result in at most 10 password checks, with the rest refused; 9 failures, then a success, then a failure is not refused; the existing rate-limit unit tests pass.
- [x] **RLIM-02**: Basic-auth requests allow at most 10 failed attempts per 5 minutes per client address, on a counter separate from the login form's, with the same reservation rules as RLIM-01 (atomic reserve before check, release on success, keep on failure or cancellation, in-flight reservations count).
  - An ordinary wrong credential still gets 401 with `WWW-Authenticate: Basic realm="Triggarr"`.
  - Once limited, the client gets 429 with a `Retry-After` header giving the seconds until the oldest counted failure leaves the window.
  - Requests refused while limited do not run a password check and do not extend the lockout: the window is driven by recorded failures only.
  - A successful Basic sign-in still sets the session cookie as today.
  - Acceptance: tests show a Basic-auth flood cannot use up the login form's allowance and a login-form flood cannot use up Basic's; a limited client is unlocked when the window passes even if it kept retrying; ordinary failures stay 401.
- [x] **RLIM-03**: A wrong username uses up the same allowance as a wrong password, on both the login form and Basic auth. The timing difference between a wrong username (fast) and a right username with a wrong password (one hash) is accepted and documented.
  - Acceptance: tests show wrong-username attempts are counted and limited exactly like wrong-password attempts on both paths; the security documentation states that response timing can reveal whether a username is valid and that the app relies on the password being secret, not the username, and that this is revisited if multi-user support is added.

### Auth Boundaries

- [x] **BNDRY-01**: Each review item has a written verdict backed by tests: **reproduced**, **ruled out**, or **needs deployment evidence**.
  - Items: requests with no Origin/Referer; exempt-path matching; sub-path (`ROOT_PATH`) deployment; the client address used as the rate-limit key with and without a trusted proxy; cookie flags at every place a cookie is set or cleared; CSP on normal, error and middleware-generated responses.
  - The verdicts are written before any production change for these items, and checks that need a real server (sub-path, proxy headers, client address) run against a real uvicorn server, not only the in-process test client.
  - Acceptance: a verdict table exists in the phase directory with the test or evidence for each row; every reproduced defect has a regression test that fails on the unfixed code; any "needs deployment evidence" row names the Phase 95 check that settles it.
- [x] **BNDRY-02**: State-changing requests (POST, PUT, PATCH, DELETE) carrying `Sec-Fetch-Site: cross-site` are rejected with 403, including when Origin and Referer are both absent.
  - Requests that carry none of these headers (API-key scripts, Basic clients, curl) keep working; browsers are never identified by User-Agent.
  - Same-origin and same-site browser requests, including htmx requests, keep working.
  - Tested in Forms, Basic, External and Disabled auth modes, for API-key clients, and through a correctly configured trusted proxy.
  - The documentation states that a request missing all of these headers is a known limitation, not proof that the request is safe.
  - Acceptance: tests cover each mode with cross-site, same-origin, same-site and header-less requests; existing browser end-to-end tests pass.
- [ ] **BNDRY-03**: Legitimate browser access through a correctly configured reverse proxy is not wrongly rejected with 403.
  - The Origin check compares scheme, host and port exactly, after normalization (case-insensitive host, default port equal to an omitted port), instead of comparing raw strings.
  - Forwarded headers are honored only through uvicorn's explicitly trusted proxy list; app code never reads `X-Forwarded-*` headers itself and never trusts `X-Forwarded-Host`.
  - Acceptance: tests show a same-origin request with an explicit default port, mixed-case host, or a trusted proxy is accepted, and a foreign origin, including look-alike hosts, is rejected.
- [x] **BNDRY-04**: Paths that skip sign-in match exactly: a path is exempt only if it equals the exempt path or continues with `/` after it, as `/reset` already does.
  - A test pins the full list of routes reachable without signing in, so a new route cannot become public by accident.
  - If the sub-path (`ROOT_PATH`) defect reproduces, it is fixed: under a sub-path, sign-in, setup, reset, health and static files stay reachable without signing in, protected pages stay protected, and the post-login return address stays inside the app.
  - Acceptance: a probe matrix (for example `/loginx`, `/login/`, `/healthz`, `/static/../settings`, encoded and doubled slashes, `/resetx`) behaves as specified; the sub-path verdict is backed by a real-server test.
- [x] **BNDRY-05**: The documentation explains how to trust a reverse proxy that runs in another Docker container (setting the trusted proxy address to the proxy's address on the Docker network), and warns that trusting every address lets clients fake their address and evade the rate limit.
  - If the shared rate-limit bucket behind an untrusted proxy reproduces, the app logs a single warning when forwarded headers arrive from a peer that is not trusted. The warning never includes credentials or header values beyond the peer address.
  - Acceptance: the docs section exists; if the warning is added, a test shows it fires for an untrusted peer, stays quiet for a trusted one, and is rate-limited so it cannot flood the log.

### Compatibility

- [ ] **COMPAT-01**: Browser first-run setup, login, logout, password change and password reset work on the built image, using a password hash created before this milestone.
  - Acceptance: the existing browser end-to-end suite passes against the built image, plus a run that starts from a settings file whose hash predates v2.15.
- [ ] **COMPAT-02**: API-key and Basic clients keep working across every boundary this milestone changed, and scheduled search cycles keep running during a burst of sign-in attempts.
  - Acceptance: against the built image, API-key requests with no Origin/Referer succeed; Basic requests get 200 with valid credentials and 401 plus `WWW-Authenticate` with invalid ones; a scheduled cycle completes on time while a sign-in burst is in progress.
- [ ] **COMPAT-03**: Every supported way users reach Triggarr is verified against a real running server in automated tests: direct access over plain HTTP, nginx with and without Host rewriting, Traefik, Caddy, SWAG-style nginx, and a sub-path deployment. This matrix is the release guarantee for all users; it does not depend on how the owner's deployment is reached.
  - Acceptance: for each setup, browser-style login, a state-changing request, the Secure cookie flag over HTTPS, and the client address seen by the rate limiter behave as documented; any setup that needs a specific proxy setting has it written in the docs.
- [ ] **COMPAT-04**: After merge, the owner's production deployment is checked live as one real-world sample on top of COMPAT-03 (not a substitute for it, and not a definition of what is supported), following the repository's live-check rules.
  - First re-confirm how production is reached (D-04). If still direct, check login and logout, the cookie's flags over plain HTTP on the LAN, a state-changing request from the browser, and that scheduled cycles continue. If a proxy or tunnel to Triggarr now exists, choose the matching COMPAT-03 checks with the owner before running them.
  - Acceptance: a recorded walkthrough with results, and any defect found is fixed or recorded with an owner decision.

## Future Requirements

Deferred; tracked but not in this milestone's roadmap.

- **FUT-15**: Equal response time for wrong usernames and wrong passwords. Revisit if multi-user support is added (D-02).

## Out of Scope

| Feature | Reason |
|---------|--------|
| New sign-in modes, OAuth/SSO, 2FA, per-user lockout, CAPTCHA | Single-user app; milestone is hardening, not redesign |
| Cookie-based CSRF tokens | Origin/Referer plus `Sec-Fetch-Site` is sufficient alongside SameSite cookies (existing decision) |
| Treating `HX-Request` as CSRF protection | A header any script can send is not proof of same-origin |
| Identifying browsers by User-Agent | Spoofable and brittle (D-03) |
| Trusting `X-Forwarded-Host` or reading `X-Forwarded-*` in app code | Only uvicorn's explicit trusted-proxy path may honor forwarded headers |
| Auto-trusting private or Docker address ranges | Would let any container fake client addresses |
| New settings for proxies, origins or exempt paths | No speculative settings |
| Changing the bcrypt cost or algorithm, rehashing stored passwords | Would change sign-in results and stored data |
| Forcing the Secure cookie flag | Breaks plain-HTTP LAN access |
| CSP changes without the browser suite | htmx and the UI depend on the current policy |
| Caching Basic-auth verification results | Adds a credential cache for little gain |

## Traceability

Which phases cover which requirements. Filled during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| HASH-01 | Phase 93 | Pending |
| HASH-02 | Phase 93 | Pending |
| HASH-03 | Phase 93 | Pending |
| RLIM-01 | Phase 93 | Pending |
| RLIM-02 | Phase 94 | Complete |
| RLIM-03 | Phase 94 | Complete |
| BNDRY-01 | Phase 94 | Complete |
| BNDRY-02 | Phase 94 | Complete |
| BNDRY-03 | Phase 94 | Pending |
| BNDRY-04 | Phase 94 | Complete |
| BNDRY-05 | Phase 94 | Complete |
| COMPAT-01 | Phase 95 | Pending |
| COMPAT-02 | Phase 95 | Pending |
| COMPAT-03 | Phase 95 | Pending |
| COMPAT-04 | Phase 95 | Pending |

**Coverage:**
- v1 requirements: 15 total
- Mapped to phases: 15
- Unmapped: 0

---
*Requirements defined: 2026-11-30*
*Last updated: 2026-12-01 after roadmap creation (traceability filled, Phases 93-95); before that 2026-11-30 after owner clarifications (HASH-03 slot lifetime, RLIM reservation rules, D-04 deployment fact) and scoping COMPAT-03/04 to all users*
