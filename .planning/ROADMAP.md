# Roadmap: Triggarr

## Overview

Triggarr is a single-process automation daemon that cycles through Radarr, Sonarr, and Lidarr's wanted/cutoff-unmet lists on a configurable schedule, with closed-loop download tracking. Security invariants (no API key in any HTTP response) are established from day one and never relaxed.

## Milestones

- ✅ v1.0 MVP -- Phases 1-8 (shipped 2026-02-24) -- [archive](milestones/v1.0-ROADMAP.md)
- ✅ v1.1 Ship & Document -- Phases 9-12 (shipped 2026-02-24) -- [archive](milestones/v1.1-ROADMAP.md)
- ✅ v1.2 Polish & Harden -- Phases 13-16 (shipped 2026-02-24) -- [archive](milestones/v1.2-ROADMAP.md)
- ✅ v2.0 Closed-Loop Tracking -- Phases 17-22 (shipped 2026-03-09) -- [archive](milestones/v2.0-ROADMAP.md)
- ✅ v2.1 Harden & Fix -- Phases 23-24 (shipped 2026-03-09) -- [archive](milestones/v2.1-ROADMAP.md)
- ✅ v2.2 Skip Unreleased Media -- Phases 25-28 (shipped 2026-03-09) -- [archive](milestones/v2.2-ROADMAP.md)
- ✅ v2.3 Multi-Instance & Tag Filtering -- Phases 33-44 (shipped 2026-03-14) -- [archive](milestones/v2.3-ROADMAP.md)
- ✅ v2.4 Community Polish & Test Hardening -- Phases 45-47 (shipped 2026-04-09) -- [archive](milestones/v2.4-ROADMAP.md)
- ✅ v2.5 Dashboard UI Refresh -- Phases 48-53 (shipped 2026-04-13) -- [archive](milestones/v2.5-ROADMAP.md)
- ✅ v2.6 Built-In Authentication -- Phases 54-59 (shipped 2026-04-15) -- [archive](milestones/v2.6-ROADMAP.md)
- ✅ v2.7 Dashboard Scale Refresh -- Phases 60-63 (shipped 2026-04-18) -- [archive](milestones/v2.7-ROADMAP.md)
- ✅ v2.8 Hardening & Observability -- Phases 64-67 (shipped 2026-06-01) -- [archive](milestones/v2.8-ROADMAP.md)
- ✅ v2.9 Launch-Hardening / Sibling Consistency -- Phases 68-71 (shipped 2026-06-03) -- [archive](milestones/v2.9-ROADMAP.md)
- ✅ v2.10 Recovery, Counts & Config Parity -- Phases 72-75 (shipped 2026-06-04) -- [archive](milestones/v2.10-ROADMAP.md)
- ✅ v2.11 Never-Searched-First Search Queue Priority -- Phase 76 (shipped 2026-06-04) -- [archive](milestones/v2.11-ROADMAP.md)
- ✅ v2.12 Search Correctness & Trustworthy Feedback -- Phases 77-81 (shipped 2026-10-21) -- [archive](milestones/v2.12-ROADMAP.md)
- ✅ v2.13 CI & Review Workflow -- Phases 82-86 (shipped 2026-11-14) -- [archive](milestones/v2.13-ROADMAP.md)
- ✅ v2.14 Reliability -- Phases 87-92 (shipped 2026-12-01) -- [archive](milestones/v2.14-ROADMAP.md)
- 🔨 v2.15 Authentication Safety & Responsiveness -- Phases 93-95 (in progress)

## Phases

<details>
<summary>v1.0 MVP (Phases 1-8) -- SHIPPED 2026-02-24</summary>

- [x] Phase 1: Foundation (3/3 plans) -- completed 2026-02-23
- [x] Phase 2: Search Engine (3/3 plans) -- completed 2026-02-24
- [x] Phase 3: Web UI (3/3 plans) -- completed 2026-02-24
- [x] Phase 4: Docker (1/1 plan) -- completed 2026-02-24
- [x] Phase 5: Security Hardening (2/2 plans) -- completed 2026-02-24
- [x] Phase 6: Bug Fixes & Resilience (3/3 plans) -- completed 2026-02-24
- [x] Phase 7: Test Coverage (2/2 plans) -- completed 2026-02-24
- [x] Phase 8: Tech Debt Cleanup (1/1 plan) -- completed 2026-02-24

</details>

<details>
<summary>v1.1 Ship & Document (Phases 9-12) -- SHIPPED 2026-02-24</summary>

- [x] Phase 9: CI/CD Pipeline (1/1 plan) -- completed 2026-02-24
- [x] Phase 10: Release Pipeline (1/1 plan) -- completed 2026-02-24
- [x] Phase 11: Search Enhancements (2/2 plans) -- completed 2026-02-24
- [x] Phase 12: Documentation (1/1 plan) -- completed 2026-02-24

</details>

<details>
<summary>v1.2 Polish & Harden (Phases 13-16) -- SHIPPED 2026-02-24</summary>

- [x] Phase 13: CI & Search Diagnostics (2/2 plans) -- completed 2026-02-24
- [x] Phase 14: Dashboard Observability (2/2 plans) -- completed 2026-02-24
- [x] Phase 15: Search History UI (2/2 plans) -- completed 2026-02-24
- [x] Phase 16: Deep Code Review (2/2 plans) -- completed 2026-02-24

</details>

<details>
<summary>v2.0 Closed-Loop Tracking (Phases 17-22) -- SHIPPED 2026-03-09</summary>

- [x] Phase 17: Foundation & DB Preparation (3/3 plans) -- completed 2026-02-25
- [x] Phase 18: Security & Operations (2/2 plans) -- completed 2026-02-25
- [x] Phase 19: Tracking Infrastructure (2/2 plans) -- completed 2026-02-25
- [x] Phase 20: Tracking Integration (3/3 plans) -- completed 2026-02-25
- [x] Phase 20.1: Deep Review — Security & Safety (2/2 plans) -- completed 2026-02-26
- [x] Phase 20.2: Deep Review — Code Quality (2/2 plans) -- completed 2026-02-26
- [x] Phase 21: Dashboard & Stats (2/2 plans) -- completed 2026-03-07
- [x] Phase 22: Rename to Triggarr (2/2 plans) -- completed 2026-03-07

</details>

<details>
<summary>v2.1 Harden & Fix (Phases 23-24) -- SHIPPED 2026-03-09</summary>

- [x] Phase 23: Deploy Fixes (1/1 plan) -- completed 2026-03-09
- [x] Phase 24: Hardening (1/1 plan) -- completed 2026-03-09

</details>

<details>
<summary>v2.2 Skip Unreleased Media (Phases 25-28) -- SHIPPED 2026-03-09</summary>

- [x] Phase 25: Filter Foundation (1/1 plan) -- completed 2026-03-09
- [x] Phase 26: Settings UI & Engine Integration (1/1 plan) -- completed 2026-03-09
- [x] Phase 27: Dashboard Display (1/1 plan) -- completed 2026-03-09
- [x] Phase 28: Fix Code Review Findings (2/2 plans) -- completed 2026-03-09

</details>

<details>
<summary>v2.3 Multi-Instance & Tag Filtering (Phases 33-44) -- SHIPPED 2026-03-14</summary>

- [x] Phase 33: Config Model & Migration (2/2 plans) -- completed 2026-03-11
- [x] Phase 34: State Model & Cursor Isolation (2/2 plans) -- completed 2026-03-11
- [x] Phase 35: Client Registry & Tag Resolution (1/1 plan) -- completed 2026-03-11
- [x] Phase 36: Search Engine & Tag Filtering (2/2 plans) -- completed 2026-03-11
- [x] Phase 37: Database Schema & Instance Scoping (1/1 plan) -- completed 2026-03-11
- [x] Phase 38: Scheduler & Tracking Wiring (1/1 plan) -- completed 2026-03-11
- [x] Phase 39: Web UI Integration (1/1 plan) -- completed 2026-03-11
- [x] Phase 40: Fix Multi-Instance Bugs (3/3 plans) -- completed 2026-03-12
- [x] Phase 41: Multi-Instance Settings UI (1/1 plan) -- completed 2026-03-12
- [x] Phase 42: Dashboard Enhancements (2/2 plans) -- completed 2026-03-13
- [x] Phase 43: Update Notification & Cleanup (1/1 plan) -- completed 2026-03-13
- [x] Phase 44: Deep Review Fixes (1/1 plan) -- completed 2026-03-14

</details>

<details>
<summary>v2.4 Community Polish & Test Hardening (Phases 45-47) -- SHIPPED 2026-04-09</summary>

- [x] Phase 45: Community Health & Repo Metadata (2/2 plans) -- completed 2026-04-09
- [x] Phase 46: Test Hardening -- Infrastructure Failures (2/2 plans) -- completed 2026-04-09
- [x] Phase 47: Test Hardening -- State & Search Edge Cases (2/2 plans) -- completed 2026-04-09

</details>

<details>
<summary>v2.5 Dashboard UI Refresh (Phases 48-53) -- SHIPPED 2026-04-13</summary>

- [x] Phase 48: Foundations & Navigation Chrome (3/3 plans) -- completed 2026-04-13
- [x] Phase 49: Stats & Health Strip (3/3 plans) -- completed 2026-04-13
- [x] Phase 50: App Cards & Services Grid (2/2 plans) -- completed 2026-04-13
- [x] Phase 51: Application Log Redesign (3/3 plans) -- completed 2026-04-13
- [x] Phase 52: Recent Activity Rail (2/2 plans) -- completed 2026-04-13
- [x] Phase 53: Docs & Metadata (2/2 plans) -- completed 2026-04-13

</details>

<details>
<summary>v2.6 Built-In Authentication (Phases 54-59) -- SHIPPED 2026-04-15</summary>

- [x] Phase 54: Auth Config & Helpers (2/2 plans) -- completed 2026-04-14
- [x] Phase 55: Auth Middleware & Health Endpoint (2/2 plans) -- completed 2026-04-15
- [x] Phase 56: First-Run Setup & Login (4/4 plans) -- completed 2026-04-15
- [x] Phase 57: Settings Security & Nav Logout (2/2 plans) -- completed 2026-04-15
- [x] Phase 58: Auth Test Suite (2/2 plans) -- completed 2026-04-15
- [x] Phase 59: Security Hardening (4/4 plans) -- completed 2026-04-15

</details>

<details>
<summary>v2.7 Dashboard Scale Refresh (Phases 60-63) -- SHIPPED 2026-04-18</summary>

- [x] Phase 60: Foundation & Header (3/3 plans) -- completed 2026-04-16
- [x] Phase 61: Stat Cards & App Cards (2/2 plans) -- completed 2026-04-16
- [x] Phase 62: Activity Rail & Log Viewer (2/2 plans) -- completed 2026-04-17
- [x] Phase 63: Header Favicon Icon (1/1 plan) -- completed 2026-04-17

</details>

<details>
<summary>v2.8 Hardening & Observability (Phases 64-67) -- SHIPPED 2026-06-01</summary>

- [x] Phase 64: Data Safety & Config Integrity (4/4 plans) -- completed 2026-05-26
- [x] Phase 65: Scheduler Hardening & Resilience (4/4 plans) -- completed 2026-05-26
- [x] Phase 66: Security Hardening (5/5 plans) -- completed 2026-05-26
- [x] Phase 67: Observability & CSRF Test Coverage (3/3 plans) -- completed 2026-05-31

Full phase details: [milestones/v2.8-ROADMAP.md](milestones/v2.8-ROADMAP.md)

</details>

<details>
<summary>✅ v2.9 Launch-Hardening / Sibling Consistency (Phases 68-71) -- SHIPPED 2026-06-03</summary>

- [x] Phase 68: Code-track hostile-reader discovery (1/1 plan) -- completed 2026-06-02
- [x] Phase 69: Code-track hardening (3/3 plans) -- completed 2026-06-02
- [x] Phase 70: Presentation discovery (1/1 plan) -- completed 2026-06-02
- [x] Phase 71: Presentation rewrite (6/6 plans) -- completed 2026-06-02

Full phase details: [milestones/v2.9-ROADMAP.md](milestones/v2.9-ROADMAP.md)

</details>

<details>
<summary>✅ v2.10 Recovery, Counts & Config Parity (Phases 72-75) -- SHIPPED 2026-06-04</summary>

- [x] Phase 72: Password Reset Backend & Token Lifecycle (3/3 plans) -- completed 2026-06-03
- [x] Phase 73: Password Reset UI (1/1 plan) -- completed 2026-06-03
- [x] Phase 74: Count-Only Refresh (3/3 plans) -- completed 2026-06-04
- [x] Phase 75: Drain-Timeout Config Parity & Deferred-Record Correction (4/4 plans) -- completed 2026-06-04

Full phase details: [milestones/v2.10-ROADMAP.md](milestones/v2.10-ROADMAP.md)

</details>

<details>
<summary>✅ v2.11 Never-Searched-First Search Queue Priority (Phase 76) -- SHIPPED 2026-06-04</summary>

- [x] Phase 76: Never-Searched-First Search Queue (3/3 plans) -- completed 2026-06-04

Replaced the integer-cursor walk with an ordered per-instance searched-log on `AppState` + a pure `prioritize_batch()` dispatcher (never-searched-first, top-up oldest-searched-first, mark-on-attempt, reset-per-pass, prune-to-eligible, commit-at-cycle-end); `_merge_defaults` strips legacy cursor keys on load; `slice_batch` removed. QUEUE-01..11.

Full phase details: [milestones/v2.11-ROADMAP.md](milestones/v2.11-ROADMAP.md)

</details>

<details>
<summary>✅ v2.12 Search Correctness & Trustworthy Feedback (Phases 77-81) -- SHIPPED 2026-10-21</summary>

- [x] Phase 77: Secret & Reset-Token Log Hygiene (5/5 plans) -- completed 2026-10-08
- [x] Phase 78: Honest Cycle Outcomes (5/5 plans) -- completed 2026-10-09
- [x] Phase 79: Tag-Scoped Searches Stay in Scope (4/4 plans) -- completed 2026-10-18
- [x] Phase 80: Cycle Robustness & Sonarr Season Dedup (5/5 plans) -- completed 2026-10-18
- [x] Phase 81: Correct Sonarr Grab Attribution + v5 Compatibility (14/14 plans) -- completed 2026-10-21

Search exactly what the user configured and report honestly what happened. Reset tokens and *arr secrets stay out of the in-app logs; each cycle is graded Success/Partial/Failed/Nothing needed; an unresolved tag skips its queue; one malformed record no longer wedges a cycle and a Sonarr season gets at most one dispatch per cycle; Sonarr grabs credit only the matching series+season, once, counting distinct episodes, with stable instance IDs and an honest stats cutover note; Sonarr v5 compatibility verified live on isolated v5/v4 sandboxes. Released as v2.12.0 (PRs #26-#30; tag on dbb38fa).

Full phase details: [milestones/v2.12-ROADMAP.md](milestones/v2.12-ROADMAP.md)

</details>

<details>
<summary>✅ v2.13 CI & Review Workflow (Phases 82-86) -- SHIPPED 2026-11-14</summary>

- [x] Phase 82: CI Tests What We Ship (9/9 plans) -- completed 2026-10-22
- [x] Phase 83: Paired BM + Codex Review & Risk-Based Depth (10/10 plans) -- completed 2026-10-23
- [x] Phase 84: Codex Plan-Checker Investigation (7/7 plans) -- completed 2026-10-26
- [x] Phase 85: Follow-on CI Improvements & Acceptance Usability (19/19 plans) -- completed 2026-10-28
- [x] Phase 85.1: Isolated Codex Review for Untrusted PRs (INSERTED) (10/10 plans) -- completed 2026-10-30 as an owner exception (live criterion 3 unmet)
- [x] Phase 86: Pilot & Reference Record (10/10 plans) -- completed 2026-11-14

CI now tests the exact image it publishes (startup, browser regressions, release-version identity) behind one required gate; every BM code review is paired with an independent exact-commit Codex pass, with review depth and vibe-check set by risk and a content-based classification for docs changes; dependency, image-scan, workflow-lint, coverage and publish-permission hardening; an acceptance register that is safe under concurrent PRs; a five-PR pilot, the owner's decision to end routine vibe-check (required at high risk only), and an adoption guide for other repositories. Not a versioned release: production stays on v2.12.0 until the next release is cut.

Full phase details: [milestones/v2.13-ROADMAP.md](milestones/v2.13-ROADMAP.md) · Audit: [milestones/v2.13-MILESTONE-AUDIT.md](milestones/v2.13-MILESTONE-AUDIT.md)

</details>

<details>
<summary>✅ v2.14 Reliability (Phases 87-92) -- SHIPPED 2026-12-01</summary>

- [x] Phase 87: Settings & State-File Safety (3/3 plans) -- completed 2026-11-16 (PR #62)
- [x] Phase 88: Bounded Upgrade Backups & Telemetry Regression (2/2 plans) -- completed 2026-11-17 (PR #63)
- [x] Phase 89: Startup & Shutdown Resource Cleanup (2/2 plans) -- completed 2026-11-19 (PR #64)
- [x] Phase 90: Removed-Instance Pending-Search Lifecycle (8/8 plans) -- completed 2026-11-30 (PR #65; UAT fix F2 PR #67)
- [x] Phase 91: Search-Command Delivery Confidence (7/7 plans) -- completed 2026-12-01 (PR #68)
- [x] Phase 92: Built-Image Recovery Demonstration (4/4 plans) -- completed 2026-12-01 (PR #69)

Keep scheduled searching and saved state correct through failed writes, ambiguous network responses, partial startup and shutdown. A failed settings write during instance removal leaves live state intact and a non-object state file recovers to defaults; pre-upgrade backups are capped; a partial startup closes what it opened and one failed close no longer blocks the rest; a removed instance's pending searches end as "Instance removed" and are never credited to a reused name; a search command that may have arrived is never blindly resent and is tracked as "unconfirmed"; CI proves both recovery paths on the real built image. Not a versioned release: the latest tag is still v2.12.1, and production runs `main`.

Full phase details: [milestones/v2.14-ROADMAP.md](milestones/v2.14-ROADMAP.md) · Audit: [milestones/v2.14-MILESTONE-AUDIT.md](milestones/v2.14-MILESTONE-AUDIT.md)

</details>

### 🔨 v2.15 Authentication Safety & Responsiveness (Phases 93-95, in progress)

- [ ] **Phase 93: Password Hashing Off the Event Loop** - Checking a password no longer stalls other requests or scheduled searches, and the login limit holds under simultaneous guesses
- [ ] **Phase 94: Auth-Boundary Review, Reproduce Then Fix** - Each boundary item gets an evidence-backed verdict; reproduced defects and the three owner-decided protections are fixed with regression tests
- [ ] **Phase 95: Compatibility Verification** - Browser, API-key, Basic and reverse-proxy access proven on the built image, then production checked live after merge

### Phase 93: Password Hashing Off the Event Loop

**Goal**: Checking or hashing a password no longer stalls other web requests or scheduled searches, sign-in results stay exactly as they are today, and the login form's failed-attempt limit still holds when many guesses arrive at once.
**Depends on**: Nothing (first phase of this milestone)
**Requirements**: HASH-01, HASH-02, HASH-03, RLIM-01
**Success Criteria** (what must be TRUE):

  1. While a password is being checked or hashed on any path (login, first-run setup, password change, password reset, Basic-auth request), a concurrent `/health` request completes and scheduled searches keep running; the responsiveness test fails on the pre-change code and passes after.
  2. Sign-in results are unchanged: a password hash created before this milestone still verifies, new hashes keep the same format and cost, passwords longer than 72 bytes behave exactly as today on every path, wrong passwords are still rejected on every path, password change and reset keep their protection against two concurrent changes, and the existing auth test suite passes unmodified.
  3. Never more than 2 password checks run at once (fewer on a single-core host); extra requests wait their turn instead of being rejected; a cancelled or disconnected request keeps its slot until its hash has actually finished and then always releases it, so full capacity is back after a burst with disconnects.
  4. 25-30 simultaneous wrong passwords from one client address lead to at most 10 password checks; the rest are refused immediately with the existing "too many attempts" response without running a check, and a request that disconnects before its result is known still counts as a failure.
  5. A successful login releases only its own reservation and never erases other requests' failures: 9 failures, then a success, then a failure is not refused, and the existing rate-limit unit tests pass.

**Plans**: 5 plans

Plans:

**Wave 1**

- [x] 93-01-PLAN.md — async password hashing wrappers: 2-slot cap, queueing, slot kept until the hash finishes on cancellation

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 93-02-PLAN.md — attempt limiter with atomic reserve and own-entry release; login limiter helpers delegate to it

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 93-03-PLAN.md — request-level tests committed alone and recorded failing on the pre-change handlers

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 93-04-PLAN.md — login reserves before an off-loop check; setup, change, reset and Basic auth await the wrappers

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 93-05-PLAN.md — acceptance evidence on the final code and the merge-hold record

Notes: the reservation helper is built reusable here so Phase 94 can apply it to Basic auth; Basic-auth limiting itself is Phase 94 (RLIM-02). Lock scope for password change and reset is unchanged. Merge held: this phase's PR is not merged to `main` on its own; it merges immediately before Phase 94's PR, once both have passed their checks, and production is redeployed only after both are merged (93-CONTEXT D-01..D-03).

### Phase 94: Auth-Boundary Review, Reproduce Then Fix

**Goal**: Every auth-boundary review item has a written verdict backed by tests, reproduced defects are fixed with regression tests, and the three owner-decided protections (a Basic-auth failed-attempt limit, wrong usernames counted like wrong passwords, cross-site browser requests rejected) are in place without breaking API-key, Basic or correctly proxied browser access.
**Depends on**: Phase 93 (reuses the async password check and the reservation helper); built on the Phase 93 branch, whose PR stays unmerged until this phase has also passed its checks (merge held, 93-CONTEXT D-01..D-03)
**Requirements**: BNDRY-01, BNDRY-02, BNDRY-03, BNDRY-04, BNDRY-05, RLIM-02, RLIM-03
**Success Criteria** (what must be TRUE):

  1. A verdict table in the phase directory gives each review item (no Origin/Referer, exempt-path matching, sub-path deployment, the rate-limit client address with and without a trusted proxy, cookie flags, CSP) a verdict of reproduced, ruled out or needs deployment evidence, with its test or evidence. The verdicts are written before any production change for these items, real-server items are checked against a real uvicorn server, every reproduced defect has a regression test that fails on the unfixed code, and every "needs deployment evidence" row names the Phase 95 check that settles it.
  2. Basic-auth requests allow at most 10 failed attempts per 5 minutes per client address on a counter separate from the login form's: an ordinary wrong credential still gets 401 with `WWW-Authenticate: Basic realm="Triggarr"`, a limited client gets 429 with `Retry-After` and is unlocked when the window passes even if it kept retrying, and neither path's flood can use up the other's allowance. A wrong username uses up the same allowance as a wrong password on both paths, and the security documentation states the accepted username-timing difference.
  3. A state-changing request carrying `Sec-Fetch-Site: cross-site` is rejected with 403 in Forms, Basic, External and Disabled modes, including when Origin and Referer are both absent; requests carrying none of these headers (API-key scripts, Basic clients, curl) and same-origin or same-site browser requests, including htmx, keep working; the documentation states that a header-less request is a known limitation, not proof of safety.
  4. Legitimate browser access through a correctly configured reverse proxy is not wrongly rejected: a same-origin request with an explicit default port, a mixed-case host or a trusted proxy is accepted, while a foreign origin, including look-alike hosts, is rejected. The documentation explains how to trust a proxy running in another Docker container and warns against trusting every address; if the shared rate-limit bucket behind an untrusted proxy reproduces, a single rate-limited warning names the untrusted peer and nothing else.
  5. Paths that skip sign-in match exactly: the probe matrix (`/loginx`, `/login/`, `/healthz`, `/static/../settings`, encoded and doubled slashes, `/resetx`) behaves as specified, and a test pins the full list of routes reachable without signing in. If the sub-path defect reproduces, then under a sub-path sign-in, setup, reset, health and static files stay reachable without signing in, protected pages stay protected, and the post-login return address stays inside the app.

**Plans**: 12 plans

Plans:

**Wave 1**

- [x] 94-01-PLAN.md — real-uvicorn test fixture; sub-path, client-address, Secure-flag and path-probe characterization on a real server; limiter-eviction test in supported configurations (no production edits)
- [x] 94-02-PLAN.md — public routes and mounts pinned from the whole application route table; exempt-matching, Origin and security-header characterization (no production edits)
- [x] 94-03-PLAN.md — cookie flags at every set/clear site; login-form, Basic-auth, eviction-mechanism and cross-site characterization (no production edits)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 94-04-PLAN.md — three-browser evidence (Chromium, Firefox, WebKit) against a real server; evidence runner with the recorded D-06 fallback; the required `browser-boundary` CI job

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 94-05-PLAN.md — owner decisions of 2026-12-01 put on record; verdict table with fail-before evidence and its consistency test, written before any production change

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 94-06-PLAN.md — Basic-auth failed-attempt limit, wrong-username counting, non-ASCII username fix, lockout warning, the disconnect-before-result rule; eviction rule changed if its verdict row reproduced

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 94-07-PLAN.md — login whose client left while queued is aborted before its password check and still counted (SA-01); non-ASCII username on the login form

**Wave 6** *(blocked on Wave 5 completion)*

- [x] 94-08-PLAN.md — cross-site rejection by `Sec-Fetch-Site` in all four auth modes; normalized Origin comparison of host and port

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 94-09-PLAN.md — exact exempt-path matching; sub-path-aware sign-in, redirects, return address and templates

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 94-10-PLAN.md — security headers on every response including 500; untrusted-proxy warning if the shared limit reproduced

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 94-11-PLAN.md — owner decides any item a fix plan had to escalate: fix now or backlog (no pause if nothing was escalated)

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 94-12-PLAN.md — proxy-trust, sign-in-limit, cross-site and username-timing documentation; verdict resolutions

Plan shape: a reproduce plan first (characterization tests and the verdict table, no production edits), then a fix plan covering reproduced items only. Built regardless of the verdicts, because they are owner decisions: the `Sec-Fetch-Site` rule (D-03, BNDRY-02), the Basic-auth limit (D-01, RLIM-02) and wrong-username counting with documented timing (D-02, RLIM-03). Items that do not reproduce are recorded as ruled out with their evidence. If the review finds an active credential exposure or exploitable bypass, its fix is pulled forward into its own early plan.

Follow-up from the Phase 93 review (owner decision 2026-12-01, item SA-01): abort a login request whose client has disconnected while it is still queued for a hash slot, still counting it as a failed attempt. Details in `.planning/backlog/MAINTENANCE.md`. This is a follow-up note and does not change the committed scope above.

### Phase 95: Compatibility Verification

**Goal**: Every supported way of reaching and signing in to Triggarr still works on the built image after this milestone's changes, and the owner's production deployment is checked live after merge as one real-world sample.
**Depends on**: Phases 93 and 94 (needs the final code and a built image); COMPAT-04 runs after merge
**Requirements**: COMPAT-01, COMPAT-02, COMPAT-03, COMPAT-04
**Success Criteria** (what must be TRUE):

  1. On the built image, browser first-run setup, login, logout, password change and password reset work: the existing browser end-to-end suite passes, and so does a run that starts from a settings file whose password hash predates v2.15.
  2. Against the built image, API-key requests with no Origin/Referer succeed, Basic requests get 200 with valid credentials and 401 plus `WWW-Authenticate` with invalid ones, and a scheduled search cycle completes on time while a burst of sign-in attempts is in progress.
  3. Automated tests against a real running server cover direct access over plain HTTP, nginx with and without Host rewriting, Traefik, Caddy, SWAG-style nginx and a sub-path deployment. For each, browser-style login, a state-changing request, the Secure cookie flag over HTTPS and the client address seen by the rate limiter behave as documented, and any setup that needs a specific proxy setting has it written in the docs.
  4. After merge, how production is reached is re-confirmed (D-04) and a recorded live walkthrough of the owner's deployment shows login and logout, the cookie's flags over plain HTTP on the LAN, a state-changing request from the browser and continuing scheduled cycles; any defect found is fixed or recorded with an owner decision.

**Plans**: 18 plans

Plans:

**Before merge** (reviewed and merged as one pull request)

- [ ] 95-01-PLAN.md — Test harness building blocks: Triggarr with env vars and a network name, real proxy and client containers, request timestamps
- [ ] 95-02-PLAN.md — COMPAT-01: pre-v2.15 settings fixture, browser password change and reset, browser job minimum raised
- [ ] 95-03-PLAN.md — Compatibility test package: digest-pinned proxy images, isolated test environments, shared row checks, direct plain-HTTP row
- [ ] 95-04-PLAN.md — COMPAT-02: API-key and Basic clients; a scheduled cycle starts and finishes on time during a real password-hashing burst
- [ ] 95-05-PLAN.md — nginx rows (Host forwarded, default Host handling, SWAG-style on port 443 and on other ports) with tested example configs
- [ ] 95-06-PLAN.md — Traefik, Caddy and sub-path rows with tested example configs
- [ ] 95-07-PLAN.md — Required `compat-matrix` CI job wired into CI ready, release policy and guard tests
- [ ] 95-08-PLAN.md — Record matrix outcomes and classify reproduced items; owner decides only minor items that need a large change
- [ ] 95-15-PLAN.md — M20 fix, part 1 of 4 (after 95-08, before the 95-09 gate): one helper for same-origin addresses; handler redirects and the sign-in, setup and reset pages; regression tests that failed first
- [ ] 95-16-PLAN.md — M20 fix, part 2 of 4 (after 95-15): the trailing-slash redirect answers with a same-origin path; real-proxy coverage behind unlisted nginx, Traefik and Caddy; R11 records updated
- [ ] 95-17-PLAN.md — M20 fix, part 3 of 4 (after 95-16): shared page frame, dashboard and its live-update fragments, tested in each conditional state
- [ ] 95-18-PLAN.md — M20 fix, part 4 of 4 (after 95-17): Settings and History; every-page same-origin test with mutation tests; browser sign-in behind an unlisted HTTPS proxy passes for nginx, Traefik and Caddy; M20 recorded as fixed
- [ ] 95-09-PLAN.md — Fix gate: route each item that must be fixed to its own fix plan; pass only when each is fixed with a regression test
- [ ] 95-10-PLAN.md — Reverse-proxy guide and README section tied to the tested example files
- [ ] 95-11-PLAN.md — Only if the owner sent an item to the backlog: required jobs accept exactly those recorded expected failures and no other skip
- [ ] 95-12-PLAN.md — Settle Phase 94 rows R3, R7, R11; lock the matrix record; mark the pre-merge boundary where review takes over

**After merge** (started only once the owner has merged PR #72, PR #75 and the Phase 95 PR)

- [ ] 95-13-PLAN.md — Confirm merge and published image, owner go-ahead, redeploy, re-confirm how production is reached
- [ ] 95-14-PLAN.md — Recorded live production walkthrough (COMPAT-04)

Notes: any Phase 94 verdict row marked "needs deployment evidence" is settled by a named check in this phase. COMPAT-03 is the release guarantee for all users and does not depend on how the owner's deployment is reached; COMPAT-04 is an extra sample, follows the repository's live-check rules, and can only run after the phase's PR is merged, so the phase is not finished until that walkthrough is recorded.

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 72. Password Reset Backend & Token Lifecycle | 3/3 | Complete   | 2026-06-03 |
| 73. Password Reset UI | 1/1 | Complete   | 2026-06-03 |
| 74. Count-Only Refresh | 3/3 | Complete   | 2026-06-04 |
| 75. Drain-Timeout Config Parity & Deferred-Record Correction | 4/4 | Complete   | 2026-06-04 |
| 76. Never-Searched-First Search Queue | 3/3 | Complete    | 2026-06-04 |
| 77. Secret & Reset-Token Log Hygiene | 5/5 | Complete | 2026-10-08 (merged/deployed 2026-10-18) |
| 78. Honest Cycle Outcomes | 5/5 | Complete (UAT partial: fixture for amber/legacy) | 2026-10-09 (merged/deployed 2026-10-18) |
| 79. Tag-Scoped Searches Stay in Scope | 4/4 | Complete (79-3 automated only) | 2026-10-18 |
| 80. Cycle Robustness & Sonarr Season Dedup | 5/5 | Complete (scheduled-cycle check passed 2026-10-21: 24 consecutive 180-min cycles, 0 failed, no duplicate season dispatch) | 2026-10-18 |
| 81. Correct Sonarr Grab Attribution + v5 Compatibility | 14/14 | Complete (multi-season pack and alternate series order unverified-live under D-12) | 2026-10-21 |
| 82. CI Tests What We Ship | 9/9 | Complete | 2026-10-22 |
| 83. Paired BM + Codex Review & Risk-Based Depth | 10/10 | Complete | 2026-10-23 |
| 84. Codex Plan-Checker Investigation | 6/7 (84-06 not performed) | Complete (comparison invalid: post-review input; adoption not recommended, owner override to adopt; activation pending as quick task) | 2026-10-26 |
| 85. Follow-on CI Improvements & Acceptance Usability | 19/19 | Complete (merged PR #36; Codex incomplete for size, owner-approved vibe-check fallback; UAT P5 at next release) | 2026-10-28 |
| 85.1. Isolated Codex Review for Untrusted PRs (INSERTED) | 10/10 | Complete as an owner exception (PR #48; live run on PR #52 INCOMPLETE: default Codex model is code-mode-only; vibe-check fallback kept) | 2026-10-30 |
| 86. Pilot & Reference Record | 10/10 | Complete (merged PR #59; PILOT-01..04 satisfied; routine vibe-check retired in favor of a high-risk-only trigger, FUT-03 not chosen) | 2026-11-14 |
| 87. Settings & State-File Safety | 3/3 | Complete (merged PR #62) | 2026-11-16 |
| 88. Bounded Upgrade Backups & Telemetry Regression | 2/2 | Complete (merged PR #63) | 2026-11-17 |
| 89. Startup & Shutdown Resource Cleanup | 2/2 | Complete (merged PR #64) | 2026-11-19 |
| 90. Removed-Instance Pending-Search Lifecycle | 8/8 | Complete (merged PR #65; UAT fix F2 merged PR #67) | 2026-11-30 |
| 91. Search-Command Delivery Confidence | 7/7 | Complete (merged PR #68) | 2026-12-01 |
| 92. Built-Image Recovery Demonstration | 4/4 | Complete (merged PR #69; image-smoke F/G green on main) | 2026-12-01 |
| 93. Password Hashing Off the Event Loop | 5/5 | Executed; PR #72 open for review (merge held for Phase 94) | - |
| 94. Auth-Boundary Review, Reproduce Then Fix | 12/12 | Executed and reviewed; PR #75 open, in review (CI evidence pending; merge held behind #72) | - |
| 95. Compatibility Verification | 8/18 | In progress (18 plans; 95-01 to 95-08 executed; M20 fix plans 95-15 to 95-18 run next, then the 95-09 gate; execution stops at the pre-merge boundary after 95-12) | - |

## Next milestone: UI Redesign

**Goal:** Make every screen answer "is it working, and what's next?" at a glance. Do this by removing repeated and unexplained labels, making status and actions clearer, and making the app usable at phone width. Keep the current dark look, the htmx + Tailwind v4 stack and all existing behavior.

**Design reference:** [mockups in docs/design/ui-redesign](../docs/design/ui-redesign/README.md): a PNG and static HTML for each screen, listed by artboard name below. Editable source: the [Triggarr Redesign canvas](https://claude.ai/artifact/RWWVHSdV2TL51oU1EpwL8C) (claude.ai, private to the owner). Numbers are live values from 2026-10-21. `[N]` and `[YOUR VALUE]` mark values that weren't captured, and the "[Example title]" rows only show what the outcome tags look like.

- [ ] **Header and navigation:** Show the wordmark in full, with no version badge on top of it. Merge "v2.11.0" and "v2.11.1 available" into one update pill. Replace "Connection Stable" with "2 of 2 apps connected" and remove the duplicate connected/disconnected/pending row. Move Logout out of the page nav into a labelled icon button. Files: [base.html](../triggarr/templates/base.html), [connection_pill.html](../triggarr/templates/partials/connection_pill.html), [health_summary.html](../triggarr/templates/partials/health_summary.html). Artboard: [Dashboard](../docs/design/ui-redesign/desktop-dashboard.png). Done when: the header fits at 390 px and 1280 px with nothing overlapping, and connection status appears only once.
- [ ] **Dashboard stats and notices:** Replace the four "includes historical estimates" captions with one asterisk and one footnote. Hide Lidarr in the grab-rate breakdown when no Lidarr instance is configured. Remove the empty "Last sync" label, or give it a value. Show the attribution-correction text as a dismissible notice. Keep the Phase 81 disclosure meaning intact. Files: [stats_row.html](../triggarr/templates/partials/stats_row.html), [migration_banner.html](../triggarr/templates/partials/migration_banner.html), [dashboard.html](../triggarr/templates/dashboard.html). Done when: no label renders without a value, the disclosure is still visible until dismissed, and the existing stats tests pass.
- [ ] **Instance cards:** Show the last-run time once, in one line with the result and the next run. Show each queue as a progress bar with a plain label such as "Pass 19 · 68 of 112 eligible searched". Make "Search now" the primary button and "Refresh counts" secondary. Before relabelling, confirm in code what the second number means ("112" against a total of 729) and word the label to match. Files: [app_card.html](../triggarr/templates/partials/app_card.html), [cycle_grade.html](../triggarr/templates/partials/cycle_grade.html). Done when: the labels are confirmed against the code, and cycle grades and failure-reason expanders behave as before (see the "Card reasons label" item in [maintenance](backlog/MAINTENANCE.md)).
- [ ] **History list:** Add outcome tiles with counts that also work as filters. Give filter chips a visible selected state, add "Clear all", group rows by day, and add a date filter. Shorten "Legacy — tracking discontinued" to "Legacy" with a tooltip, and show Grabbed in green as the success tag. Files: [history.html](../triggarr/templates/history.html), [history_results.html](../triggarr/templates/partials/history_results.html), [routes.py `history_page` / `partial_history_results`](../triggarr/web/routes.py). Artboards: [History](../docs/design/ui-redesign/desktop-history.png), [History, phone](../docs/design/ui-redesign/phone-history.png). Done when: existing filter URLs and query parameters keep working, and the counts match the filtered results.
- [ ] **Consistent timestamps:** History showed 17:52 for a cycle that the log viewer showed at 13:52 (2026-10-21). That suggests History displays UTC and the log viewer local time. Confirm in [routes.py](../triggarr/web/routes.py) (timestamp formatting around lines 126 and 163), then pick one timezone for display and label it. If confirmed, this is a user-facing bug: consider moving it into [maintenance](backlog/MAINTENANCE.md) rather than waiting for this milestone. Done when: a regression test pins the display timezone, and the dashboard, History and logs agree.
- [ ] **Settings sections and one save:** Give Settings a section sidebar: General, Security, then Radarr, Sonarr and Lidarr under "Apps". Lidarr shows "Set up" when it has no instance. Show help text beside each field, and fold rarely used settings (request timeout, page size, max consecutive failures, shutdown drain timeout) under "Advanced". Replace the separate Save and "Save Settings" buttons with one save bar that appears on change (unsaved count, Discard, Save). Password change keeps its own action. Instance pages get instance tabs, a "Test connection" button that doesn't save, and Remove moved into a separate red-outlined box with a confirmation step. Files: [settings.html](../triggarr/templates/settings.html), [security_password.html](../triggarr/templates/partials/security_password.html), [security_apikey.html](../triggarr/templates/partials/security_apikey.html). Artboards: [Settings › General](../docs/design/ui-redesign/desktop-settings-general.png), [Settings › Security](../docs/design/ui-redesign/desktop-settings-security.png), [Settings › Radarr instance](../docs/design/ui-redesign/desktop-settings-radarr-instance.png). Done when: config is still validated before every write (atomic writes, TOML comments preserved), no API key appears in HTML, and an existing endpoint backs "Test connection" (or one is added under the SecretStr rules in CLAUDE.md).
- [ ] **Phone layout:** Add a slim top bar and a Dashboard / History / Settings bar at the bottom. Stats go into a 2×2 grid, instance cards stack with full-width action buttons, History rows become two-line cards with sideways-scrolling filters and "Load 50 more", and Settings shows grouped fields with the save bar fixed to the bottom. Artboards: [Dashboard, phone](../docs/design/ui-redesign/phone-dashboard.png), [History, phone](../docs/design/ui-redesign/phone-history.png), [Settings, phone](../docs/design/ui-redesign/phone-settings-general.png). Done when: no screen scrolls sideways at 390 px, and every touch target is at least 44 px.
- [ ] **Login page polish:** Use a darker green for the button and focus ring so the white text reads more easily. Use a real wordmark instead of small green text. Raise the contrast of "Forgot password?". File: [login.html](../triggarr/templates/login.html) (plus [setup.html](../triggarr/templates/setup.html) and [reset.html](../triggarr/templates/reset.html) for consistency). Done when: login, setup and reset still pass their existing tests and browser checks.
- [ ] **Accessibility and screenshots:** Body text and the small grey labels reach a 4.5:1 contrast ratio. Controls are real buttons and links with visible focus, and icon-only buttons have labels. Update [docs/screenshots](../docs/screenshots/) and the README images, and close the README-screenshot task in [TODO.md](../TODO.md). Done when: a contrast check of the new palette is recorded and the screenshots match the shipped UI.

**Done when:** every item above is complete with its own check. The full suite and ruff pass. A browser walkthrough at 1280 px and 390 px is recorded against the design canvas, and any intentional differences from the mockups are written down. Behavior, config format and API responses are unchanged, except for the timestamp fix if item 5 confirms it.

**Sequence:** follows v2.15 Authentication Safety & Responsiveness unless the owner reorders it. Release version and phase numbers are assigned during milestone planning. This entry starts no implementation and doesn't change v2.12 scope.

## Backlog

### Phase 999.14: Deferred: Migrate the Sonarr client to the v5 API before v3 is retired (BACKLOG)

**Goal:** Keep Sonarr support working when Sonarr removes its `/api/v3` routes. Triggarr calls `/api/v3` with API-key auth today; Sonarr v5 still serves v3, and Phase 81 deliberately kept those routes (no blanket v5 migration in v2.12).
**Scope when promoted:** track Sonarr's v3 deprecation/removal timeline; migrate the existing flows (system status, tags, missing/cutoff pagination, series counts, SeasonSearch, grab-history tracking with episode identity — v5 uses `includeSubresources` instead of `includeSeries`/`includeEpisode`), select routes from the detected version, keep v4 support while needed, and re-run the live v4/v5 matrix. Background: Phase 81 research (v5 OpenAPI differences).
**Requirements:** TBD
**Plans:** 0 plans

Plans:

- [ ] TBD (promote with /bm:review-backlog when ready)

## Planning boundaries and maintenance

Keep the existing single-process architecture, SQLite and the current product scope. Finish v2.12 and its outstanding verification before starting these milestones. Routine maintenance and change-time safeguards live in [maintenance](backlog/MAINTENANCE.md), including the separately approved-after-v2.12 workflow discussion.

[Earlier backlog and closed decisions](backlog/archive/2026-10-18/README.md) are preserved outside this active work list.
