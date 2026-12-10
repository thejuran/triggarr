---
phase: 95-compatibility-verification
plan: 01
subsystem: testing
tags: [harness, docker, reverse-proxy, tdd]
requires: []
provides:
  - "tests/harness/stack.py: extra_env/network_alias on Triggarr builders, proxy_run_args, start_proxy, client_run_args, run_client, start_client, container_ip, network_subnet, create_network(subnet=), create_network_with_free_subnet"
  - "tests/harness/net_client.py: stdlib-only wrong-password sign-in sender"
  - "tests/harness/arr_stub.py: api_request_times in /__control/state"
affects: [95-02, 95-03]
tech-stack:
  added: []
  patterns: ["pure argv builders plus thin start helpers that record on the session before docker run"]
key-files:
  created:
    - tests/harness/net_client.py
    - tests/test_ci_harness_net_client.py
  modified:
    - tests/harness/stack.py
    - tests/harness/arr_stub.py
    - tests/test_ci_harness_stack.py
    - tests/test_ci_harness.py
key-decisions:
  - "Proxy images must be digest-pinned (name@sha256:<64 hex>); proxy mounts are read-only only"
  - "TRUSTED_PROXY_IPS=* refused by the harness; PUID/PGID cannot be overridden through extra_env"
  - "net_client has no password argument; only the constant wrong-password can be sent"
requirements-completed: [COMPAT-02, COMPAT-03]
duration: ~25min
completed: 2026-12-02
---

# Phase 95 Plan 01: Harness building blocks Summary

The built-image harness can now start Triggarr with env vars and a network alias, start a digest-pinned proxy at a fixed address on a test network, run a second-address wrong-password client, and read per-request arrival times from the stand-in media app.

## Commits

- 55d7be0f `test(95-01)` harness builders for env, proxies, clients and addressing (RED: 32 failing)
- 9fbb3976 `feat(95-01)` harness builders for env, proxies, clients and addressing (GREEN)
- 81befa0c `test(95-01)` stub request times and wrong-password client (RED)
- 2bd899c6 `feat(95-01)` stub request times and wrong-password client (GREEN)

## Verification (observed)

- `uv run pytest tests/test_ci_harness.py tests/test_ci_harness_net_client.py tests/test_ci_harness_stack.py`: 158 passed.
- `uv run pytest tests/ -x -q`: 4701 passed, 1 skipped.
- `uv run ruff check triggarr/ tests/`: all checks passed.
- No file under `triggarr/` changed.
- Run against real Docker: `create_network_with_free_subnet` created a network on 10.213.108.0/24 and `network_subnet` read the same value back (network torn down afterwards). `container_ip`, `proxy_run_args` and `client_run_args` were verified through unit tests with stubbed `run_docker` only; the `container_ip` Go template and `--ip` use were not run against a real container, and no real proxy or client container was started in this plan.

## For later plans

- Network aliases: `proxy_run_args` defaults the alias to `proxy`; pass `network_alias="triggarr"` to `start_triggarr` so a proxy reaches `triggarr:8484`.
- `create_network_with_free_subnet` returns `(name, subnet)`, using `10.213.N.0/24`; a fixed `--ip` only works on such a user-subnet network.
- `run_client` returns the client's stdout (one JSON line: `statuses`, `errors`, `elapsed`); it raises on non-zero exit. `net_client` reads URL scheme `http(s)` only, does not follow redirects, and `--insecure` is for throwaway test certificates.
- `net_client.xff_for(i)` is distinct for 762 consecutive values (3 documentation ranges x 254 hosts).
- Stub times are `time.monotonic()` values from the stub container's clock (not comparable to the test runner's clock); only differences between them are meaningful. The list is capped at the most recent 10,000.
- `container_ip`/`network_subnet` raise `ValueError` on bad output; `create_network_with_free_subnet` raises `SmokeCheckError` when candidates run out.

## Deviations from Plan

None - plan executed as written. Minor note: the module constant `CLIENT_SCRIPT_PATH` (absolute path to `net_client.py`) was added to `stack.py` to implement the plan's "script path defaults to the absolute path" rule.

## Assumption Drift (advisory)

None.

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

Files tests/harness/net_client.py and tests/test_ci_harness_net_client.py exist; commits 55d7be0f, 9fbb3976, 81befa0c, 2bd899c6 exist on the branch.
