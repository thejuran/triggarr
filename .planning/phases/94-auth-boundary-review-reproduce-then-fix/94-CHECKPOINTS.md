# Phase 94 review checkpoint records (durable copies)

## Head 5da2afc04a582257ed4d115259c83e07c9d83888 — PR #75 comment 7360530126

<!-- review-checkpoint head=5da2afc04a582257ed4d115259c83e07c9d83888 -->

> MERGE HOLD (Phase 93 D-01..D-03): merge only after #72; redeploy production only after both are merged. Acceptance does not lift the hold. Merge status: merge held behind #72.

### Commit identities

| Field | Value |
|---|---|
| PR head SHA | `5da2afc04a582257ed4d115259c83e07c9d83888` |
| PR base SHA | `f94a3aa8457f99222d9029532b9629d85e33ef4b` (merge-base with main) |
| Tested SHA (if different from PR head) | same as PR head (CI run 46968974892) |
| Codex inspected head (`inspected_head_sha`) | `5da2afc04a582257ed4d115259c83e07c9d83888` |
| Codex inspected base (`inspected_base_sha`) | `f94a3aa8457f99222d9029532b9629d85e33ef4b` |

Reconciliation: All fields match; no reconciliation needed.

### Classification

```json
{"schema":1,"head":"5da2afc04a582257ed4d115259c83e07c9d83888","classification":"code","classes_present":["code","sensitive","ordinary-docs"],"rationale":"Auth middleware, rate limiter and sign-in routes change (code); CI workflow, required-job lists and the no-skip step-if allowlist change (sensitive, owner-approved IN-01); README/SECURITY.md and planning records (docs). PR is stacked on #72, so the diff against main also carries Phase 93's reviewed code.","supersedes_head":null}
```

### Risk note (RISK-01)

- **Scope:** thejuran/triggarr PR #75, head `5da2afc0…`, base `f94a3aa8…`; whole PR (Phase 94 plans 94-01..94-12, review fix rounds 1-3, CI test fix), stacked on #72.
- **Risk:** high — changes who can reach which pages and when: exempt-path matching, sub-path sign-in and the post-login redirect, Basic-auth limiter with reservation and stale-credential re-check, 413 for chunked/>64 KiB Basic bodies, Sec-Fetch-Site/Origin checks, security headers on every response, limiter eviction. A defect could lock out legitimate users or let a request skip sign-in or rate limits.
- **Recommended review:** BM standard on the full phase, then review-after-fix on each fix round; paired Codex per head; vibe-check deep review per head (required at high risk).
- **Required evidence:** full suite, three-engine browser-boundary job, existing browser-e2e job, image smoke; real-proxy checks belong to Phase 95 (COMPAT-03).
- **What this recommendation cannot establish:** behaviour behind a real reverse proxy (R3, R7, R11 → Phase 95 COMPAT-03); production traffic patterns (limiter at 10,000 addresses only exercised in tests).

### Vibe-check (RISK-02)

- **Required vibe-check:** high risk → vibe-check deep review on every head. Pass 1 full phase on `40fe2936`; passes 2-6 incremental (delta scope) on `8512a3c6`, `54c6ff69`, `2c2a2028`, `aa47940f`, `5da2afc0`.
- **Vibe-check status:** ran because risk is high: pass 6 on `5da2afc0` (delta `aa47940f..5da2afc0`) — 0 findings, 5 carried rows resolved on recheck; state `.turingmind/state/format-53/94-auth-boundary-review-reproduce-then-fix.json` (local, not in git). Earlier: pass 1 on `40fe2936` (owner-approved Codex fallback for that head only), pass 2-5 per head.

### BM review

| Field | Value |
|---|---|
| Path | phase execution (94-REVIEW.md) + review after fixes (94-REVIEW-FIX1..4.md) |
| Requested depth | `standard` |
| Actual depth | `standard` |
| Large-scope warning | not printed |
| Responsible files | `.planning/config.json` key: `workflow.code_review_depth`; BM workflow `workflows/code-review.md:spawn_reviewer` |
| Report location | `.planning/phases/94-auth-boundary-review-reproduce-then-fix/94-REVIEW-FIX4.md` for this head (test-only change; no blocker/warning; 2 Info → backlog) |
| Status | complete |

### Codex

| Field | Value |
|---|---|
| Status | complete |
| Fallback | none for this head (owner-approved vibe-check fallback applies to `40fe2936` only) |
| Attempts | 1 |
| Raw output paths | `.planning/phases/94-auth-boundary-review-reproduce-then-fix/codex/5da2afc04a58-phase-final-a1.*` (`.jsonl` withheld from git: local account details) |
| Review complete | `review_complete: true`, `incomplete_reasons: []` (schema v2) |
| Coverage | async bcrypt slots/cancellation; login, Basic, setup, password-change and reset callers; boundary middleware; CI policy |
| Exclusions | `.planning/**/codex/**`, `.planning/**/*.jsonl`, planning markdown other than `*-PLAN.md`, files outside the working copy |
| Commands run | 41 (as reported in `.last.json`) |
| Limitations | pytest not re-run inside the read-only sandbox (harness evidence: 4658 passed, 1 skipped on this head); browser suites not in the pytest evidence (CI covers them) |

Findings: none on this head.

### Greptile

ran on this head: pass.

### CI

| Required check | Run ID | Result |
|---|---|---|
| CI ready (test, lint, docker, secrets, dependencies, image-smoke, browser-e2e, browser-boundary, os-scan, actionlint) | 46968974892 | success |
| CodeQL | — | pass |

### Dispositions

Earlier heads' findings (all reproduced where code-level):

| Qualified ID | Source | Head | Decision | Evidence | Verified SHA |
|---|---|---|---|---|---|
| `codex:40fe293661b8:a1:F001` | codex | `40fe2936` | fixed | Basic stale-credential re-check (9946640e) + 413 for chunked/large Basic bodies (138c8717); repro now 401 | `5da2afc0` |
| BM 94-REVIEW WR-01 / vibe-check #1 | bm | `40fe2936` | fixed | 90eac15b, then encoded variant 5961e3b7 | `5da2afc0` |
| BM 94-REVIEW WR-02, IN-01, IN-02 | bm | `40fe2936` | fixed | c44321b7, a9ee15cc (owner-approved allowlist entry), a314075a | `5da2afc0` |
| BM 94-REVIEW SA-01, SA-02 | bm | `40fe2936` | nonblocking_debt | owner: backlog | — |
| BM 94-REVIEW-FIX1 CR-01, WR-01, IN-01, IN-02 | bm | `8512a3c6` | fixed | 138c8717, 5961e3b7, ec053579, 5c126080 | `5da2afc0` |
| BM 94-REVIEW-FIX1 SA-01 | bm | `8512a3c6` | nonblocking_debt | owner: backlog | — |
| `codex:54c6ff691639:a1:F001` | codex | `54c6ff69` | fixed | eviction ranks by live attempts (604d19b7); repro retains the heavy record | `5da2afc0` |
| BM 94-REVIEW-FIX2 SA-01 | bm | `54c6ff69` | nonblocking_debt | owner: accepted under D-02, documented in SECURITY.md | — |
| BM 94-REVIEW-FIX2/3/4 Info items | bm | various | nonblocking_debt | stopping rule → backlog | — |
| BM 94-REVIEW-FIX3 SA-01 (eviction cost) | bm | `2c2a2028` | nonblocking_debt | owner: accepted | — |
| `codex:2c2a20288812:a1:F001` | codex | `2c2a2028` | nonblocking_debt | owner: record, don't edit; executed plan 94-06 recipe superseded by 604d19b7 (94-OWNER-DECISIONS.md) | — |
| Verifier: non-ASCII X-Api-Key 500 (pre-existing) | verifier | `61968a2d` | nonblocking_debt | owner: backlog | — |
| CI run 46811740892 flaky h11 test | ci | `aa47940f` | fixed | header kept under h11 16 KiB limit (5da2afc0); reproduced by split send | `5da2afc0` |

### Incomplete items

- Phase 95 (COMPAT-03): real reverse-proxy checks for R3, R7, R11 and BNDRY-03.
- Owner acceptance of this exact head; merge held behind #72.
