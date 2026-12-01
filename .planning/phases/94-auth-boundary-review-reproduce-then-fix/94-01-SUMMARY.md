---
phase: 94-auth-boundary-review-reproduce-then-fix
plan: 01
subsystem: testing
tags: [uvicorn, pytest, auth, sub-path, rate-limit, proxy-headers]

requires: []
provides:
  - "tests/realserver.py: RealServer (thread-hosted uvicorn on a pre-bound socket), build_production_app, raw_request, proxied_path"
  - "Real-server evidence on h11 and httptools for rows R2a, R3, R4a, R4b, R4c, R5, R7, R11"
affects: [94-05, 94-06, 94-09, 94-10, 94-12]

tech-stack:
  added: []
  patterns:
    - "Reproduced defect = test of correct behavior with xfail(strict=True, reason='REPRODUCED R<id>: ...')"

key-files:
  created: [tests/realserver.py, tests/test_boundary_realserver.py]
  modified: []

key-decisions:
  - "R4c reproduced in the supported trusted-proxy configuration; classification left to plan 94-05, fix to 94-06"

requirements-completed: [BNDRY-01]

duration: 15min
completed: 2026-12-01
---

# Phase 94 Plan 01: Real-server boundary characterization Summary

**Real-uvicorn test fixture on both HTTP parsers; reproduces the sub-path defect (R3) and limiter eviction (R4c) as strict-xfail tests, with no production change.**

First finding: no exploitable bypass. F1 and F2 (one real address creating more than one limiter record) pass, and no R2a path probe reached the settings page.

## Accomplishments

- `RealServer` cleans up on normal exit, failed startup and failed construction (each tested: thread dead, socket closed, port refuses connections).
- `proxied_path` models a prefix-stripping proxy for the sub-path flow tests in plan 94-09.
- 77 tests in `tests/test_boundary_realserver.py`: 59 pass, 18 strict-xfail.

## Per-row results (both parsers)

| Row | Tests | Marked? | Observed |
|-----|-------|---------|----------|
| R3 sub-path | `test_subpath_*` | Yes (REPRODUCED R3) | With `root_path=/triggarr` and prefix stripped: `/health`, `/login`, `/static/...`, `/reset/request` all 401 (exempt check sees `/triggarr/...`); unauthenticated redirect Location is `/login?next=/triggarr/settings` (login not prefixed); setup/login redirect tests fail. `/settings` rendered links already carry the prefix (passes, unmarked); `/reset/request` page unreachable (marked). Unstripped `GET /triggarr/health` -> 401 (unmarked observation for COMPAT-03). |
| R4a | `test_client_addr_untrusted_proxy_shares_one_bucket` | No | Untrusted proxy: all attempts counted under `127.0.0.1`. |
| R4b | `test_client_addr_trusted_proxy_uses_forwarded_address`, `..._trust_everything_allows_spoofed_keys` | No | Trusted: key is forwarded address; `*` trust: 3 invented addresses -> 3 keys. |
| R5 | `test_secure_flag_*` | No | Trusted https: Secure, HttpOnly, SameSite=lax, Path=/; untrusted: no Secure. |
| R7 | `test_client_addr_forwarded_host_*`, `..._browser_post_not_blocked` | No | Foreign Origin 403 despite X-Forwarded-Host; matching Origin/Host via trusted proxy not 403. |
| R2a | `test_path_probe_*` | No | All 6 bypass probes 302/401/404 and never the settings page; `/%6Cogin` -> 200 login page; `//login` and `//health` -> 401. |
| R11 | `test_slash_redirect_*` | No | `/login/` -> 307, Location absolute from Host (`http://127.0.0.1:<port>/login`). |
| R4c eviction | `test_evict_*` (F1-F5) | F3 only | F1 pass: forged headers, direct access, one key `127.0.0.1`, stays 429. F2 pass: trusted proxy, one real address, one key, stays 429. F3 marked: a used-up IPv6 address is evicted after 4 other real addresses (the scaled table size) each send one request and returns with a fresh allowance (200, 1 record). F4 pass: 3 other addresses, still 429 with 10 entries. F5 pass: each /64 address has its own record. |

R4c cost to an attacker: table size in distinct real addresses, so 4 at the scaled capacity and 10,000 in production (one /64 owner can supply that). Eviction drops the record with the oldest first timestamp, which is a used-up record. Group F uses no `*` trust.

## Verification (observed)

- `uv run pytest tests/test_boundary_realserver.py -q -rx`: 59 passed, 18 xfailed (16 REPRODUCED R3, 2 REPRODUCED R4c), about 16 s.
- `--runxfail`: 18 failed, 59 passed; failing tests are exactly the marked Group A and F3 tests. `-k evict --runxfail`: 2 failed, 8 passed.
- `uv run ruff check tests/realserver.py tests/test_boundary_realserver.py`: clean.
- `git diff 51c951d5 --stat -- triggarr/`: empty. Full suite not run (plan 94-05 owns it, per plan).

## Task Commits

1. Real-uvicorn fixture: `8b3e929b`
2. Sub-path, client address, Secure flag, path probes: `fe5662a1`
3. Limiter eviction (R4c): `fc9c2cb5`

## Deviations from Plan

None in scope. Minor test-authoring notes: the `/settings` rendered-links case and `/reset/request` case share one test, so `/reset/request` carries a per-parameter strict xfail while `/settings` is unmarked ("not reproduced"). A pytest parameter named `page` collided with a plugin fixture and was renamed `url`.

## Known Stubs

None.

## Self-Check: PASSED

Files tests/realserver.py and tests/test_boundary_realserver.py exist; commits 8b3e929b, fe5662a1, fc9c2cb5 exist.
