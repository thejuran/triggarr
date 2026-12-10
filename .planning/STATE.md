---
gsd_state_version: 1.0
milestone: v2.15
milestone_name: Authentication Safety & Responsiveness
status: "executing: Phase 95 at the pre-merge boundary (16 of 18 plans executed); PR #78 head fefc4aba reviewed clean (BM, Codex a2, vibe-check) but CI compat-matrix red twice (trusted-proxy Chromium sign-in drops the connection); stopped for the owner decision"
stopped_at: "CI run 48483269443 on fefc4aba: compat-matrix 82 passed 2 failed on attempt 1 (caddy) and attempt 2 (traefik); app logs a successful sign-in plus an undelivered counted attempt. No checkpoint, register entries or acceptance run yet; owner to choose next step"
last_updated: "2026-12-10T06:15:00.000Z"
last_activity: 2026-12-07 -- Phase 95 review rounds: login race, query encoding, nginx bare-prefix port and the Starlette import fixed; production redeployed on 6212e471 and healthy
progress:
  total_phases: 3
  completed_phases: 2
  total_plans: 35
  completed_plans: 33
  percent: 67
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-01)

**Core value:** Reliably trigger searches in Radarr, Sonarr, and Lidarr for missing and upgrade-eligible media on a schedule, with closed-loop feedback — without exposing credentials or expanding attack surface.
**Current focus:** Phase 95: compatibility-verification

> **Releases:** latest release **v2.14.0** (published 2026-12-01, tag on `f94a3aa8`, PR #70): the v2.14 Reliability fixes, Dependabot #61 and the state.json startup-crash fixes. Production runs the `:main` image (owner decision 2026-11-15). Before that: v2.12.1 (2026-11-15, tag on `3cede40`, PR #60). There is no v2.13.0 release. Earlier release notes are archived in [STATE history](milestones/STATE-history-through-v2.12.md).

**Published-history note (2026-10-21):** before the first push, this unpushed branch's history was rewritten to remove private infrastructure and credential details from planning text and commit messages. Code, tests and config are byte-identical in every commit (checked commit by commit). Planning docs still cite pre-rewrite hashes; map them as follows: `b35470b` (sandbox build, revision label on `triggarr:phase81-b35470b66f`) → `69f5733`; `a2b8c1c` (full deep review) → `1915a7d`; `d14b71e` → `06519aa`; `9a1d423` (frozen deep-review commit) → `3e19e48`; `363060e` → `c2fb07a`; `b498475` → `91b7992`. The review and live evidence apply unchanged, because the code trees are identical.

## Current Position

Phase: 95 (compatibility-verification) — EXECUTING, AT PRE-MERGE BOUNDARY
Plan: 16 of 18 executed (95-01 to 95-12, fix plans 95-15 to 95-18); 95-13 and 95-14 run after merge
Status: Matrix green locally on the built image (tests/compat 81 passed; credential e2e 11 passed; boundary suite 7 passed in each of Chromium, Firefox, WebKit; default suite 5063 passed, 1 skipped). M20 (browser sign-in behind an unlisted HTTPS proxy) fixed in-phase per owner decision 2026-12-06: all internal links and redirects are same-origin, including the slash redirect. Docs written (docs/reverse-proxy/README.md, README, SECURITY.md). compat-matrix is a required CI job (min 81; first GitHub run on the phase PR). Pre-merge boundary commit 97a4bc0c. Main merged in (cf15a312) after PRs #72 and #75; review rounds FIX1-FIX4 done; Codex on b4c6bb90 INCOMPLETE twice, owner approved vibe-check as that head's fallback; vibe-check pass 4 closed out APPROVED. Not yet pushed or PR'd.
Last activity: 2026-12-07 -- review-after-fixes on the merged Phase 95 head; production redeployed on 6212e471 (PR #75) and healthy

Previous phases: 93 merged as PR #72 (8a832f57) and 94 merged as PR #75 (6212e471), both on 2026-12-06. Phase 94 brought in the M20 same-origin commits from 95-15, 95-17 and 95-18 (Greptile 4764909827); 95-16 (trailing-slash redirect) stays here.

### v2.15 milestone shape

Three phases (owner-approved split) derived from this milestone's 15 requirements (HASH, RLIM, BNDRY, COMPAT), continuing phase numbering from v2.14's Phase 92 (starts at 93, not reset to 1). Order follows `.planning/research/SUMMARY.md` (2026-11-30): the offload first, with the login limiter's reservation rules in the same phase because the offload is what opens the race; the boundary review second, reproduce before fix; compatibility last on the final code and a built image. Flat phase layout (`.planning/phases/<N>-<slug>/`); no phase directories created at roadmap time.

| Phase | Goal | Requirements | Depends on |
|-------|------|--------------|------------|
| 93 — Password Hashing Off the Event Loop | Checking or hashing a password no longer stalls other requests or scheduled searches; sign-in results unchanged; the login form's limit holds under simultaneous guesses | HASH-01..03, RLIM-01 | — (first phase) |
| 94 — Auth-Boundary Review, Reproduce Then Fix | Every boundary item has a tested verdict; reproduced defects are fixed; Basic-auth limit, wrong-username counting and cross-site rejection are in place (owner decisions D-01..D-03) | BNDRY-01..05, RLIM-02..03 | Phase 93 (async password check and reservation helper) |
| 95 — Compatibility Verification | Browser, API-key, Basic and reverse-proxy access proven on the built image; production checked live after merge | COMPAT-01..04 | Phases 93-94 (final code, built image); COMPAT-04 after merge |

**Key v2.15 Phasing Rationale**

- RLIM-01 sits in Phase 93, not with the other rate-limit requirements, because moving the hash off the event loop is what makes simultaneous guesses able to slip past the limit; shipping one without the other would weaken the limit.
- RLIM-02 and RLIM-03 sit in Phase 94 because they change what clients see (a new Basic-auth limit, wrong usernames counted), while Phase 93 keeps sign-in results unchanged. They reuse the reservation helper built in Phase 93.
- Phase 94 is planned as a reproduce plan (verdict table, no production edits) followed by a fix plan for reproduced items only. BNDRY-02, RLIM-02 and RLIM-03 are built regardless of verdicts, as owner decisions D-03, D-01 and D-02.
- Phase 95 is last because it needs the final code and a built image; COMPAT-04 (the live production check) can only run after merge.

### v2.14 milestone shape (closed 2026-12-01; kept as the record)

Six phases derived from this milestone's 24 requirements (CONSIST, LIFE, DELIV, BKUP, RMINST, TELEM, SMOKE), continuing phase numbering from v2.13's Phase 86 (starts at 87, not reset to 1). Phase order follows the build order recommended in `.planning/research/SUMMARY.md` (2026-11-15): smallest/most-isolated fixes first, then the two higher-blast-radius items, then the cross-cutting smoke-test extension last. LIFE stays in one phase per the roadmapping instruction (startup and shutdown are two sides of one function); DELIV stays in one phase per the roadmapping instruction (the retry-safety fix and the new "unconfirmed" bucket are one change); RMINST is sequenced after CONSIST because both touch the same instance-removal route. Flat phase layout (`.planning/phases/<N>-<slug>/`) per the v2.7+ convention; no phase directories created at roadmap time.

| Phase | Goal | Requirements | Depends on |
|-------|------|--------------|------------|
| 87 — Settings & State-File Safety | A failed settings write during instance removal never corrupts live state; a non-object state file recovers instead of crashing | CONSIST-01..03 | — (first phase) |
| 88 — Bounded Upgrade Backups & Telemetry Regression | Pre-upgrade backups stay capped through a crash loop; a permanent test pins the already-fixed telemetry variable | BKUP-01..02, TELEM-01..02 | — (independent; batched with 87 as equally small, isolated work) |
| 89 — Startup & Shutdown Resource Cleanup | A partial startup closes what it opened; one failed client close never blocks the rest from closing | LIFE-01..03 | — (self-contained; sequenced after 87-88 so the reorder pattern is proven first) |
| 90 — Removed-Instance Pending-Search Lifecycle | A removed Sonarr, Radarr or Lidarr instance's leftover pending searches get a defined "Instance removed" outcome, never credited to a reused name | RMINST-01..04 | Phase 87 (same instance-removal route) |
| 91 — Search-Command Delivery Confidence | A timed-out search command is never blindly resent; an unconfirmed outcome is tracked honestly | DELIV-01..07 | — (self-contained; sequenced last as the largest blast radius) |
| 92 — Built-Image Recovery Demonstration | CI proves on the real built image that state-file corruption and repeated failed upgrades both recover correctly | SMOKE-01..03 | Phases 87-91 (validates the real fixes, written last) |

**Key v2.14 Phasing Rationale**

- Phases 87-88 go first because both are small, fully independent, reorder-not-rebuild fixes already proven correct elsewhere in the same files — establishing the pattern before it's applied to busier code.
- Phase 90 is sequenced after Phase 87 because it's a genuine dependency: both touch the same `remove_instance` route.
- Phases 89 and 91 are each self-contained but carry the most risk (shared code, more existing tests to keep passing), so they land later — not because they're bigger, but because nothing forces them earlier.
- Phase 92 is last by design: it should validate real fixes, not anticipate them.
- The aiosqlite cursor-lifetime concern named in the earlier roadmap wording was not found by research; SUMMARY.md treats it as closed/not-applicable, and it is not carried into any v2.14 phase unless something surfaces during execution.

### v2.13 milestone shape (closed 2026-11-14; kept as the record)

Five phases derived from this milestone's 28 requirements (CISHIP, CIMAINT, ACCEPT, REVIEW, RISK, PLANCHK, PILOT), continuing phase numbering from v2.12's Phase 81 (starts at 82, not reset to 1). Owner-mandated sequencing (2026-10-21) drove the order, not a template: start with the shipped-artifact CI checks; put the gated BM update (REVIEW-01) early, folded into the start of the review-pairing phase rather than a standalone single-requirement phase; keep the Codex plan-checker investigation (PLANCHK) in its own phase so it cannot block or bundle into the review-pairing or CI phases; group the follow-on CI hardening with acceptance-register usability since both extend the Phase 82 baseline and one (CIMAINT-06's coverage artifact) directly feeds Phase 83's risk-based vibe-check test-sufficiency lane; and put the pilot last because it needs the paired workflow in place and draws its PRs from this milestone's own authorized work. Flat phase layout (`.planning/phases/<N>-<slug>/`) per the v2.7+ convention.

| Phase | Goal | Requirements | Depends on |
|-------|------|--------------|------------|
| 82 — CI Tests What We Ship | Shipped-image startup, browser regression, and release-version checks join the required gate, each proven by a deliberately broken case that fails | CISHIP-01..04 | — (first phase) |
| 83 — Paired BM + Codex Review & Risk-Based Depth | A recorded, owner-approved BM baseline and update gates the start; then every BM review path gets an independent exact-commit Codex pass, and BM explicitly recommends depth and vibe-check at high-risk checkpoints; defines the content-based review classification for docs/planning changes | REVIEW-01..08, RISK-01..02 | Phase 82 (sequenced immediately after per owner instruction; no technical coupling) |
| 84 — Codex Plan-Checker Investigation | Record whether a narrowly scoped `agent.spawn` hook can route only the plan checker through model-gateway, and how it compares against manual Codex review on the original Phase 81 plans | PLANCHK-01..03 | — (independent; separately gated; requires the preserved Phase 81 phase directories) |
| 85 — Follow-on CI Improvements & Acceptance Usability | Lockfile-matched Docker deps, grouped dependency updates, OS-image audit, workflow lint, exact-commit coverage evidence, least-privilege publish permissions, and an acceptance register usable under concurrent PRs; GitHub checks that honor the review classification without weakening code/control protection | CIMAINT-01..07, ACCEPT-01..03 | Phase 82 (extends the CI baseline); Phase 83 for ACCEPT-03 (the classification policy); CIMAINT-06's coverage feeds the vibe-check test-sufficiency lane |
| 86 — Pilot & Reference Record | 3-5 representative PRs run under the paired workflow; the owner records the routine-vibe-check retirement decision and reusable adoption guidance is written | PILOT-01..04 | Phases 82, 83 and 85 (needs the paired workflow in place; pilot evidence collected from PRs after Phase 83 while later authorized work proceeds). Not Phase 84 |

### Key v2.13 Phasing Rationale

- **CISHIP is first, unconditionally:** the owner's instruction was explicit — start implementation with the shipped-image/browser/release-version checks before anything else, so Phase 82 carries no dependency.
- **REVIEW-01 is a gate, not a standalone phase:** a single-requirement phase would be the kind of thin, task-shaped phase the granularity rule warns against. Folding it into the start of Phase 83 keeps it early (immediately after CISHIP) and keeps its owner-approval gate as this phase's first, explicit success criterion — nothing in REVIEW-02..06/RISK-01..02 can start until REVIEW-01's gate passes.
- **PLANCHK is isolated on purpose:** the owner's instruction requires it to be a separately gated investigation that cannot block or bundle into the review-pairing (83) or CI (82, 85) phases. It has no dependency edge from or to those phases; it only needs the Phase 81 phase directories, which are explicitly preserved (not cleared) for its blind comparison.
- **85 groups CIMAINT + ACCEPT because they're both "extend the baseline" work:** neither follow-on CI hardening nor acceptance-register usability is independently a full milestone phase on its own (would be thin), and CIMAINT-06 (coverage artifact) is explicit cross-phase plumbing for Phase 83's RISK-based vibe-check test-sufficiency lane — grouping keeps that dependency visible instead of splitting it across two phases.
- **Pilot is last, but starts collecting after Phase 83:** PILOT-01 draws its PRs from "this milestone's own PRs" plus owner-authorized maintenance/backlog work, and needs the paired BM+Codex workflow (Phase 83) actually operating, not just specified. Pilot evidence is collected from PRs after Phase 83 (e.g. Phase 85's PRs) while later authorized work proceeds; the phase closes after 82, 83 and 85. It does not depend on Phase 84, which is separately gated.
- **Phase 84 closeout:** the phase record separates investigated results (with evidence) from deferred or not-run work (with the reason).
- **Standing rules carried into every phase:** per REQUIREMENTS.md, the current review process (Greptile, routine vibe-check, exact-commit owner acceptance) stays in force for code and control changes until the owner explicitly retires a part of it in Phase 86 (PILOT-03); no phase waives or substitutes any part of it early. Ordinary docs/planning-only changes follow the content-based classification policy once Phase 83 defines it (REVIEW-07/08). Until Phase 85's GitHub mechanism (ACCEPT-03) is verified, existing GitHub protections are preserved and any review still running automatically on docs-only PRs (currently Greptile) is disclosed. Exact-commit owner acceptance applies to every PR.

## Performance Metrics

Per-plan metrics through v2.12 are archived in [STATE history](milestones/STATE-history-through-v2.12.md). v2.13 plan durations are recorded in each phase SUMMARY.md.

## Accumulated Context

### Decisions

- 2026-11-30 (milestone audit, owner): DELIV-04 and Phase 91 success criterion 3 reworded to decision D-18 (amended the same day after the PR #68 BM review found two omitted cases): unconfirmed delivery alone neither advances nor resets the consecutive-failure counter; in cycles with unconfirmed commands, any confirmed-accepted command resets it; with none accepted, confirmed command failures (including explicit rejections such as HTTP 400), 5xx replies or confirmed queue configuration/data failures advance it, otherwise it is unchanged; timeouts and dropped connections alone stay neutral; cycles without unconfirmed commands keep existing behavior. Owner also directed: no new unrestricted /deep-review for the documentation-only follow-up; push Phase 91 and open its PR; complete Phase 90's validation; proceed with Phase 92; keep v2.14 open until the re-run audit passes.
- 2026-11-15 (Phase 87 deep review close-out, owner): dismissed the record-keeping Warning (planning record corrected in `9648de06`); deferred the cancelled-removal Needs-verification item and the missing bad-instance-URL Save test to the maintenance backlog.
- 2026-11-15 (Phase 87 deep review, owner): the general-only Save Settings case is fixed in Phase 87 after all (`7a92e735`), superseding "Save Settings stays in the backlog" for that case only. Reason: the deep review showed this phase introduced it (a general-only Save overlapping a removal kept the instance removed at `3cede400` and brought it back at `821c8922`); the earlier statement that the phase did not create or widen the Save Settings problem was true only for a Save carrying instance fields, the one case tested at the time. The full-form stale-page case stays in the maintenance backlog.
- 2026-11-15 (Phase 87 review, owner): fix round 1 for the first review's warnings; Codex F001 at `f099c6a8` (Add Instance during a removal save) fixed in Phase 87; Save Settings' stale-snapshot behavior stays in the maintenance backlog (it predates the phase; proposed design recorded there); stopping rule after fix round 2: only critical or warning findings are fixed, minor items go to the backlog; Codex F001 at `0cb0f12e` (removal cancelled mid-save) goes to the backlog, to be fixed once for all settings routes. See 87-REVIEW.md, 87-REVIEW-FIX.md and `.planning/backlog/MAINTENANCE.md`.
- 2026-11-15 (Phase 87 discuss, owner): a failed removal shows its error on the instance row without a page reload, with fixed plain wording; a reset state file is set aside as one copy (both wrong-shape and truncated cases); other settings routes found unsafe and the Save/Add failure messages are recorded in the maintenance backlog, not fixed here; post-save cleanup failures are logged and the user sees a normal removal. See 87-CONTEXT.md.
- 2026-11-15 (v2.14 roadmap): 24 requirements mapped to 6 phases (87-92) with 100% coverage, no orphans, no double-mapping. Phase order follows the build order recommended in `.planning/research/SUMMARY.md`; LIFE and DELIV each kept in one phase per the roadmapping instruction; RMINST sequenced after CONSIST for the shared instance-removal route; Phase 92 depends on all five fix phases since it validates them rather than anticipating them.
- 2026-11-15 (v2.14 start, owner): Reliability scope confirmed as agreed in ROADMAP.md (state/config consistency 999.9, narrowed resource lifecycle 999.13, search-command delivery). Folded in from the backlog: bounding pre-upgrade database backups, a lifecycle for pending searches of a removed Sonarr instance (bugs-005), and SA-12 in reduced form (regression check plus an "unsupported" note; the 2026-11-14 correction showed startup is not affected). The dashboard card re-render/click item was not folded in. Milestone label v2.14, planned release v2.14.0; no v2.13.0 release will exist.
- 2026-10-21 (v2.13 roadmap amendment, owner-authorized for planning only): added the docs/planning review-classification policy. REVIEW-07/08 (Phase 83) define content-based classification (ordinary docs/planning gets a focused consistency review; agent instructions, workflows, hooks, permissions, acceptance/release policy and operational procedures need a risk assessment and technical review; mixed PRs follow their consequential changes; classification recorded against the exact head) and replace blanket "every PR" wording, keeping Codex paired with every BM code-review run. ACCEPT-03 (Phase 85) designs and verifies GitHub-check handling across ordinary-docs, sensitive-docs, mixed and misclassification cases without ad hoc check disabling. Existing protections stay until then; exact-commit owner acceptance stays for every PR. No live settings changed. Now 31 requirements.
- 2026-10-21 (v2.13 roadmap): 28 requirements mapped to 5 phases (82-86) with 100% coverage, no orphans. REVIEW-01 (BM update) folded into the start of Phase 83 rather than a standalone phase, per the granularity rule against single-requirement phases, while keeping its owner-approval gate as that phase's first explicit success criterion. PLANCHK (84) kept fully independent per owner instruction. CIMAINT + ACCEPT grouped into Phase 85 since both extend the Phase 82 CI baseline and CIMAINT-06 feeds Phase 83's risk-based review.
- 2026-10-21 (v2.12 closeout): the owner confirmed the review blueprint and the CI reference-baseline plan as written; they form the CI & Review Workflow milestone. No BM settings, CLAUDE.md, CI or acceptance changes until that milestone implements them.

- 2026-10-30 (Phase 86 discuss, owner): pilot = #48, #36, #44 + two new separate PRs (Refresh-counts skips a malformed record per item; card-template structured reason kind); PILOT-02 comparison is fresh on the Refresh-counts PR's first head; proof-based judging; retire routine vibe-check only if it made no proven unique catch (bar fixed before results). See 86-CONTEXT.md.
- 2026-10-30 (Phase 85.1 closeout, owner): kept the D-16 vibe-check fallback for bot/fork PRs rather than pinning `gpt-5.5` or allowlisting the code-mode notice; closed Phase 85.1 as an exception with live criterion 3 unmet (85.1-REVIEW-EVIDENCE.md).

Full decision log in PROJECT.md Key Decisions table. v2.12 phasing decisions are recorded above in "v2.12 milestone shape" / "Key v2.12 Phasing Rationale", derived from the approved design spec `docs/superpowers/specs/2026-10-08-search-correctness-design.md` (locked grading definitions §3, per-phase behavior + acceptance §4, ordering rationale §5).

- [Phase 88-01]: Followed CONTEXT.md D-01..D-09 exactly: no new dependency; canonical and just-written backups are structurally excluded from the prune candidate set, not merely filtered by a rule that could be bypassed.
- [Phase 88-02]: No code change to `triggarr/` and no new dependency (D-01); the telemetry regression test drives FastAPI's real ASGI lifespan via `TestClient` (not `async with lifespan_fn(app):`, which never reaches FastAPI's own telemetry wrapper), with an uncommitted negative control proving it would catch a regression (Run 1 FAIL, Run 2 PASS, recorded in 88-02-SUMMARY.md).
- [Phase 91-05]: Search-command POST retries only never-sent errors (fixed allowlist); may-have-reached errors and 502/504 raise CommandDeliveryUnconfirmed; GET retry unchanged
- [Phase 94]: 94-01: R4c limiter eviction reproduced in trusted-proxy config (F3); verdict deferred to 94-05
- [Phase 94]: 94-12: documentation states the OD-1 scheme deviation, the OD-4 Basic disconnect exception and the OD-5 limiter residual as the owner decided; every reproduced verdict row is fixed with its commit hash and nothing was sent to the owner; BNDRY-01, BNDRY-02, BNDRY-03 stay pending until CI and Phase 95 evidence
- [Phase 94]: 94-04: browser-boundary is a required CI job; all three engines ran locally with strict identical assertions (no ENGINE_DEVIATIONS, ENGINES_WITHOUT_CI_EVIDENCE empty); first GitHub run happens on the phase PR

### Pending Todos

None currently pending. (Bound/prune timestamped pre-migration DB backups, previously tracked here, closed 2026-11-17 by Phase 88 plan 01 -- BKUP-01/02.)

### Roadmap Evolution

Earlier entries (v2.8-v2.12) are archived in [STATE history](milestones/STATE-history-through-v2.12.md).

v2.13 roadmap created 2026-10-21 from the owner-confirmed review blueprint (`docs/bm-greptile-codex-blueprint.md`) and CI reference-baseline plan (`docs/ci-reference-baseline-plan.md`). 28 requirements across 5 phases (82-86, continuing from v2.12's Phase 81 — not reset to 1). 100% coverage, no orphans, no double-mapping. Phase order follows binding owner sequencing constraints (recorded in REQUIREMENTS.md and above): CISHIP first; REVIEW-01's BM-update gate folded into the start of the review-pairing phase; PLANCHK kept fully separate so it cannot block or bundle into review-pairing or CI phases; CIMAINT+ACCEPT grouped as baseline-extension work; PILOT last. Phase 81's `.planning/phases/` directory is explicitly preserved (not cleared) because PLANCHK-03's blind comparison needs the original plan inputs. Flat phase layout (`.planning/phases/<N>-<slug>/`) per the v2.7+ convention.

v2.14 roadmap created 2026-11-15 from the owner-confirmed scope in PROJECT.md and the build order recommended in `.planning/research/SUMMARY.md` (2026-11-15). 24 requirements across 6 phases (87-92, continuing from v2.13's Phase 86 — not reset to 1). 100% coverage, no orphans, no double-mapping. LIFE and DELIV each kept in one phase per the roadmapping instruction; RMINST sequenced after CONSIST for the shared instance-removal route; the built-image smoke-test phase (92) depends on all five fix phases. Flat phase layout (`.planning/phases/<N>-<slug>/`) per the v2.7+ convention; no phase directories created yet.

v2.15 roadmap created 2026-11-30 from the owner-confirmed scope and product decisions D-01..D-04 in REQUIREMENTS.md and the research in `.planning/research/SUMMARY.md` (2026-11-30). 15 requirements across 3 phases (93-95, continuing from Phase 92). 100% coverage. Owner-approved split: 93 hashing offload with reservation-based limiter (the offload creates the race), 94 boundary review as reproduce-then-fix, 95 compatibility on the built image plus a live check after merge. Empty 999.4/999.10 backlog dirs removed (folded into this milestone).

### Cross-cutting thread

For v2.13: Phase 83 is the shared substrate for Phase 86 (the paired review workflow Pilot exercises); Phase 82 is the shared substrate Phase 85 extends (CI baseline → follow-on CI improvements). Phase 84 (PLANCHK) is deliberately cross-cutting to nothing — it is isolated by owner instruction and touches no other v2.13 phase's deliverables.

For v2.14: Phase 87 is the shared substrate for Phase 90 (both touch the instance-removal route); Phases 87-91 together are the shared substrate for Phase 92 (the built-image smoke test demonstrates their fixes, not its own new behavior).

### Blockers/Concerns

- 2026-12-01 (owner decision, Phase 93 D-01..D-03): **Phase 93 merge hold.** The Phase 93 PR is reviewed and accepted as normal but is NOT merged to `main` until Phase 94 (Basic-auth failure limit, RLIM-02) has also passed its checks; then merge 93, then 94, then redeploy production. Reason: production follows `:main`, and 93 alone would leave the offloaded Basic path without a failure limit. Accepting 93 does not lift this hold. Wording for the PR description, checkpoint records and this file is in [93-MERGE-HOLD.md](phases/93-password-hashing-off-the-event-loop/93-MERGE-HOLD.md).
- 2026-11-13 (resolved the same day): CI on main failed after the PR #54 merge for three date-driven reasons (a new `opentelemetry-api` advisory, review-tooling tests that read the real clock, and two HIGH `zlib1g` findings in the base image). PR #57 fixed all three; main CI passes at `aeead4b`. The temporary Dockerfile step it added is tracked for removal in backlog/MAINTENANCE.md.
- _[Security-sensitive detail removed before publication; the full record is kept privately.]_

### Future Milestones

Organized 2026-10-18 following SeedSyncarr's structure; CI & Review Workflow became the active milestone (v2.13) on 2026-10-21. Reliability became the active milestone (v2.14) on 2026-11-15. Authentication Safety & Responsiveness became the active milestone (v2.15) on 2026-11-30. ROADMAP.md defines the further future milestones; release versions and phase numbers will be assigned during their planning.

1. **UI Redesign:** clearer status and actions on every screen and a phone layout, per the mockups in `docs/design/ui-redesign`.

Routine maintenance and the after-v2.12 owner-confirmed review-workflow proposal are in [maintenance](backlog/MAINTENANCE.md). [Earlier backlog and closed decisions](backlog/archive/2026-10-18/README.md) are archived rather than carried forward as pending tasks.

### Quick Tasks Completed

| Date | Task | Outcome |
|------|------|---------|
| 2026-05-19 | Address Dependabot alerts and PR | Merged PR #19 (idna 3.11→3.15, squash cc61133). Closes alert #12 (CVE-2026-45409, IDNA encoding bypass, medium). |
| 2026-10-22 | 261022-l7h: Fix card reasons label for skip-only rows (Phase 83 quick-task review demo, `--full`) | Verified. Test `7da265f`, fix `e0e72ba`; skip-only → "Show N skipped record(s)", 0-failure with unevaluated queue → "Show N detail(s)", real failures unchanged. BM quick review: 0 blockers, 2 warnings. Paired Codex pass recorded in 83-REVIEW-EVIDENCE.md. [261022-l7h](./quick/261022-l7h-fix-card-reasons-label-for-skip-only-row/) |
| 2026-10-30 | 261030-oaf: Stop Codex startup code-mode notice from failing the untrusted-path event audit (`--full`) | Not executed (owner decision). Research: disabling `code_mode` does not suppress the notice (default model is code-mode-only; `-m gpt-5.5` does). Owner kept the vibe-check fallback; no code change, no review. [261030-oaf](./quick/261030-oaf-stop-codex-startup-code-mode-notice-from/) |
| 2026-10-26 | 261026-s2v: Activate the Codex-routed plan checker for Triggarr only (`--full`) | Needs Review (verifier human_needed item since fixed: README disable semantics). Plugin under `.claude/plugins/planchk-router` (router `agent.spawn` hook + fail-closed PreToolUse guard), switched on only in gitignored `settings.local.json`. Live smoke: checker → codex `gpt-6-astra`, orchestrator → anthropic; guard refusal proven from real registration. Final head `4d7e677`: BM quick 0 blockers, Codex clean with 0 findings; records in 84-REVIEW-EVIDENCE.md. [261026-s2v](./quick/261026-s2v-activate-the-codex-routed-plan-checker-f/) |
| Phase 91 P05 | 30min | 2 tasks | 2 files |
| Phase 94 P01 | 15min | 3 tasks | 2 files |

### Reference Artifacts

- `docs/bm-greptile-codex-blueprint.md` -- v2.13 review-pairing source of truth (owner-confirmed 2026-10-21, as written)
- `docs/ci-reference-baseline-plan.md` -- v2.13 CI-baseline source of truth (owner-confirmed 2026-10-21, as written)
- `.planning/research/SUMMARY.md` -- v2.14 Reliability research (completed 2026-11-15); current for v2.14, defect confirmations and build-order rationale
- `docs/superpowers/specs/2026-10-08-search-correctness-design.md` -- v2.12 design spec
- `docs/superpowers/specs/2026-06-02-recovery-counts-config-design.md` -- v2.10 design spec
- `docs/superpowers/specs/2026-06-02-launch-hardening-design.md` -- v2.9 design spec
- `.planning/milestones/v2.9-ROADMAP.md` -- archived v2.9 roadmap
- `.planning/milestones/v2.8-ROADMAP.md` -- archived v2.8 roadmap
- `.planning/codebase/CONCERNS.md` -- v2.8 source audit (2026-05-25); file:line pointers

## Deferred Items

Items acknowledged and deferred at milestone close on 2026-11-14 and 2026-12-01:

| Kind | Item | Status |
|------|------|--------|
| uat | Phase 85 UAT item 5: the next release's CHANGELOG states that Python wheel/sdist are no longer attached as release assets (D-14) | Closed 2026-11-15 by v2.12.1 |
| follow-up | Add a "superseded by PILOT-03" note to docs/bm-greptile-codex-blueprint.md | Deferred (rides with the next substantive PR) |
| follow-up | Draft VALIDATION.md files for Phases 83, 85 and 86 (nyquist_compliant false) | Deferred (owner has not asked for them) |
| follow-up | Tag-triggered publication is unverified until the next authorized release (Phase 82 waiver) | Closed 2026-11-15: tag-triggered Release run 43758123019 succeeded for v2.12.1 |
| follow-up | Phase 87 deep-review deferrals: `save_settings` close loop not cancellation-safe, self-cancelled close aborts a committed removal's response, startup set-aside copy blocks the loop, BM iteration 6 IN-01..03 | Deferred 2026-11-16 (backlog/MAINTENANCE.md) |
| follow-up | Phase 88 review deferrals: remove retry backups once an upgrade succeeds, disk-full retry copy locks startup, PR-head IN-01/IN-02 (single-process `.partial` assumption, prune log wording) | Deferred 2026-11-17 (backlog/MAINTENANCE.md) |
| follow-up | Isolated Codex review for bot/fork PRs is incomplete on current Codex models (Phase 85.1 exception); vibe-check fallback stays | Deferred (reopening tracked in backlog/MAINTENANCE.md) |
| release | Release note for Phase 90's one-time "Instance removed" relabel of older orphaned searches (material in 90-08-SUMMARY.md) | Deferred 2026-12-01 to the next release |
| follow-up | v2.14 audit tech debt: queued Refresh counts not revalidated after a removal (SA-01); `db.py` get_trackable_entries docstring/prune comment omit "unconfirmed"; PR #69 review info items incl. wait-budget test derivation | Deferred 2026-12-01 (backlog/MAINTENANCE.md) |
| future | FUT-14: ask the *arr app whether an unconfirmed command arrived and resolve it | Deferred (owner, 2026-11-15) |
| artifact-audit | Close-time audit flags: 87/90/91/92 VERIFICATION `human_needed` (all resolved in completed HUMAN-UAT files); 92-HUMAN-UAT `passed`; quick 261129-zst has no SUMMARY (merged as PR #66) | Acknowledged 2026-12-01, no action needed |

## Session Continuity

Last session: 2026-12-07T02:30:00Z
Stopped at: PR #75 (Phase 94) merged; main merged into Phase 95; next: fix the login race (Phase 95 Codex F001), then the pre-merge review rerun on the new head
Resume file: .planning/phases/95-compatibility-verification/95-REVIEW.md

## Operator Next Steps

- v2.15 Phase 95: at the pre-merge boundary (16 of 18 plans). Main (PR #72 and PR #75) merged in on 2026-12-06. Next: fix the login race (Codex F001 on `e5ac0daa`: `login_post` does not re-check the credentials after the password check), then BM code review, Codex and vibe-check (high risk) on the new head, the /deep-review offer, push and open the Phase 95 PR. The held Phase 94 evidence commit `46ac728d` and the uncommitted Codex evidence (92, 93, 94, 95) ride with it, after the secret checks. 95-13 and 95-14 (live production check) run after the PR merges
- v2.15 Phase 94: merged as PR #75 (`6212e471`, 2026-12-06), accepted at `79bc99f8`. It brought in 95-15, 95-17 and 95-18 (same-origin paths, Greptile 4764909827). Deferred items are in `.planning/backlog/MAINTENANCE.md`; FIX5 SA-01 (a password change does not rotate the API key) awaits an owner decision
- v2.15 Phase 93: merged as PR #72 (`8a832f57`, 2026-12-06), together with the PR #76 OpenSSL 3.5.10 fix (`40d8c37c`). The merge hold ended when PR #75 merged. Production redeploy of `:main` is approved by the owner once main CI on `6212e471` is green
- v2.14.0 released 2026-12-01 (PR #70 merged as `f94a3aa8`, tag `v2.14.0`). Post-release closeout (STATE release record, held 92 review evidence, backlog IN-05) rides with the Phase 93 PR
- Push the held planning commits on `phase-92-built-image-recovery-demonstration` (and the held `planning/post-v2.12.1` branch) with the next substantive PR, not on their own. Production compose tracks `:main`; whether the NAS has been recreated on the `98bed220` image has not been checked
- `.planning/` is excluded locally (`.git/info/exclude`): tracked planning files are carried by Git, new ones need `git add -f`
