---
phase: 95
slug: compatibility-verification
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-02
---

# Phase 95 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `95-RESEARCH.md` → "Validation Architecture". The planner fills the per-task map.
> Revised 2026-12-02 after the plan check: 14 plans; every task that changes a helper or a contract has a fast check that needs no Docker; built-image suites are integration gates with their real run times stated.
> Revised again 2026-12-02 (plan check, second round): still 14 plans and the same waves. The review at the pre-merge boundary is named a pre-merge checkpoint review and the standing phase-execution review stays after all plans; urgent fixes have their own dependency and recording contract; the verdict check is resolution-aware; task verify blocks name the fast check and label the integration gate; cleanup checks are scoped to the run's own session; plan 95-13 leaves no SUMMARY on an unsuccessful exit.
> Revised a third time 2026-12-02 (plan check, third round, owner-approved): still 14 plans and the same waves. "Product code unchanged" in the characterization plans is judged by each plan's own commits, and a recorded urgent fix is an allowed difference from the baseline; a minor item the owner sends to the backlog after its fix proved large has a recorded end state, checked by one unit-tested routing-record check that plans 95-09 and 95-12 share; the hand-off after plan 95-03 Task 2 is mandatory; plans 95-11 and 95-12 check only their own commits; plans 95-03 and 95-04 separate the fast check from the integration gate.
> Revised 2026-12-06 (fix plans for M20, written under plan 95-09's fix-plan contract after the gate's first run routed M20 `large`; revised the same day after the plan check): 18 plans in 13 waves. Four fix plans run one at a time: 95-15 (wave 5, after 95-08: helper, handler redirects, signed-out pages), 95-16 (wave 6: the trailing-slash redirect, brought into scope by the owner's "all internal links and redirects" decision), 95-17 (wave 7: page frame and dashboard), 95-18 (wave 8: Settings and History, the every-page test, marker removal, the Resolution cell). Plan 95-09 now depends on 95-08 and all four and moves to wave 9, plans 95-10 and 95-11 to wave 10, 95-12 to wave 11, 95-13 to wave 12 and 95-14 to wave 13. No other plan's content changed. Plan 95-16 changes the facts of row R11 and raises the `compat-matrix` minimum to the new test count; plans 95-10 and 95-12 were aligned the same day to read R11, the Host-rewrite behavior, M20 and "Docs to update" from the post-fix records (95-16-SUMMARY.md, 95-18-SUMMARY.md, 95-MATRIX-VERDICTS.md).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (asyncio_mode=auto), pytest-playwright 0.10.0, httpx 0.28.1 |
| **Config file** | `pyproject.toml` (pytest section); `tests/e2e`, `tests/browser_boundary` and new `tests/compat` use their own conftests and are excluded from the default run by `collect_ignore` |
| **Quick run command** | `uv run pytest tests/test_ci_harness_stack.py tests/test_compat_package.py tests/test_compat_envs.py tests/test_compat_burst.py tests/test_github_workflows.py tests/test_boundary_verdicts.py -x -q && uv run ruff check triggarr/ tests/` (files that do not exist yet are left out until their plan creates them) |
| **Collection check** (`COLLECT <module>`) | `TRIGGARR_E2E_IMAGE=probe uv run pytest <module> --collect-only -q -p no:cacheprovider --tracing off --screenshot off --video off` : imports the module, resolves fixtures and parameters, starts no container |
| **Full suite command** | `uv run pytest tests/ -x -q` plus the Docker-backed suites (`tests/e2e`, `tests/compat`) against `triggarr:local` with `TRIGGARR_E2E_IMAGE` and `EXPECTED_IMAGE_ID` set and capture off |

### Realistic latency

| Check | Expected time | When it runs |
|-------|---------------|--------------|
| Quick run command | about 30 s | after every task commit |
| A single no-Docker unit file (`test_compat_package.py`, `test_compat_envs.py`, `test_compat_burst.py`, `test_junit_gate.py`, `test_fix_routing.py`, `test_compat_docs_in_sync.py`, `test_compat_verdicts.py`) | under 10 s each | inside the task that changes the helper |
| `COLLECT <module>` | about 5 s | after editing a `tests/compat` module, before any Docker run |
| Default suite `uv run pytest tests/ -x -q` | about 2 min | end of every plan |
| `tests/compat/test_matrix_direct.py` on the image | about 1.5 min | integration gate, plan 95-03 |
| `tests/compat/test_direct_and_apikey.py -k "api_key or basic"` | about 1.5 min | integration gate, plan 95-04 Task 1 |
| `tests/compat/test_direct_and_apikey.py` (with the two burst cases, each waits a full scheduler minute) | about 5 min | integration gate, plan 95-04 Task 3 |
| `tests/compat/test_matrix_nginx.py` (23 tests, 5 environments) | about 6 min | integration gate, plan 95-05 |
| `tests/compat/test_matrix_traefik_caddy.py` (16 tests) | about 4 min | integration gate, plan 95-06 |
| `tests/compat/test_matrix_subpath.py` (22 tests) | about 5 min (about 9 min together with the Traefik and Caddy module, which is how plan 95-06 Task 3 runs it) | integration gate, plan 95-06 |
| `tests/e2e -m credential_pages` on the image | about 3 min | integration gate, plan 95-02 |
| Whole `tests/compat` package | about 20 min locally; CI job bound 30 min | plan 95-07 (once, for the count), plan 95-09 gate only if a fix was made, plan 95-12 final record |

Docker-backed runs are integration gates, not per-commit samples. They take minutes because they start the shipped image, real proxies and a browser; the burst test also has to wait for a real one-minute schedule.

---

## Sampling Rate

- **After every task commit:** the quick run command (about 30 s), plus the task's own fast check from the map below
- **After editing a `tests/compat` module:** `COLLECT <module>` before the Docker-backed run
- **At the end of every plan:** `uv run pytest tests/ -x -q` and the plan's integration gate, if it has one
- **Before `/bm:verify-work`:** full suite green and all required CI jobs green on the PR head (compat-matrix, browser-e2e, browser-boundary, image-smoke)
- **Max feedback latency for a fast check:** 60 seconds. Integration gates are listed with their own times and are never the only check a helper change gets.

---

## Per-Task Verification Map

Docker-backed commands need `TRIGGARR_E2E_IMAGE=triggarr:local`, `EXPECTED_IMAGE_ID` from `docker image inspect`, and `--browser chromium --tracing off --screenshot off --video off`; this is written as "(image)" below.

How the two columns appear in the plans: in plans 95-02 to 95-06 each task's `<verify>` block has the fast check in `<automated>` and the slower run in a separate `<integration_gate expected="...">` element; both must pass. No `<automated>` command in those plans starts a container or runs the whole default suite. Plan 95-09 Task 2 follows the same split (record checks in `<automated>`, the rebuilt-image runs in the gate).

Scope of state checks: cleanup checks in plans 95-03 to 95-06 count only containers and networks labelled with the run's own session id (read from `E2E_SESSION_RECORD`), because plans of the same wave run at the same time. Plan 95-08 checks only the paths its own `docs(95-08)` commits changed, never a clean working tree, because plan 95-07 runs beside it and tracking files may carry unrelated in-flight edits. The same ownership rule holds elsewhere: plans 95-02 to 95-06 check that their OWN commits (subjects `<type>(95-0N)`) touched nothing under `triggarr/`, and a difference from the Phase 95 baseline that an `URGENT_FIXED:` line accounts for is allowed (plan 95-03 and plan 95-08 also run the attribution check); plan 95-11's no-op branch checks that its own commits hold nothing but its SUMMARY and that the files it alone creates do not exist, because plan 95-10 edits `tests/` in the same wave; plan 95-12 checks that its own commits touched no tracking file, and does not require STATE.md or REQUIREMENTS.md to be clean.

Mandatory hand-off: plan 95-03 stops after Task 2 with a committed hand-off record and a checkpoint; a fresh executor runs Task 3, whose fast check requires that record and its `RESUMED:` line.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command (fast check, under 60 s) | Integration Gate (expected time) | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|--------------------------------------------|----------------------------------|-------------|--------|
| 95-01-T1 | 01 | 1 | COMPAT-02, COMPAT-03 | T-95-01, T-95-02, T-95-03, T-95-05 | argv-only docker calls; digest-pinned proxy refs; `TRUSTED_PROXY_IPS=*` refused | unit (TDD) | `uv run pytest tests/test_ci_harness_stack.py -x -q` | none needed | extend | ⬜ pending |
| 95-01-T2 | 01 | 1 | COMPAT-02, COMPAT-03 | T-95-04 | client has no password argument, prints counts only | unit (TDD) | `uv run pytest tests/test_ci_harness.py tests/test_ci_harness_net_client.py -x -q` | default suite (2 min) | new (W0) | ⬜ pending |
| 95-02-T1 | 02 | 1 | COMPAT-01 | T-95-08, T-95-09 | disposable fixture from the released v2.14.0 image; gitleaks clean | unit + scanner | `uv run pytest tests/test_legacy_fixture.py -x -q` and `gitleaks git --redact` | none needed | new (W0) | ⬜ pending |
| 95-02-T2 | 02 | 1 | COMPAT-01 | T-95-06, T-95-07 | reset token and cookies registered before use; capture off | e2e browser | `TRIGGARR_E2E_IMAGE=probe uv run pytest tests/e2e --collect-only -q -m credential_pages --tracing off --screenshot off --video off` and `uv run pytest tests/test_e2e_secret_hygiene.py tests/test_e2e_capture_guard.py -x -q` | `uv run pytest tests/e2e -m credential_pages` (image) (3 min) | new (W0) | ⬜ pending |
| 95-02-T3 | 02 | 1 | COMPAT-01 | T-95-10 | required job cannot pass without the new tests | unit (CI wiring) | `uv run pytest tests/test_github_workflows.py tests/test_required_jobs_no_skip.py tests/test_ci_gate.py -x -q` | none needed | extend | ⬜ pending |
| 95-03-T1 | 03 | 2 | COMPAT-03 | T-95-14 | proxy images pinned by digest in one place; package out of the default run | unit (TDD) | `uv run pytest tests/test_compat_package.py -x -q` | none needed | new (W0) | ⬜ pending |
| 95-03-T2 | 03 | 2 | COMPAT-03 | T-95-12, T-95-13, T-95-16, T-95-69 | one network and one stand-in per environment; ordered teardown; capture guard; one trusted address only; mandatory hand-off record committed, then stop | unit (TDD) | `uv run pytest tests/test_compat_envs.py tests/test_compat_package.py tests/test_e2e_capture_guard.py -x -q` and `uv run ruff check tests/` | default suite (2 min) | new (W0) | ⬜ pending |
| 95-03-T3 | 03 | 2 | COMPAT-03 | T-95-11, T-95-15, T-95-70 | forged forwarded headers ignored on direct access; limit sequences pinned for shared and separate allowances; run by a fresh executor; own commits touch no product code | unit (TDD) + matrix (direct row) | hand-off record check, `uv run pytest tests/test_compat_package.py tests/test_compat_envs.py -x -q`, `COLLECT tests/compat/test_matrix_direct.py` and the own-commit check on `triggarr/` | `uv run pytest tests/compat/test_matrix_direct.py -q` (image) (1.5 min) | new (W0) | ⬜ pending |
| 95-04-T1 | 04 | 3 | COMPAT-02 | T-95-18, T-95-20, T-95-21 | API key and Basic work without Origin/Referer; Basic limit in force | built-image integration | `COLLECT tests/compat/test_direct_and_apikey.py` and `uv run ruff check tests/` | `uv run pytest tests/compat/test_direct_and_apikey.py -q -k "api_key or basic"` (image) (1.5 min) | new (W0) | ⬜ pending |
| 95-04-T2 | 04 | 3 | COMPAT-02 | T-95-17 | a hollow burst and a started-then-hung cycle are rejected by the rules | unit (TDD, negative controls) | `uv run pytest tests/test_compat_burst.py -x -q` | none needed | new (W0) | ⬜ pending |
| 95-04-T3 | 04 | 3 | COMPAT-02 | T-95-17, T-95-19 | real account name hashed; cycle starts within 5 s and completes with the same grade during the burst; health median under 1 s | built-image integration (timing) | `uv run pytest tests/test_compat_burst.py -x -q`, `COLLECT tests/compat/test_direct_and_apikey.py` and the own-commit check on `triggarr/` | `uv run pytest tests/compat/test_direct_and_apikey.py -q` (image) (5 min) | new (W0) | ⬜ pending |
| 95-05-T1 | 05 | 3 | COMPAT-03 | T-95-22, T-95-24, T-95-26 | Secure cookie, per-client limit, cross-site refusal behind nginx | matrix (nginx) | `COLLECT tests/compat/test_matrix_nginx.py` | `uv run pytest tests/compat/test_matrix_nginx.py -q -k "nginx_trusted or nginx_untrusted"` (image) (2.5 min) | new (W0) | ⬜ pending |
| 95-05-T2 | 05 | 3 | COMPAT-03 | T-95-23, T-95-25 | forged `X-Forwarded-Host` not trusted; default-Host behavior pinned | matrix (nginx-host-rewrite) | `COLLECT tests/compat/test_matrix_nginx.py` | `uv run pytest tests/compat/test_matrix_nginx.py -q -k host_rewrite` (image) (1 min) | new (W0) | ⬜ pending |
| 95-05-T3 | 05 | 3 | COMPAT-03 | T-95-22, T-95-27 | SWAG-style on port 443; the shipped custom-port file exercised in a real browser on another port; default file pinned as the negative case | matrix (swag-style, swag-style-custom-port) | `COLLECT tests/compat/test_matrix_nginx.py` and `uv run pytest tests/test_compat_package.py -q` | `uv run pytest tests/compat/test_matrix_nginx.py -q` (image) (6 min) | new (W0) | ⬜ pending |
| 95-06-T1 | 06 | 3 | COMPAT-03 | T-95-28, T-95-30, T-95-31 | Traefik sets forwarded headers itself; no API exposed | matrix (traefik) | `COLLECT tests/compat/test_matrix_traefik_caddy.py` | `uv run pytest tests/compat/test_matrix_traefik_caddy.py -q -k traefik` (image) (2 min) | new (W0) | ⬜ pending |
| 95-06-T2 | 06 | 3 | COMPAT-03 | T-95-28, T-95-30, T-95-31 | Caddy sets forwarded headers itself; admin off | matrix (caddy) | `COLLECT tests/compat/test_matrix_traefik_caddy.py` | `uv run pytest tests/compat/test_matrix_traefik_caddy.py -q` (image) (4 min) | new (W0) | ⬜ pending |
| 95-06-T3 | 06 | 3 | COMPAT-03 | T-95-29, T-95-32 | redirects keep the prefix; protected pages stay protected | matrix (sub-path x3) | `COLLECT tests/compat/test_matrix_subpath.py tests/compat/test_matrix_traefik_caddy.py` | `uv run pytest tests/compat/test_matrix_subpath.py tests/compat/test_matrix_traefik_caddy.py -q` (image) (9 min) | new (W0) | ⬜ pending |
| 95-07-T1 | 07 | 4 | COMPAT-02, COMPAT-03 | T-95-33, T-95-34, T-95-35, T-95-36, T-95-37, T-95-38 | required job, no skip, junit gate, junit-only upload | unit (CI wiring, TDD) | `uv run pytest tests/test_github_workflows.py tests/test_ci_gate.py tests/test_required_jobs_no_skip.py -x -q` | whole `tests/compat` once for the test count (image) (20 min) | extend | ⬜ pending |
| 95-07-T2 | 07 | 4 | COMPAT-02, COMPAT-03 | T-95-33 | release blocked without the matrix | unit (Node, TDD) | `node --test .github/scripts/*.test.cjs .claude/plugins/planchk-router/test/planchk-router.test.mjs` | none needed | extend | ⬜ pending |
| 95-08-T1 | 08 | 4 | COMPAT-03 | T-95-40, T-95-41, T-95-42 | markers, summaries and table agree; urgent-fix evidence imported as fixed lines; baseline recorded, and any product change since it attributed to a recorded urgent fix; nothing exploitable classed for the owner | record check | grep gates on `95-MATRIX-VERDICTS.md` and `95-OWNER-DECISIONS.md`, plus the owned-path check on this plan's `docs(95-08)` commits (plan verify, under 5 s) | none needed | new | ⬜ pending |
| 95-08-T2 | 08 | 4 | COMPAT-03 | T-95-41 | owner decision never auto-selected; only minor large items are asked | checkpoint (owner, conditional) | owned-path check on this plan's `docs(95-08)` commits (plan verify, under 5 s) | none needed | n/a | ⬜ pending |
| 95-08-T3 | 08 | 4 | COMPAT-03 | T-95-39, T-95-40 | decisions recorded machine-readably; no forwarded-host option | record check | grep gates on `95-OWNER-DECISIONS.md` and the owned-path check (plan verify, under 5 s) | none needed | new | ⬜ pending |
| 95-15-T1 | 15 | 5 | COMPAT-03 | T-95-75, T-95-77, T-95-78 | signed-out pages in every state and every handler redirect pinned first, with and without a sub-path; the address check itself tested against an absolute address and a dropped prefix; RED evidence must be the expected assertions | unit (TDD, RED) | `uv run pytest tests/test_compat_regressions.py -q`, then the same with `--runxfail -rf`: exactly five `FAILED` assertion lines, no `ERROR` (under 30 s) | none needed | new (W0) | ⬜ pending |
| 95-15-T2 | 15 | 5 | COMPAT-03 | T-95-74, T-95-75, T-95-76, T-95-77 | one helper builds in-app addresses from the route table and root path only; no Host or forwarded header read; exactly one leading slash; middleware, security and limiter files untouched | unit (TDD, GREEN) | `uv run pytest tests/test_app_path.py tests/test_compat_regressions.py tests/test_root_path.py tests/test_boundary_paths.py tests/test_auth_routes.py -x -q`, ruff and the source greps (under 60 s) | default suite (2 min) | new (W0) | ⬜ pending |
| 95-15-T3 | 15 | 5 | COMPAT-03 | T-95-76, T-95-79 | real-proxy form tests state the same-origin form; the Host-rewriting and port-dropping cases stay refusals; M20 browser markers kept unless the flow already passes | matrix (nginx, Traefik, Caddy, sub-path) + record check | `COLLECT` of the two changed modules, `uv run pytest tests/test_compat_package.py tests/test_compat_regressions.py -q`, name and comment greps (under 30 s) | rebuild, then the nginx, Traefik and Caddy and sub-path modules (image) (15 min) | extend | ⬜ pending |
| 95-16-T1 | 16 | 6 | COMPAT-03 | T-95-80, T-95-83, T-95-85 | the trailing-slash redirect pinned first on a real server, with and without a sub-path; what must not change (404, sign-in check first, no other-site address) pinned as passing | unit on a real server (TDD, RED) | `uv run pytest tests/test_compat_regressions.py -q`, then with `--runxfail -rf`: exactly two `FAILED` assertion lines naming an `http://` Location (under 40 s) | none needed | extend | ⬜ pending |
| 95-16-T2 | 16 | 6 | COMPAT-03 | T-95-80, T-95-81, T-95-82, T-95-83, T-95-84 | own redirect in the router's not-found slot, same decision as the framework, path-only Location with the sub-path, no header read; installed by production and the test builder alike | unit (TDD, GREEN) | `uv run pytest tests/test_compat_regressions.py tests/test_boundary_realserver.py tests/test_boundary_paths.py tests/test_boundary_verdicts.py tests/test_app_path.py -x -q`, ruff and the source greps (under 60 s) | default suite (2 min) | extend | ⬜ pending |
| 95-16-T3 | 16 | 6 | COMPAT-03 | T-95-81, T-95-82 | `/login/` leads to the public page behind unlisted nginx, Traefik and Caddy and with Host rewritten; listed, sub-path and direct rows unchanged; R11 records state the present facts; the `compat-matrix` minimum raised to the collected count | matrix + record check + CI wiring | `COLLECT` of the two changed modules, `uv run pytest tests/test_compat_package.py tests/test_boundary_verdicts.py tests/test_github_workflows.py tests/test_ci_gate.py tests/test_required_jobs_no_skip.py -q`, collected count equals the pinned minimum, name greps (under 60 s) | rebuild, then the nginx, Traefik and Caddy, sub-path and direct modules (image) (17 min) | extend | ⬜ pending |
| 95-17-T1 | 17 | 7 | COMPAT-03 | T-95-88, T-95-90 | dashboard, fragments and page frame pinned first in each conditional state (no apps, two instances, disconnected app, migration notice, log level, update available); a state that does not render fails; navigation highlight pinned as it is | unit (TDD, RED) | `uv run pytest tests/test_compat_regressions.py -q`, then with `--runxfail -rf`: exactly three `FAILED` assertion lines (under 40 s) | none needed | extend | ⬜ pending |
| 95-17-T2 | 17 | 7 | COMPAT-03 | T-95-86, T-95-87, T-95-88, T-95-89 | nine templates only; no Python change; same paths as before minus scheme and host | unit (TDD, GREEN) + matrix sample | `uv run pytest tests/test_compat_regressions.py tests/test_app_path.py tests/test_root_path.py tests/test_header_redesign.py tests/test_header_favicon.py tests/test_log_viewer.py tests/test_app_cards.py tests/test_activity_rail.py tests/test_stats_health.py -x -q`, ruff and the source greps (under 60 s) | default suite, rebuild, direct and nginx listed and unlisted rows (image) (8 min) | extend | ⬜ pending |
| 95-18-T1 | 18 | 8 | COMPAT-03 | T-95-94, T-95-96 | Settings and History pinned first in each conditional state (no instance, two instances, refused-save notices, password-form outcomes, empty history, several instances, filters on, middle page of three); every GET route classified and checked; mutation tests for an absolute address, a dropped prefix and an unclassified route | unit (TDD, RED) | `uv run pytest tests/test_compat_regressions.py -q`, then with `--runxfail -rf`: exactly five `FAILED` assertion lines (under 60 s) | none needed | extend | ⬜ pending |
| 95-18-T2 | 18 | 8 | COMPAT-03 | T-95-91, T-95-92, T-95-93, T-95-94, T-95-95 | three templates only; no absolute in-app address left; cross-site refusal intact; unlisted-proxy cookie still not Secure; no `REPRODUCED M20` marker left | unit (TDD, GREEN) + matrix | `uv run pytest tests/test_compat_regressions.py tests/test_app_path.py tests/test_root_path.py tests/test_boundary_paths.py -x -q`, ruff, source greps and `COLLECT` (under 60 s) | default suite, rebuild, nginx, Traefik and Caddy, sub-path and direct modules, `tests/e2e -m credential_pages` (image) (22 min) | extend | ⬜ pending |
| 95-18-T3 | 18 | 8 | COMPAT-03 | T-95-96 | M20 recorded `fixed (<commit>, plan 95-18)` only after the real-browser tests pass unmarked; routing history untouched; README and SECURITY left to plan 95-10 | record check | grep gates on `95-MATRIX-VERDICTS.md` and the own-commit check (under 5 s) | none needed | n/a | ⬜ pending |
| 95-09-T0 | 09 | 9 | COMPAT-01..03 | T-95-47, T-95-73 | a minor item whose fix proved large is decided by the owner in person, never auto-selected; serious, urgent and `pending-fix` items are refused | checkpoint (owner, conditional) | own-commit check on this plan's `docs(95-09)` commits (plan verify, under 5 s) | none needed | n/a | ⬜ pending |
| 95-09-T1 | 09 | 9 | COMPAT-01..03 | T-95-47, T-95-71, T-95-73 | every mandatory fix routed to a bounded fix plan, one at a time; none deferred for size; an urgent fix never waits for this gate; the owner's reclassification answer recorded with the routing history kept | record check (gate) | grep gates on `95-FIX-ROUTING.md`, no pending reclassification, own-commit check (plan verify, under 5 s) | none needed | new | ⬜ pending |
| 95-09-T2 | 09 | 9 | COMPAT-01..03 | T-95-43, T-95-44, T-95-45, T-95-46, T-95-73 | no forwarded-host trust; Phase 94 rules intact; fail-before proof for each fix; a routed item ends fixed or sent to the backlog by the owner, nothing else | unit (TDD) + record check (gate) | `uv run pytest tests/test_fix_routing.py -x -q`, `uv run python tests/harness/fix_routing.py --phase-dir <phase dir>`, gate-line grep, and the baseline check `git diff --quiet 7e5175ec… HEAD -- triggarr/` when nothing was fixed (under 20 s) | only if an item was routed: default suite, whole `tests/compat`, `tests/e2e` credential run, three-engine suite (about 30 min) | new (W0) | ⬜ pending |
| 95-10-T1 | 10 | 10 | COMPAT-03 | T-95-48, T-95-49, T-95-52 | docs match tested files; `*` only as a warning; no forwarded-host advice | unit (TDD) | `uv run pytest tests/test_compat_docs_in_sync.py -q -k "every_example_file or guide_names or add_no_trust"` | none needed | new (W0) | ⬜ pending |
| 95-10-T2 | 10 | 10 | COMPAT-03 | T-95-48, T-95-49 | README states every needed setting | unit | `uv run pytest tests/test_compat_docs_in_sync.py tests/test_docs_accuracy.py tests/test_compat_package.py -x -q` | default suite (2 min) | extend | ⬜ pending |
| 95-11-T1 | 11 | 10 | COMPAT-01, COMPAT-03 | T-95-51, T-95-65 | only exact owner-approved test cases may be expected failures; eight mutation tests | unit (TDD, verdict-gated) | `uv run pytest tests/test_junit_gate.py -x -q` (or the skipped-branch check: this plan's own commits hold nothing but its SUMMARY and the files it alone creates do not exist) | one run of the affected suite for exact identifiers (image), only if an owner-backlog item exists | conditional | ⬜ pending |
| 95-11-T2 | 11 | 10 | COMPAT-01, COMPAT-03 | T-95-51, T-95-66 | unaffected jobs keep zero skips; no count option | unit (CI wiring, verdict-gated) | `uv run pytest tests/test_github_workflows.py tests/test_ci_gate.py tests/test_required_jobs_no_skip.py tests/test_junit_gate.py -x -q` (or the skipped-branch check) | Node guard tests (20 s) | conditional | ⬜ pending |
| 95-12-T1 | 12 | 11 | COMPAT-03 | T-95-50, T-95-72 | Phase 94 rows carry real-proxy evidence that resolves to real tests; a fixed row needs its fixing plan and an owner-backlogged row needs the owner's exact decision in both decision files | unit (TDD) | `uv run pytest tests/test_boundary_verdicts.py -x -q` | none needed | extend | ⬜ pending |
| 95-12-T2 | 12 | 11 | COMPAT-03 | T-95-50, T-95-67, T-95-68, T-95-73 | records, decisions, fix gate, markers and CI gates agree; a routed item is fixed or closed by the owner's recorded backlog decision (plan 95-09's check, with negative controls); COMPAT-04 recorded as open; the phase-execution review recorded as due after plan 95-14; nothing pushed; own commits touch no tracking file | unit (TDD) | `uv run pytest tests/test_boundary_verdicts.py tests/test_compat_verdicts.py -x -q` and the own-commit check | final complete runs for the record: default suite, whole `tests/compat`, `tests/e2e` credential run, three-engine suite (about 30 min) | new | ⬜ pending |
| 95-13-T1 | 13 | 12 | COMPAT-04 | T-95-55, T-95-57 | pre-merge boundary reached; merge, CI and published image verified by SHA; a failed precondition leaves `LIVE_CHECK_STATUS: blocked` and no SUMMARY | record check (post-merge) | grep gates on `95-LIVE-WALKTHROUGH.md` (plan verify) | n/a (live) | new | ⬜ pending |
| 95-13-T2 | 13 | 12 | COMPAT-04 | T-95-54 | redeploy only on the owner's go-ahead | checkpoint (owner) | `git diff --quiet -- triggarr/ tests/ docs/ .github/` | n/a (live) | n/a | ⬜ pending |
| 95-13-T3 | 13 | 12 | COMPAT-04 | T-95-53, T-95-55, T-95-56, T-95-58 | allowlist-only reads; running image equals merged commit; `ready` only with both; otherwise blocked or paused and no SUMMARY | record check (live) | grep gates for `LIVE_CHECK_STATUS:`, `REACHED:` and `IMAGE_REVISION_MATCH:` (plan verify) | n/a (live) | new | ⬜ pending |
| 95-14-T1 | 14 | 13 | COMPAT-04 | T-95-64 | plan 95-13 complete (`status: complete`, `LIVE_CHECK_STATUS: ready`); start condition and revision re-checked | checkpoint (owner) | grep gates on `95-LIVE-WALKTHROUGH.md` (plan verify) | n/a (live) | n/a | ⬜ pending |
| 95-14-T2 | 14 | 13 | COMPAT-04 | T-95-59 | password typed only by the owner | checkpoint (owner) | `test -f .../live-walkthrough/01-sign-in-page.png` | n/a (live) | n/a | ⬜ pending |
| 95-14-T3 | 14 | 13 | COMPAT-04 | T-95-60, T-95-61, T-95-62, T-95-63 | no secret or address in the record; only Save and Logout pressed | manual-only (live), record check | grep gates for `WALKTHROUGH_RESULT:` and `CYCLES_CONTINUE:` (plan verify) | n/a (live) | new | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

*File Exists: `new (W0)` = created test-first inside the task that needs it (each such task writes its failing test before its implementation); `extend` = existing test file extended; `conditional` = created only if the owner sent an item to the backlog (plan 95-11). Fix plans, if the gate in plan 95-09 requires any, are numbered from 95-15 and add their own rows when they are planned. They run one at a time (each depends on the one before it), and the waves of plan 95-09 and every later plan in this map are recomputed when they are added. An urgent fix plan (a characterization plan stopped on an exploitable item) shares the numbering but depends only on plans that are already complete, never on 95-08, 95-09 or the stopped plan; adding one also moves the stopped plan and everything after it back by one wave. A fix plan for a minor item that proves large may stop under plan 95-09's reclassification contract: it records `RECLASSIFY:`, closes with a SUMMARY that starts `STOPPED:` and claims no fix, and the owner decides in plan 95-09 Task 0; `backlog` is a recorded end state the gate and plan 95-12 accept, `fix-now` leads to a replacement fix plan with a new number.*

*Where pre-merge work ends: plans 95-01 to 95-12 are merged as one pull request; plan 95-12 marks the boundary. At that boundary a pre-merge checkpoint review runs on one exact commit (BM code review, the paired Codex pass, the vibe-check if risk is high, the PR classification and the checkpoint record). It is not the phase-execution review: that one still fires once after all plans, including 95-13 and 95-14, have completed, covers what changed after the checkpoint commit and pairs its Codex pass then. Plans 95-13 and 95-14 run only after the owner has merged; 95-14 is dispatched only when 95-13 is complete (its SUMMARY exists with `status: complete`), and COMPAT-04 stays open until 95-14 records the walkthrough.*

---

## Wave 0 Requirements

- [ ] `tests/test_ci_harness_stack.py` — test-first extension for `extra_env` and `network_alias` in `triggarr_run_args`
- [ ] `tests/compat/` package — `proxies.py`, `envs.py` (isolated environments), `conftest.py`, `flows.py`, throwaway cert fixture; `arr_stub.py` request-timestamp extension
- [ ] `tests/test_compat_package.py`, `tests/test_compat_envs.py`, `tests/test_compat_burst.py` — no-Docker checks for the package rules, the environment lifecycle, the limit sequences and the burst rules
- [ ] Legacy (pre-v2.15) settings fixture generated from the v2.14.0 image, committed, gitleaks handling
- [ ] `tests/e2e/test_password_change_reset.py`, `tests/e2e/test_legacy_hash.py` — COMPAT-01 gaps
- [ ] `tests/conftest.py` `collect_ignore` covers `tests/compat`
- [ ] `tests/test_compat_regressions.py` and `tests/test_app_path.py` — M20 regression tests and the address-helper unit tests, written test-first in plans 95-15 to 95-18
- [ ] `tests/harness/fix_routing.py` and `tests/test_fix_routing.py` — routing-record check, written test-first in plan 95-09 Task 2 and imported by plan 95-12
- [ ] Workflow wiring + guard-test updates (`ci.yml`, `test_ci_gate.py`, `test_required_jobs_no_skip.py`, `test_github_workflows.py`, `release-policy.cjs`, `ci-job-consistency.cjs` + test)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live walkthrough of owner's production deployment (login/logout, cookie flags over plain HTTP on LAN, browser state-changing request, continuing scheduled cycles), after re-confirming how production is reached (D-04) | COMPAT-04 | Needs production, the owner's password and browser; runs only after the phase PR merges | Follow the repo live-check rules (allowlist-only reads, owner runs sudo gates, no secret/env/cookie values recorded); record evidence in the phase directory |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Every helper or contract change has a fast check under 60 s; built-image suites are integration gates with stated run times
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
