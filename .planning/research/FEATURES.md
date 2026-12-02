# Feature Landscape: v2.15 Authentication Safety & Responsiveness

**Domain:** Auth-boundary hardening for a single-user, self-hosted *arr-style daemon (FastAPI + htmx), no redesign
**Researched:** 2026-11-30
**Overall confidence:** MEDIUM-HIGH. Code claims are read directly from `triggarr/web/middleware.py`, `triggarr/web/security.py`, `triggarr/__main__.py`, `triggarr/auth.py` and `routes.py`. Peer-app claims are from web search of community and wiki sources (MEDIUM). Nothing below has been reproduced yet; every "defect" is a hypothesis that Phase 1 must confirm or rule out.

## Comparable-app baseline (what the ecosystem does)

| App | Behavior relevant here | Confidence |
|-----|------------------------|------------|
| Sonarr/Radarr/Prowlarr | Forms/Basic/External/Disabled-for-Local modes, `X-Api-Key` header, no CSRF tokens. The local-address bypass is the known spoofing risk: Radarr only trusts `X-Forwarded-For` from listed trusted networks. External mode is the supported Authelia/Authentik pattern, with `/api` left to API-key traffic. Radarr v6 dropped Basic and converts it to Forms. | MEDIUM ([Servarr wiki](https://wiki.servarr.com/radarr/settings), [SSD Nodes](https://www.ssdnodes.com/learn/sonarr-radarr-behind-a-reverse-proxy)) |
| Jellyfin | Since 10.10.7, `X-Forwarded-For` is trusted only from configured Known Proxies. Before that it was read from any source, which enabled IP spoofing and auth-bypass. Unset proxies means all traffic appears to come from the proxy IP. | MEDIUM ([Jellyfin networking docs](http://next.jellyfin.org/docs/general/networking/), community) |
| Home Assistant | Rejects forwarded headers from untrusted proxies with a bare 400. Open issue [#188424](https://github.com/home-assistant/core/issues/188424) asks for an actionable message. The most common support burden is the Docker proxy IP not being trusted. | MEDIUM-HIGH |
| Triggarr today | Uvicorn `proxy_headers=True` with `forwarded_allow_ips` from `TRUSTED_PROXY_IPS`, default `127.0.0.1`. Rate limiter and cookie `Secure` both depend on this being right. | HIGH (code) |

Lesson from peers: the shared failure is not "attacker spoofs header". It is "proxy IP isn't trusted, so every user shares one rate-limit bucket, `Secure` is missing, and Origin checks 403 legit posts". Spoofing is the secondary case, reachable only when the operator sets `TRUSTED_PROXY_IPS=*`. Triggarr already documents that case in `routes.py` near line 2076.

## Table Stakes (must be in the milestone)

| Feature | Why expected | Complexity | Dependencies on existing code |
|---------|--------------|------------|-------------------------------|
| bcrypt off the event loop (`asyncio.to_thread` or a bounded executor) for login, setup, password change, reset confirm, and Basic-auth verification | Cost-12 bcrypt is about 200-300 ms of CPU per call. Run inline, it freezes every request and APScheduler jobs sharing the loop. | Low-Med | `auth.hash_password` / `verify_password` (sync) called from `routes.py` (~1928, 2103, 2186, 2196, 2597) and `middleware.py:193`. Rate-limit check must stay before hashing, and its lock semantics must not change. |
| Proof test that unrelated work progresses during hashing (e.g. concurrent `/health` latency under N parallel logins) | The "Done when" criterion is behavioral, not structural. | Low-Med | Existing pytest-asyncio setup |
| Bound the concurrency of hashing | Unbounded threads let a login flood saturate the threadpool and still starve other work. | Low | Interacts with the login rate limiter and the Basic path (see Basic gap below) |
| Written verdict per boundary: reproduced / ruled out / needs deployment evidence | Roadmap says "reproduce, or rule out"; PROJECT.md wants undemonstrated items recorded as ruled out. | Low | None |
| Regression tests only for reproduced defects | Roadmap rule | Low per fix | `tests/` auth suite (109 tests) |
| Compatibility matrix run for every boundary changed: browser login/setup/reset/logout, API-key client, Basic client, Traefik/nginx/Caddy/SWAG, External behind Authelia | Roadmap compatibility item | Med (mostly manual or deployed) | Production NAS deployment, existing walkthrough process |

## Per-area review: reproducible defect vs. evidence that rules it out

### 1. Missing Origin/Referer on mutations (`OriginCheckMiddleware`)

What peers do: *arr apps and Jellyfin use no CSRF tokens. They rely on SameSite cookies plus API-key headers.

Analysis:
- A browser with a `SameSite=Lax` cookie does not attach it on cross-site POST. That already blocks classic CSRF against Forms-mode sessions.
- The residual exposure is modes where the credential is attached by the browser regardless of site: **Basic** (cached Authorization header is sent cross-site) and **External** (proxy session cookie, which is the proxy's own SameSite policy). In both, a browser POST without Origin/Referer is unusual. Modern browsers send Origin on all cross-origin POSTs, so the "both absent" case is non-browser clients plus legacy edge cases (`Referrer-Policy: no-referrer` form posts still send Origin).
- Failing closed would break API-key clients (curl, scripts, other *arr apps), which legitimately send neither header.

| Concrete defect that justifies a fix | Evidence that rules it out |
|--------------------------------------|----------------------------|
| In Basic or External mode, a cross-site auto-submitting form to a state-changing route (e.g. `/settings/...`, `/logout`, password change, key regeneration) succeeds with no Origin and no Referer. Reproduce with a test client, then with a real browser using `Referrer-Policy: no-referrer` and a cross-origin form POST. | Browser matrix shows Chrome, Firefox and Safari always send `Origin` on cross-origin POST (including under `no-referrer`), so the "both absent" state is unreachable cross-site. In Forms mode, show SameSite=Lax withholds the cookie. |
| A mutation route reachable with only a browser-attached credential and no Origin, where a state change has real impact (password change needs the current password, so it is likely safe). Make a list of mutating routes by credential type. | Every browser-reachable mutating route either needs a secret the attacker lacks (current password, reset token) or only the Lax cookie. |

Likely outcome: low severity in Forms mode, plausible in Basic/External. Candidate fix: reject when both are absent **only if** the request carries no `X-Api-Key` and no `Authorization` bearer-style API client signal, or only when `Sec-Fetch-Site` is present and not `same-origin`/`none`. `Sec-Fetch-Site` is more precise than Origin for browsers and is absent for non-browser clients, so it avoids breaking scripts. Treat it as a differentiator, not table stakes. HX-Request alone is not accepted as a signal.

**Compat hazard in the same code (higher likelihood than the above):** the check compares `Origin` netloc to the `Host` header. Behind nginx with `proxy_pass` and no `proxy_set_header Host $host`, Host is the upstream `host:port`, so every legit POST 403s. A proxy mounted under a path or non-default port can also differ. This is a reproducible false-positive class (a defect of over-blocking). Evidence to rule out: a matrix run through Traefik, nginx (default config), Caddy, SWAG with real POST login. If it reproduces, the fix is documentation first and `X-Forwarded-Host` honoring only if uvicorn's trusted-proxy path supplies it. Do not read forwarded headers directly in app code.

### 2. Auth-exempt prefix matching (`EXEMPT_PREFIXES`)

Current state: `/reset` already uses exact-or-`/reset/`. `/health`, `/static`, `/login`, `/setup` use bare `startswith`.

| Concrete defect | Evidence that rules it out |
|-----------------|----------------------------|
| A real registered route whose path begins with one of the four prefixes but is not intended to be public, e.g. `/health/...` returning detail, `/static...`, `/login...`, `/setup...` sub-routes. Reproduce by enumerating `app.routes` and flagging any path where `startswith(prefix)` is true but the path is not on an intended-public list. | The route enumeration shows exactly the intended routes under each prefix. Add a test asserting the full set, so a future `/loginXYZ`, `/setup-foo` or `/healthz-debug` route fails the test. |
| `/setup` reachable after setup completes and able to overwrite credentials. | Handler guards on `needs_setup`; test posts to `/setup` after configuration and gets a rejection. |
| Path normalization: `//login`, `/login/../settings`, percent-encoded variants, trailing-slash behavior and `root_path` handling bypass or mis-match. | Starlette normalizes `request.url.path` before middleware. Prove with test-client cases. |

Likely outcome: hypothetical today (no such routes exist), so the proportionate fix is to tighten to exact-or-`prefix/` (same pattern already used for `/reset`) plus the route-enumeration guard test. Low complexity, no behavior change. Note `/static` and `/health` need the `/`-boundary form too. Ruling out an actual exploit and landing the tightening can both be true. The tightening is cheap hardening and the roadmap says fix only what reproduces, so record it as "hardening, no exploit" and let the owner decide.

### 3. Trusted proxy, X-Forwarded-For, rate limiter, `is_secure_request`

What peers do: Jellyfin and Home Assistant both moved to "trust forwarded headers only from configured proxies", with a clear log when they are rejected. Home Assistant's bare 400 is the cited anti-example.

| Concrete defect | Evidence that rules it out |
|-----------------|----------------------------|
| **Shared-bucket lockout (most likely real).** In Docker, the proxy connects from a bridge IP, which is not in the default `127.0.0.1`. `request.client.host` is then the proxy for all users, so one attacker's failed logins lock the legitimate owner out of `/login` and `/reset` (DoS), and the limiter gives no per-attacker protection. Reproduce: Traefik container plus Triggarr container with defaults, 5+ failed logins from one client, then log in from another client. | Standard compose docs set `TRUSTED_PROXY_IPS` to the proxy network, or the deployment matrix shows real client IPs in logs. If defaults already work in supported topologies, rule out and document. |
| **Missing `Secure` on cookie** behind TLS-terminating proxy with untrusted proxy IP: scheme is `http`, so the session cookie is issued without `Secure`. Reproduce: HTTPS proxy to Triggarr over HTTP, inspect `Set-Cookie`. | Cookie shows `Secure` through each supported proxy with documented config. |
| **Spoofable limiter** with `TRUSTED_PROXY_IPS=*`: attacker rotates `X-Forwarded-For` to dodge limits. Already documented in code. | Startup warning exists for `*` (`__main__.py` ~61-64). Ruled out as accepted, documented operator choice. Reproduction only confirms the documented trade-off. |
| **Basic path has no rate limiting at all.** `_handle_basic_auth` runs bcrypt per attempt with no limiter, so Basic mode allows unthrottled password guessing (bounded only by CPU), and each attempt costs 200-300 ms of work. After the bcrypt change this is also a threadpool-saturation vector. Reproduce: N rapid wrong Basic credentials, observe no 429. | Confirm `_check_rate_limit` is reached on Basic failures. From the grep it is called only from the login route (routes.py ~2080) and the reset path (~2539). Likely a real gap. This is the highest-value finding in this area: it is a demonstrated absence, and it ties directly to the bcrypt work. |
| X-Forwarded-For multi-hop handling (Cloudflare to Traefik to app): uvicorn takes the right-most untrusted entry; check that it yields the real client rather than an intermediate hop. | Test with a two-proxy chain and confirm the logged IP. If wrong, document rather than parse headers in app code. |

Table-stakes fix shape: apply the existing limiter to failed Basic attempts (keyed by `request.client.host`); document `TRUSTED_PROXY_IPS` per proxy; consider a **startup/log hint** when a request arrives with `X-Forwarded-For` or `X-Forwarded-Proto` from an untrusted peer (Home Assistant's open issue shows the cost of silence). The hint is a differentiator, not required.

### 4. Cookie flags and CSP

| Concrete defect | Evidence that rules it out |
|-----------------|----------------------------|
| `SameSite=Lax` blocks login or logout in a supported deployment. Authelia/portal redirects land as top-level GET navigations, which Lax permits; embedded or iframe dashboards would break but `frame-ancestors 'none'` and `X-Frame-Options: DENY` already forbid framing by design. | Browser walkthrough through the proxy matrix passes login, logout and redirect-with-`next`. Not a defect. |
| `Secure` omitted over HTTPS (see area 3) or set over plain HTTP, so the cookie is never stored (LAN `http://nas:port`). `secure=is_secure_request()` handles this correctly if the scheme is right. | Both LAN-HTTP and proxied-HTTPS walkthroughs set and return the cookie. |
| `delete_cookie` on logout mismatching the set attributes (path, domain, secure), leaving the cookie alive in some browsers. Logout sets `path="/"`; confirm set-cookie paths are also `/`. Under `ROOT_PATH` a non-root path may differ. | Test: set cookie then logout, assert expiry with identical attributes, including under `root_path`. |
| CSP blocks a legitimate asset in a proxy deployment (inline style needs `'unsafe-inline'`, already allowed; htmx inline handlers; nonce missing from an error page or a 4xx/5xx response generated outside the template path). Reproduce: browser console CSP violations on login, setup, reset, error pages, 429 page. | Zero console CSP violations across those pages. A nonce is generated per request in `SecurityHeadersMiddleware`, so check responses built by other middleware (403 and 401 plain responses carry the header but have no scripts, so no issue). |
| Cookie lacks `__Host-` prefix. | Not a defect; a differentiator at most, and a cookie rename invalidates every session. Anti-feature for this milestone. |

Likely outcome: cookie flags and CSP are probably clean. Expected deliverable is "ruled out with evidence", not code.

### 5. Event loop and hashing

| Concrete defect | Evidence that rules it out |
|-----------------|----------------------------|
| Demonstrated stall: a measured delay on `/health` or scheduler tick while a login hashes. This is nearly certain given synchronous bcrypt in `async def` handlers and an `async dispatch`. | A timing test shows loop lag below a threshold after the change. Use loop-lag measurement (scheduled `asyncio.sleep(0)` ticks) rather than wall-clock `/health` timing, to avoid flaky CI. |
| Process-wide effect: bcrypt releases the GIL for hashing, so a thread offload is effective. Verify empirically rather than assuming. | Concurrent-request test passes. |

## Differentiators (worth doing only if cheap and evidence-backed)

| Feature | Value | Complexity | Notes |
|---------|-------|------------|-------|
| `Sec-Fetch-Site` as a second signal in `OriginCheckMiddleware` when Origin and Referer are both absent | Closes the empty-header gap without breaking scripts | Low-Med | Only if area 1 reproduces. Not a new security setting; no config surface |
| Log hint when forwarded headers arrive from an untrusted peer | Cuts the "everyone is locked out / no Secure cookie" support burden that Home Assistant is criticized for | Low | Logs only, no behavior change. Never log credentials |
| Per-proxy deployment notes (Traefik, nginx `proxy_set_header Host`, Caddy, SWAG, Authelia External mode) in docs | Directly serves the compatibility goal | Low | Docs ride with a code PR (no docs-only PRs) |
| Route-enumeration test that pins the set of public routes | Prevents future exemption drift permanently | Low | Preferred over cleverer matching |
| Failed-attempt limiting for Basic mode | Brings Basic to parity with Forms | Low-Med | Treat as table stakes if the gap reproduces |

## Anti-Features (do not build)

| Anti-feature | Why avoid | Instead |
|--------------|-----------|---------|
| Cookie CSRF tokens / double-submit tokens | Out of scope, and htmx would need token plumbing on every request | Origin/Referer plus optional `Sec-Fetch-Site`, and SameSite |
| Treating `HX-Request` as CSRF proof | Any cross-site form or fetch can set or omit it; roadmap forbids it | Ignore the header for security decisions |
| Fail-closed on missing Origin for all mutations | Breaks API-key clients, scripts and other *arr integrations | Narrow rule only where a browser credential is implicit |
| Parsing `X-Forwarded-*` in app code | Bypasses uvicorn's trust list, which is the vulnerability class Jellyfin fixed in 10.10.7 | Keep `is_secure_request` reading `request.url.scheme` only |
| New settings for proxy trust, origin allowlists, exempt paths | "No speculative security settings" | Reuse `TRUSTED_PROXY_IPS`; fix or document |
| Auto-trusting private/Docker ranges by default | Recreates the local-address-bypass spoofing class that *arr apps struggle with | Document the proxy network value per topology |
| Per-user lockout, 2FA, CAPTCHA | New auth surface; single user, out of scope | Existing per-IP limiter |
| Cookie rename (`__Host-`), session-format change | Logs out all sessions for no demonstrated defect | Leave as is |
| Making Basic mode cache verification results in memory to skip bcrypt | Weakens credential check semantics; revocation after password change gets subtle | Offload to thread, keep cookie issuance as today |

## Feature Dependencies

```
bcrypt offload -> bounded hashing concurrency
bcrypt offload -> Basic-path rate limiting (otherwise offload makes the unthrottled path a thread-flood vector)
Trusted-proxy evidence (area 3) -> rate-limit fix, Secure cookie fix, Origin Host-mismatch fix (all hinge on correct client IP / scheme / host)
Origin/Referer finding (area 1) -> optional Sec-Fetch-Site rule
Exempt-prefix tightening -> route-enumeration test (test first, then tighten)
All fixes -> compatibility matrix (browser, API-key, Basic, 4 proxies, External)
```

## MVP Recommendation (ordering for the roadmap)

1. **Phase A: bcrypt offload + loop-lag proof test.** Self-contained, certain defect, no boundary decisions. Include bounded concurrency. Keep rate-limit-before-hash ordering.
2. **Phase B: evidence-gathering review with a written verdict table.** Reproduce areas 1-4 using a Traefik/nginx/Caddy test rig plus the test client. Output: reproduced / ruled out per item, no fixes yet. Scope each fix before writing it.
3. **Phase C: fixes for reproduced items only.** Probable set, in confidence order: Basic-path rate limiting; exempt-prefix tightening with enumeration test (hardening, owner call); proxy-trust documentation and untrusted-proxy log hint; Origin changes only if a cross-site Basic/External repro lands.
4. **Phase D: compatibility run on the deployed NAS**, covering every boundary changed.

Defer: `Sec-Fetch-Site` (unless area 1 reproduces), any `__Host-` cookie work, any new setting.

## Open questions for the phase research

- Does `Host` mismatch behind default nginx actually occur in the supported proxy list? This is the likeliest regression risk of any Origin change.
- Does the Basic path hit the rate limiter anywhere? (grep says no; confirm by test.)
- Which mutating routes can a browser reach with only an implicit credential in Basic/External mode?
- What are the actual `request.client.host` and `url.scheme` seen in the production NAS topology (Docker bridge, proxy IP)? Live evidence beats the hypotheses above.

## Sources

- Code read: `triggarr/web/middleware.py`, `triggarr/web/security.py`, `triggarr/__main__.py` (lines 28-33, 61-82), `triggarr/auth.py`, `triggarr/web/routes.py` (~1928, 1971, 2076-2080, 2103, 2140, 2186-2196, 2539, 2597) — HIGH
- `.planning/ROADMAP.md` "Next milestone: Authentication Safety & Responsiveness"; `.planning/PROJECT.md` — HIGH
- [Radarr settings (Servarr wiki)](https://wiki.servarr.com/radarr/settings) — MEDIUM
- [Sonarr and Radarr behind a reverse proxy (SSD Nodes)](https://www.ssdnodes.com/learn/sonarr-radarr-behind-a-reverse-proxy) — LOW-MEDIUM, third-party; partly disagrees with the wiki on local-address bypass behavior
- [Jellyfin networking docs](http://next.jellyfin.org/docs/general/networking/) and community posts on 10.10.7 Known Proxies change — MEDIUM
- [Home Assistant core issue #188424](https://github.com/home-assistant/core/issues/188424) and community 400 Bad Request threads — MEDIUM-HIGH
- Browser behavior claims (Origin always sent on cross-origin POST, SameSite=Lax semantics, `Sec-Fetch-Site`) are from training knowledge and not re-verified in this pass — LOW-MEDIUM; Phase B must confirm in real browsers
