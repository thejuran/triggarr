# Phase 95 review checkpoint records (durable copies)

## Head b4c6bb9031856e9dec16f8af89d85742338157db — PR #78 comment 7501833650

<!-- review-checkpoint head=b4c6bb9031856e9dec16f8af89d85742338157db -->

### Commit identities

| Field | Value |
|---|---|
| PR head SHA | `b4c6bb9031856e9dec16f8af89d85742338157db` |
| PR base SHA | `6212e471586cc6a8085c496f213ce540e7bd0975` (merge-base with main) |
| Tested SHA (if different from PR head) | same as PR head (CI run 47961670713, success) |
| Codex inspected head (`inspected_head_sha`) | `b4c6bb9031856e9dec16f8af89d85742338157db` |
| Codex inspected base (`inspected_base_sha`) | `6212e471586cc6a8085c496f213ce540e7bd0975` |

Reconciliation: All fields match; no reconciliation needed.

### Classification

```json
{"schema":1,"head":"b4c6bb9031856e9dec16f8af89d85742338157db","classification":"code","classes_present":["code","sensitive","ordinary-docs"],"rationale":"Sign-in route (login race fix), same-origin URL building and slash redirect (triggarr/web/urls.py, app.py, routes.py, middleware), compatibility test harness (code); new required CI job compat-matrix in .github/workflows/ci.yml plus required-job/release-policy scripts under .github/scripts (sensitive); README/SECURITY.md, docs/reverse-proxy example configs and planning records (docs).","supersedes_head":null}
```

### Risk note (RISK-01)

- **Scope:** thejuran/triggarr PR #78, head `b4c6bb90…`, base `6212e471…`. This is the whole PR: Phase 95 plans 95-01..95-12 and 95-15..95-18, the login-race fix, and review fix rounds FIX1-FIX4.
- **Risk:** high. The PR changes how every internal link and redirect is built (same-origin `app_path`, own trailing-slash redirect), changes the sign-in response when credentials change during a password check (409), and adds a required CI job. A defect could send browsers to the wrong scheme, host or sub-path, break sign-in behind a reverse proxy, or block every PR in CI.
- **Recommended review:** BM standard on the full phase plus review after each fix round, paired Codex per head, and a vibe-check deep review (required at high risk).
- **Required evidence:**
  - the full suite;
  - the `compat-matrix` job (at least 84 tests: real server behind nginx, nginx with Host rewrite, SWAG-style, Traefik, Caddy, sub-path, direct HTTP);
  - `browser-e2e`, `browser-boundary` and image smoke;
  - the live production check after merge (95-13/95-14, COMPAT-04).
- **What this recommendation cannot establish:** proxies outside the tested matrix; the owner's production deployment, which is checked live only after merge (95-14).

### Vibe-check (RISK-02)

- **Required vibe-check:** high risk, so vibe-check deep review on this head is required. The same review also serves as the owner-approved Codex fallback for this head.
- **Vibe-check status:**
  - **Ran because risk is high, and as the owner-approved Codex fallback for this head.** One review, finalized APPROVED at `b4c6bb90`:
    - pass 3 (`6212e471..9e16a853`, 8 lanes);
    - pass 4 (`9e16a853..b4c6bb90`, 7 lanes; 0 new findings; the pass-3 Warning closed by three independent re-checks).
  - **Report:** `.turingmind/REVIEW.md` (local, gitignored). State archived at `.turingmind/state/format-53/95-compatibility-verification.json.archived-2026-12-07`.
  - **Earlier passes:** passes 1 and 2 ran on pre-merge heads `e5ac0daa` and `0b4d9317`.

### BM review

| Field | Value |
|---|---|
| Path | phase execution (95-REVIEW.md) + review after fixes (95-REVIEW-FIX1..4.md) |
| Requested depth | `standard` |
| Actual depth | `standard` |
| Large-scope warning | not printed |
| Responsible files | `.planning/config.json` key: `workflow.code_review_depth`; BM workflow `workflows/code-review.md:spawn_reviewer` |
| Report location | `.planning/phases/95-compatibility-verification/95-REVIEW-FIX4.md` for this head: 0 blocker/warning, 1 Info, which went to the backlog |
| Status | complete |

### Codex

| Field | Value |
|---|---|
| Status | **INCOMPLETE/PENDING.** Both attempts declared themselves incomplete: context limits stopped them before every changed plan and test file was read. Both read all production code changes, and neither reported a code defect. |
| Fallback | Owner-approved fallback record `.planning/phases/95-compatibility-verification/codex/b4c6bb903185-fallback.json` (vibe-check deep review, full `6212e471..b4c6bb90` diff across passes 3+4). `node .github/scripts/codex-fallback.cjs validate … --codex-out …/b4c6bb903185-pre-merge-a2` → `fallback valid for b4c6bb9031856e9dec16f8af89d85742338157db`. Codex stays INCOMPLETE/PENDING. |
| Attempts | 2 (an extra delta-only run based on `9e16a853` was refused by the runner because its base is not on origin/main; it ran nothing) |
| Raw output paths | `.planning/phases/95-compatibility-verification/codex/b4c6bb903185-pre-merge-a1.*`, `…-a2.*`. The `.jsonl` is withheld from git because it contains local account details. |
| Review complete | a1: `review_complete: false`. Plans 95-02, 95-04..95-08 and 95-10..95-17 were not fully inspected; 95-09 and 95-18 were partial. a2: `review_complete: false`. Plans 95-02..95-05 were partial and 95-07..95-17 were not inspected; the compat matrix modules and part of the unit tests were not fully inspected. |
| Coverage | All production changes (app assembly, stale-login check, insecure-cookie warning, same-origin slash redirect). Also the harness, proxy examples, docs and CI/release-gate changes; a1 independently ran 7 stale-login tests. |
| Exclusions | Planning markdown other than `*-PLAN.md`; `.planning/**/codex/**`; `.planning/**/*.jsonl` |
| Commands run | As reported in each `.last.json` |
| Limitations | The full suite was not re-run in the sandbox (harness evidence: 5135 passed, 1 skipped on this head). Docker/browser suites were not run (CI covers them). Some outputs were truncated. |

Findings:

| Qualified ID | Severity | Location | Reproduced / hypothesis | Title |
|---|---|---|---|---|
| `codex:b4c6bb903185:a1:F001` | low | `.planning/phases/95-compatibility-verification/95-03-PLAN.md` | reproduced | Correct the executable plan's failed form-login status expectations |

### Greptile

Ran on this head: pass (confidence 4/5), 3 P2 findings (below). Owner decision 2026-12-08: fix all three in one batched test-only revision; this head is therefore superseded for acceptance.

### CI

| Required check | Run ID | Result |
|---|---|---|
| CI ready (test, lint, docker, secrets, dependencies, image-smoke, browser-e2e, browser-boundary, compat-matrix, os-scan, actionlint) | 47961670713 | success (compat-matrix 84 passed) |
| CodeQL | 47961667326 | pass |

### Dispositions

| Qualified ID | Source | Head | Decision | Evidence | Verified SHA |
|---|---|---|---|---|---|
| `codex:e5ac0daa0121:a2:F001` (login race: stale cookie after a password change during the check) | codex | `e5ac0daa` | fixed | 0efd35a8 (`credential_basis.same_sign_in`, 409; the attempt still counts) | `b4c6bb90` |
| `codex:0aa4181a70f4:a1:F001` (nginx sub-path bare-prefix redirect drops the port) | codex | `0aa4181a` | fixed | 477844d7 `absolute_redirect off` + matrix check (fails without the fix); minimum 84 in f529b995 | `b4c6bb90` |
| `codex:9e16a85339b5:a1:F001` (test helper misreads single-quoted attributes) | codex | `9e16a853` | nonblocking_debt | low, test-only, reproduced; backlog under the owner's stopping rule | — |
| `codex:b4c6bb903185:a1:F001` (95-03-PLAN status expectation) | codex | `b4c6bb90` | nonblocking_debt | low, plan text only; backlog under the stopping rule | — |
| BM 95-REVIEW WR-01 (slash-redirect escaping), WR-02 (app assembly drift) | bm | `e5ac0daa` | fixed | vibe-check pass-1 fixes ef212109/8b1f2309; 381bd62b (`build_app`/`install_routes` + guard test) | `b4c6bb90` |
| BM 95-REVIEW SA-01 (insecure cookie behind an untrusted HTTPS proxy) | bm | `e5ac0daa` | fixed | owner: log warning; 530405d9 `insecure_session_cookie` | `b4c6bb90` |
| BM 95-REVIEW IN-01..IN-04 | bm | `e5ac0daa` | nonblocking_debt | stopping rule → backlog (IN-02, the private import, later fixed in eb350fdb) | — |
| BM 95-REVIEW-FIX1 WR-01 (redirect query re-encoding) | bm | merged head | fixed | c5f994ce | `b4c6bb90` |
| BM 95-REVIEW-FIX1..FIX4 Info items | bm | various | nonblocking_debt | stopping rule → backlog | — |
| vibe-check pass 3 Warning (private `starlette._utils` import) | vibe-check | `9e16a853` | fixed | eb350fdb; closed by re-check in pass 4 | `b4c6bb90` |
| greptile 4834612061 (failed compat tests print the API key) | greptile | `b4c6bb90` | to fix | reproduced: pytest prints funcargs on failure; JUnit XML is uploaded | — |
| greptile 4834612069 (reset token survives in failure logs when the token file read fails) | greptile | `b4c6bb90` | to fix | confirmed by reading `read_reset_token` and the redaction order | — |
| greptile 4834612072 (nginx host-rewrite "API-key client" test sends no key) | greptile | `b4c6bb90` | to fix | confirmed: only /health and /login, both unauthenticated | — |
| vibe-check pass 3 Medium (4th login.html error copy) | vibe-check | `9e16a853` | nonblocking_debt | owner: deferred, refactor-class, backlogged | — |

### Incomplete items

- Codex is INCOMPLETE/PENDING on this head, with the owner-approved vibe-check fallback recorded and validated (above).
- Greptile's 3 P2 findings: the owner chose to fix them; a new head follows with its own review round.
- COMPAT-04: a live production check after merge (95-13/95-14).
- Owner acceptance of this exact head.
