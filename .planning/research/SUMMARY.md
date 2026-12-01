# Project Research Summary

**Project:** Triggarr v2.15 Authentication Safety & Responsiveness
**Domain:** Auth hardening and event-loop offloading on an existing, shipped single-process FastAPI + htmx daemon (post v2.14.0)
**Researched:** 2026-11-30
**Confidence:** MEDIUM-HIGH

Phases continue from 93. Detail lives in STACK.md, FEATURES.md, ARCHITECTURE.md and PITFALLS.md in this directory.

## Executive Summary

This is not a new-build. It is a narrow hardening milestone on a working auth system (Forms/Basic/External/Disabled, bcrypt cost 12, in-memory per-IP limiter, Origin/Referer CSRF check, uvicorn proxy-header trust). It has two jobs. First, move every bcrypt call off the event loop so a login, setup, password change, reset or Basic-auth request cannot freeze other requests or scheduled searches. Second, review four auth boundaries (missing Origin/Referer, auth-exempt path matching, trusted proxy and rate-limit key, cookie/CSP), and fix only what reproduces. No new dependencies, no new auth modes, no CSRF tokens, no new settings, no hash-cost or algorithm change.

The recommended approach is one shared async helper pair in `triggarr/auth.py` that runs the unchanged sync bcrypt functions through `anyio.to_thread.run_sync` with a small dedicated `CapacityLimiter`. The offload carries one hard coupling: today the login limiter is race-free only because bcrypt blocks the loop. Once the hash is awaited, concurrent bad guesses can all pass the check before any failure is recorded. The limiter must therefore reserve the attempt before the await and refund it on success, in the same change as the offload. The boundary review then runs reproduce-first: failing characterization tests before any production edit, a written verdict per item (REPRODUCED / RULED OUT / NEEDS DEPLOYMENT EVIDENCE), and fixes only for reproduced items.

The main risks are (1) shipping the offload without the reserve fix, which silently turns a 10-attempt limit into roughly the concurrency level; (2) false 403s and shared-bucket lockouts behind real reverse proxies, which fail closed and look like app bugs; and (3) a likely but unconfirmed `ROOT_PATH` defect where auth-exempt matching sees the prefixed path. Several of the likeliest defects can only be settled on a real uvicorn server or the deployed topology, not with `TestClient` or `ASGITransport`. The milestone therefore needs a small real-server test fixture early in the boundary phase.

## Reconciled Disagreements

The four research files disagree in places. The calls below are final for roadmap purposes.

| Question | Positions | Decision |
|----------|-----------|----------|
| Does bcrypt release the GIL (is thread offload effective)? | STACK measured it on bcrypt 5.0.0: 4 `checkpw` calls took 0.861 s serially and 0.225 s on 4 threads (3.8x). ARCHITECTURE and PITFALLS call it unconfirmed. | STACK's measurement wins. Treat thread offload as effective. Keep a loop-lag/heartbeat test as the permanent regression proof, not as a doubt about the approach. The measurement is hardware-dependent, so the test asserts loop responsiveness, never bcrypt internals or absolute milliseconds. |
| Offload mechanism | STACK: `anyio.to_thread.run_sync` with a dedicated `CapacityLimiter`. ARCHITECTURE/PITFALLS: dedicated `ThreadPoolExecutor(max_workers=2)`, plus a semaphore. | Use `anyio.to_thread.run_sync(..., limiter=<dedicated CapacityLimiter>)`. It is the primitive Starlette already uses, adds no lifecycle or shutdown code, and does not touch the asyncio default executor, so config writes (`run_in_executor(None, _atomic_toml_write)`) are never queued behind hashes. Do not use `asyncio.to_thread` or `run_in_threadpool` (no cap control, shared pool). Do not add a second semaphore: the limiter already caps concurrency and queueing is async. |
| Limiter size | STACK: `min(4, cpu_count)`. ARCHITECTURE/PITFALLS: 2. | Use `min(2, cpu_count)`. Single-user app on a NAS: two concurrent hashes leave cores for the scheduler and bound attacker CPU. One constant, easy to change. |
| Queue vs fail-fast when the limiter is full | PITFALLS: fail fast with 429/503. STACK: queueing is acceptable because the rate limiter sits in front. | Queue. Rate-limit reservation runs before the await, so only requests that passed the limiter can wait. No new 503 behavior (it would be a new client-visible response and a new timing signal). Revisit only if the Basic-path decision below leaves Basic unthrottled. |
| Lock scope for `change_password` and `reset_confirm` (hashing inside `search_lock`) | ARCHITECTURE: keep the lock scope, do not reopen WR-01/D-08. PITFALLS: hash the new password outside the lock and use compare-and-swap for verify. | Keep lock scope unchanged in Phase 93. Both paths are authenticated (session cookie, or a reset token compared before hashing), so an attacker cannot make them hold the lock. The cost is about 250-500 ms of lock hold with the loop free. Hoisting the new-password hash outside the lock is the only safe optimization; do it only if a test shows scheduler starvation matters. Do not weaken the TOCTOU guard. |
| Trusting `X-Forwarded-Host` to fix Origin-vs-Host mismatch | FEATURES: honor it only if uvicorn's trusted-proxy path supplies it. PITFALLS: uvicorn handles only `-For` and `-Proto`, not `-Host` (MEDIUM, training knowledge). | Assume uvicorn does not supply it; verify against the installed uvicorn in Phase 94. Do not read `X-Forwarded-*` in app code (existing rule). The fix path is documentation for the proxy `Host` setting plus safe comparison normalization (hostname case-insensitive, default-port equality, compare hostname+port not raw netloc). That changes no trust boundary. |
| Basic-auth rate limiting: phase 93 or 94 | ARCHITECTURE: boundary finding, not part of the offload. PITFALLS: do it before or with the offload. FEATURES: table stakes if it reproduces. | It reproduces by inspection (no limiter on the Basic path), so it is not a speculative item. But it changes rate-limiting behavior, which Phase 93's goal says stays unchanged. Build the reserve/refund helper in Phase 93 so it is reusable, and apply it to Basic in Phase 94 as the first fix, pending the owner's decision below. Both land before the milestone ships, so there is no released window. |
| Phase count | FEATURES suggests 4 (offload, review verdict, fixes, compat). ARCHITECTURE suggests 3. | Three phases, as the owner framed it. The review phase is internally split into a reproduce plan and a fix plan, which gives the FEATURES verdict-first discipline without a fourth PR. |

## Key Findings

### Recommended Stack

No new runtime or dev dependencies. The work changes how existing libraries are called. Versions come from `uv.lock`; behavior claims were checked against installed sources.

**Core technologies (all already present):**
- bcrypt 5.0.0: keep rounds=12 and the existing hash format, so stored hashes keep verifying. It releases the GIL, which makes thread offload effective.
- anyio 4.15.1: `to_thread.run_sync` with a dedicated `CapacityLimiter`. Already a transitive dependency via starlette/httpx. Importing it directly from `auth.py` makes it a direct dependency; declare it in `pyproject.toml` (hygiene, no new package, but `uv.lock` project metadata will need a re-lock).
- starlette 1.10.0 / uvicorn 0.54.0: unchanged. uvicorn's `ProxyHeadersMiddleware` honors forwarded headers only from the trusted peer set and resolves the right-most untrusted `X-Forwarded-For` hop. `request.client.host` is already post-proxy.
- Integration gotchas: create the `CapacityLimiter` lazily (it needs a running loop in anyio 4.x) and make tests reset or re-key it per event loop under `asyncio_mode=auto`. Keep `abandon_on_cancel=False` (default) so a disconnect lets the running hash finish and never leaks a slot.

### Expected Features

**Must have (table stakes):**
- bcrypt off the event loop at all 6 call sites (login, setup, change-password verify+hash, reset-confirm hash, Basic-auth verify), with sync `hash_password`/`verify_password` unchanged and the `ValueError` (72-byte) behavior preserved.
- Bounded hashing concurrency, with the rate-limit check kept before the hash.
- Reserve-before-await limiter semantics so the offload does not soften the 10-per-300-s limit.
- A behavioral proof test that other requests progress while a hash runs.
- A written verdict per boundary item, and a regression test for every reproduced defect only.
- Compatibility run for every boundary changed: browser login/setup/reset/logout, API-key client, Basic client, proxy recipes (Traefik, nginx, Caddy, SWAG), External mode.

**Should have (only if cheap and evidence-backed):**
- Failed-attempt limiting on the Basic path (parity with Forms); treated as table stakes because the gap reproduces by inspection.
- Route-enumeration test that pins the set of public routes, plus exact-or-`prefix/` matching for the four exempt prefixes (hardening, no known exploit).
- Log hint when forwarded headers arrive from an untrusted peer (logs only, never credentials).
- Per-proxy deployment notes (nginx `proxy_set_header Host`, Docker proxy network for `TRUSTED_PROXY_IPS`). Docs ride with a code PR.

**Defer / do not build:**
- Cookie CSRF tokens, `HX-Request` as CSRF proof, fail-closed on missing Origin for all mutations, new proxy/origin/exempt-path settings, auto-trusting private ranges, `__Host-` cookie rename, per-user lockout/2FA/CAPTCHA, Basic-auth verification caching, hash algorithm or cost change.
- `Sec-Fetch-Site` rule in `OriginCheckMiddleware`: only if a cross-site Basic/External reproduction lands.

### Architecture Approach

No new components. A thin async wrapper pair (`hash_password_async`, `verify_password_async`) sits over the unchanged sync bcrypt core and is the sole entry point for request handlers. Keep all logging, `SecretStr` handling and `app.state` access out of the worker thread (bytes/str in, bool/str out). The limiter gains reserve/refund semantics in `routes.py`: check-and-reserve is one synchronous block with no await between check and reserve, success refunds exactly its own reservation by token (not "the last entry", since requests interleave), and the existing helper names (`_check_rate_limit`, `_record_failure`, `_reset_rate_limiter`) stay, with new helpers added rather than renaming, because `tests/conftest.py` imports them. `reset_confirm` already stamps its window inside `search_lock` before hashing, so it needs no limiter change.

**Major components and changes:**
1. `triggarr/auth.py`: new async wrappers plus a lazily created dedicated `CapacityLimiter`; sync core untouched.
2. `triggarr/web/routes.py`: reserve/refund limiter in `login_post`; async-wrapper swaps at `setup_post` (~1928), `change_password` (~2186/2196), `reset_confirm` (~2597), `login_post` (~2103). Lock scopes and `except ValueError` handlers unchanged.
3. `triggarr/web/middleware.py`: `_handle_basic_auth` awaits `verify_password_async` (~193). The middleware stays `BaseHTTPMiddleware`; do not convert it to pure ASGI.
4. Review-only: `security.py` (`is_secure_request` reads `request.url.scheme` only), `__main__.py` uvicorn proxy config, `OriginCheckMiddleware`, `EXEMPT_PREFIXES`, cookie/CSP code.

### Critical Pitfalls

1. **Reserve-before-await race (introduced by the offload).** Concurrent bad guesses all pass the check before any failure is recorded. Prevent by reserving before the await and refunding by token on success, in the same change as the offload. Guard test: 25-30 concurrent wrong passwords from one fake IP; at most 10 reach bcrypt, the rest get 429. A reservation made before the await also survives client-disconnect cancellation, which closes the free-guess-by-cancelling hole.
2. **Basic auth is an unthrottled bcrypt oracle.** `_handle_basic_auth` runs bcrypt per cookie-less request with no limiter. After the offload an attacker can fill the shared hash limiter and delay the owner's login. Reuse the reserve/refund helper keyed per client IP, preserve the 401 + `WWW-Authenticate: Basic realm="Triggarr"` response for ordinary failures, and keep the success-sets-cookie behavior.
3. **`ROOT_PATH` exempt-path mismatch.** uvicorn sets `scope["path"] = root_path + path` and `request.url.path` returns it unchanged, so under `ROOT_PATH=/triggarr` the middleware sees `/triggarr/login` and none of the exempt checks match (redirect loop, unreachable assets, failing health checks). `tests/test_root_path.py` inspects config only. If it reproduces, strip the root path with Starlette's `get_route_path(scope)` for both exempt matching and the `next` value; never add prefixed literals to `EXEMPT_PREFIXES`.
4. **Shared-bucket lockout behind an untrusted proxy.** In Docker the proxy peer is a bridge IP, not the default `127.0.0.1`, so every user shares one rate-limit key and one attacker can lock the owner out of `/login` and `/reset`. The cookie also loses `Secure` when the scheme is wrong. Fix shape is documentation per proxy topology plus an untrusted-forwarded-header log hint, not parsing `X-Forwarded-For` in app code and not auto-trusting private ranges. `TRUSTED_PROXY_IPS=*` spoofing is already documented and warned about.
5. **Origin-vs-Host false 403 behind proxies.** The check compares `urlparse(origin).netloc` to the raw `Host` header, so a proxy that rewrites `Host` (nginx default `proxy_pass`) 403s every legitimate POST, and default-port, case or userinfo differences can too. Any "fix" that loosens this is also a security change, so reproduce against real proxy configs first. Never condition the Origin check on `HX-Request`, and do not fail closed for API-key or Basic clients, which send neither header.

Honorable mentions: hold-time of `search_lock` during hash (accepted, documented); GIL assumption (resolved, keep the loop-lag test); wall-clock timing flake (prefer event-ordering and relative assertions); cancellation leaves a running hash (safe, do not set `abandon_on_cancel=True`); never hard-set `Secure` (breaks LAN HTTP); do not tighten CSP without the browser suite.

## Likeliest Real Defects (ranked)

| Rank | Item | Status | Evidence |
|------|------|--------|----------|
| 1 | Reserve-before-await limiter race | Certain if the offload ships without the fix | Reading the code: today's check/verify/record sequence has no await only because bcrypt blocks the loop |
| 2 | Basic auth unthrottled | Reproducible by inspection | `_check_rate_limit` is reached only from `login_post` and the reset path |
| 3 | `ROOT_PATH` exempt-path mismatch | Likely; unconfirmed end to end | uvicorn 0.54.0 and Starlette 1.10.0 behavior verified in source; no behavioral test exists |
| 4 | Proxy shared-bucket lockout (default Docker topology) | Likely; documented but unexercised | Default `forwarded_allow_ips=127.0.0.1` vs bridge-network peer |
| 5 | Origin-vs-Host false 403 | Plausible; proxy-dependent | nginx default `proxy_pass` rewrites `Host`; needs a real proxy run |
| Latent | Exempt `startswith` over-matching (`/loginx`, `/healthz`, `/setup-x`) | No such routes today; hardening only | Route enumeration shows only `/health`, `/setup`, `/login`, `/static` mount |
| Likely ruled out | Missing Origin/Referer in browsers; cookie flags; CSP | Probably clean | Browsers send Origin on cross-origin POST; `SameSite=Lax`; cookie sites are consistent. Browser claims are unverified (LOW-MEDIUM), so confirm in a real browser before closing |

## Owner Decisions (product calls)

These are product questions, not implementation choices. Recommendations are stated so the owner can say yes or redirect.

1. **Should failed Basic-auth attempts be rate limited?** Recommend yes. Today the only brake on guessing is the roughly 250 ms hash cost. After the offload, an unthrottled Basic flood can also fill the shared hash capacity and slow the owner's own login. The fix would use the same budget as the form login (10 failures per 5 minutes per IP) with its own counter, so a Basic flood cannot lock the form login and vice versa. Open sub-question: the client-visible response once limited. Recommend 429 with `Retry-After` for the limited case only; ordinary wrong-credential responses stay 401 + `WWW-Authenticate`. Risk: a legitimate script with a wrong saved password can lock itself out for 5 minutes. User impact: only Basic-mode users.
2. **Should the Basic (and form) username-timing difference be closed?** Today a wrong username skips bcrypt, so it answers in about 1 ms against about 250 ms for a right username. Recommend leaving it, recording it as accepted: single-user app, the username is not a secret the app relies on, and closing it costs a bcrypt hash per wrong-username attempt plus a behavior change the milestone says to avoid ("authentication results unchanged"). Revisit only if the owner wants it.
3. **How strict should Origin handling be?** Recommend: keep "missing Origin and Referer is allowed" for API-key, Basic and script clients (it is their compatibility contract). Do not add a global fail-closed rule. Add a narrow rule only if a real cross-site reproduction lands in Basic or External mode (reject when both headers are absent and `Sec-Fetch-Site` says cross-site; `Sec-Fetch-Site` is absent for scripts, so they are unaffected). For the proxy false-403 case, fix with comparison normalization plus documentation, and do not widen what counts as same-origin. The owner decides whether to accept "documented, not enforced" for Basic/External if no repro lands.
4. **Exempt-prefix tightening with no known exploit.** Recommend yes, as hardening: exact-or-`prefix/` matching (the pattern `/reset` already uses) plus a route-enumeration test that pins the public route set. Cost is low and behavior is unchanged. Record it honestly as "hardening, no exploit demonstrated".
5. **Untrusted-forwarded-header log hint.** Recommend yes if the shared-bucket lockout reproduces: a single log line when `X-Forwarded-*` arrives from an untrusted peer. Logs only, no behavior change.
6. **`anyio` declared as a direct dependency.** Technical hygiene, owner-visible only because it touches `pyproject.toml` and `uv.lock`. Recommend declaring it.

If review finds an active credential exposure or exploitable bypass, it is fixed promptly in its own early plan, per the milestone rule.

## Implications for Roadmap

### Phase 93: Password hashing off the event loop, with limiter semantics (999.4)
**Rationale:** Highest user value, certain defect, no boundary decisions. It must come first because the review phases touch the same handlers and need stable async verification. The reserve/refund limiter ships in the same phase, because the offload creates the race.
**Delivers:** `hash_password_async` and `verify_password_async` with a lazy dedicated limiter (`min(2, cpu_count)`); all 6 call sites switched; check-and-reserve then refund-by-token in `login_post`; the helper built reusable for the Basic path; lock scopes and `ValueError` handling preserved; tests for loop progress, concurrent burst, refund, old-hash compatibility and 72-byte parity.
**Addresses:** table-stakes offload, bounded concurrency, behavioral proof.
**Avoids:** Pitfall 1 (race), cancellation free-guesses, pool starvation of config writes, lock-scope regression, `ASGITransport` illusion and timing flake.
**Plan shape:** Plan A tests first (heartbeat/loop-lag plus a deterministic event-blocked-helper test, concurrent `/health` ordering, 25-30 concurrent bad logins, 9 failures then success then failure not limited, old `$2b$12$` hash verifies, 72-byte behavior); watch the heartbeat and race tests fail before the change. Plan B implementation. Existing 109 auth tests and `_check_rate_limit` unit tests must pass untouched.
**Risk class:** sensitive auth code; expect a high-risk checkpoint, which per project rules triggers BM review, the paired Codex pass and a required vibe-check on the same commit.

### Phase 94: Auth-boundary review, reproduce then fix (999.10 narrowed)
**Rationale:** The milestone rule is evidence first. Splitting into a no-production-edit reproduce plan and a fix plan enforces it. It follows Phase 93 so Basic limiting builds on the reserve helper and async verify.
**Delivers:**
- Plan 1 (reproduce): characterization tests with a verdict table (REPRODUCED / RULED OUT / NEEDS DEPLOYMENT EVIDENCE) for every hypothesis. Includes a small real-uvicorn fixture on an ephemeral port, needed for `ROOT_PATH` prefixing, proxy headers with a trusted peer, and `Secure` behind a trusted `X-Forwarded-Proto`. Try `ROOT_PATH` first, as it is the likeliest defect. Probe-path matrix for exempt matching (`/loginx`, `/login/`, `/login/../settings`, `//login`, `/%6Cogin`, `/static/../settings`, `/healthz`, `/reset`, `/resetx`, `/reset/`). Origin matrix (`Origin: null`, Basic/API-key/cookie with and without Origin, foreign Origin, host with/without port, case). Cookie-attribute assertion across all five `set_cookie` sites including logout expiry under `root_path`. CSP header on 4xx/5xx and middleware-generated responses. Eviction behavior of the capped limiter dict with spoofed IPs.
- Plan 2 (fix reproduced items only), one focused regression test each. Probable set in confidence order: Basic-path limiting (owner decision 1); `ROOT_PATH`-aware path for exempt matching and `next` (if reproduced); exempt-prefix tightening plus route-enumeration test (owner decision 4); Origin comparison normalization and proxy documentation; untrusted-proxy log hint (owner decision 5); Origin `Sec-Fetch-Site` rule only on a cross-site Basic/External repro.
**Avoids:** Pitfalls 3-9, naive exempt-prefix fixes (`/login/` vs `/login`, gating `/setup` in middleware), unconditional `X-Forwarded-Host` trust, hard-setting `Secure`, CSP changes without the browser suite.
**Risk class:** sensitive auth code; high-risk checkpoint expected for the fix plan.

### Phase 95: Compatibility verification
**Rationale:** Needs the final code and a built image, so it goes last. It proves that nothing the milestone changed broke supported setups.
**Delivers:** against the built image, the existing `tests/e2e` (Playwright) and `tests/harness` suites for setup, login, logout, password change, reset, with hashes created before the change; API-key and Basic client checks (401 plus `WWW-Authenticate` preserved); proxy recipes (Traefik, nginx with and without `Host` rewriting, Caddy, SWAG) and subpath `ROOT_PATH` with real POST login; External mode behind a portal; production `triggarr.toml` hash still logs in; scheduled search cycles continue during a login burst; client IP, `Secure` cookie and Origin behavior on the deployed NAS path.
**Avoids:** proxy matrix gaps, browser-versus-API client regressions, Pitfall 10 (`Secure` on LAN HTTP vs proxied HTTPS).
**Constraints:** deployed browser checks follow the repo's live-sandbox rules (stop and ask on unlisted settings, allowlist-only reads, no password leakage into transcripts, owner runs sudo gates). Needs owner input on the production proxy topology.

### Phase Ordering Rationale

- Offload before review: one change at a time keeps blame clear, and limiter conclusions are meaningless until the race is closed.
- Reproduce before fix inside Phase 94: the milestone requires evidence; the plan split enforces it and records "ruled out" results rather than dropping them.
- Compatibility last: it depends on final code and a built image.
- One PR per phase, planning files ride in the phase PR, no docs-only PRs. Docs for proxy recipes ride with the Phase 94 code PR.
- If any Phase 94 finding is an active exploit, pull its fix forward into its own early plan rather than waiting.

### Research Flags

Needs deeper research during planning:
- **Phase 94:** hands-on reproduction is mandatory, since several items cannot be settled by reading. Before writing proxy tests, confirm against the installed uvicorn that `ProxyHeadersMiddleware` does not handle `X-Forwarded-Host`, and check its IPv6, port and CIDR parsing where a test depends on it. Confirm in real browsers (Chrome, Firefox, Safari) that Origin is always sent on cross-origin POST, including under `Referrer-Policy: no-referrer`. Run `/bm:plan-phase --research-phase` for this phase.
- **Phase 95:** exact production proxy topology is unknown to this research (LOW confidence on how production is fronted); needs owner input before planning.

Standard patterns (skip research-phase):
- **Phase 93:** well-understood anyio/asyncio offload, with all call sites mapped. The only research-like task is a short design note on reservation tokens and the lazy-limiter-per-loop test fixture.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | Versions from `uv.lock`; Starlette and uvicorn behavior read from installed sources; bcrypt GIL release measured locally (3.8x on 4 threads, hardware dependent). The anyio default of 40 tokens was not re-read from the installed source. |
| Features | MEDIUM-HIGH | Code claims read directly; peer-app behavior (Servarr, Jellyfin, Home Assistant) from community and wiki sources (MEDIUM); browser behavior claims unverified and flagged for Phase 94. Every "defect" is a hypothesis until reproduced. |
| Architecture | HIGH | Call sites, lock scopes and ordering read from source; uvicorn forwarded-header semantics MEDIUM, to be verified in Phase 94. |
| Pitfalls | MEDIUM-HIGH | Code-specific findings verified against installed Starlette, uvicorn and bcrypt; general asyncio, htmx CSP and proxy header claims from training knowledge. |

**Overall confidence:** MEDIUM-HIGH. Phase 93 is HIGH. Phase 94 is MEDIUM until the reproductions run. Phase 95 depends on facts not yet in hand.

### Gaps to Address

- Production topology (how the NAS deployment is fronted; actual `request.client.host` and `url.scheme` seen): ask the owner and gather live evidence in Phase 95; do not assume.
- Browser behavior (Origin on cross-origin POST, `SameSite=Lax` and `Sec-Fetch-Site` semantics): confirm in real browsers in Phase 94 before ruling Origin or cookie items out.
- uvicorn does not handle `X-Forwarded-Host`: verify in the installed source before designing the Origin fix.
- `ROOT_PATH` end-to-end behavior and whether subpath deployments ever worked with auth on: reproduce with a real uvicorn server first.
- anyio `CapacityLimiter` per-loop lifecycle under `asyncio_mode=auto`: design the lazy getter and its test reset in Phase 93 planning.
- Limiter dict eviction (`_MAX_TRACKED_IPS`) with spoofed IPs: test in Phase 94; fix only if an attacker can flush a victim's record in a supported configuration.
- Basic-mode response when limited (429 versus 401) and bucket separation: owner decision 1.
- Reset-confirm uses a separate `last_reset_time` limiter; any limiter change must be consistent across both, or the difference documented.

## Sources

### Primary (HIGH confidence)
- Repository source: `triggarr/auth.py`, `triggarr/web/middleware.py`, `triggarr/web/security.py`, `triggarr/__main__.py`, `triggarr/web/routes.py` (login, setup, change-password, reset-confirm, limiter), `tests/conftest.py`, `tests/test_root_path.py`, `tests/test_middleware.py`, `tests/test_auth_routes.py`, `README.md` proxy section, `.planning/PROJECT.md` (v2.15 section)
- `uv.lock` versions; installed `starlette.concurrency`, `uvicorn.middleware.proxy_headers` and uvicorn `h11_impl.py` (root_path prefixing) sources

### Secondary (MEDIUM confidence)
- Local timing test of bcrypt 5.0.0, 4 serial vs 4 threaded `checkpw`, 2026-11-30 (hardware dependent)
- Servarr wiki (Radarr settings); Jellyfin networking docs and the 10.10.7 Known Proxies change; Home Assistant core issue #188424

### Tertiary (LOW confidence, needs validation)
- Browser claims (Origin on cross-origin POST, `SameSite=Lax`, `Sec-Fetch-Site`), htmx CSP behavior, general asyncio details, third-party Sonarr/Radarr proxy write-ups (SSD Nodes), uvicorn `X-Forwarded-Host` handling

---
*Research completed: 2026-11-30*
*Ready for roadmap: yes*
