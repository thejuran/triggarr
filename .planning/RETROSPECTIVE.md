# Project Retrospective

*A living document updated after each milestone. Lessons feed forward into future planning.*

## Milestone: v2.0 — Closed-Loop Tracking

**Shipped:** 2026-03-09
**Phases:** 8 | **Plans:** 18

### What Was Built
- Closed-loop download tracking pipeline (history polling, correlation, outcome state machine)
- Dashboard stats cards with effectiveness rates, lifetime counters, time-to-grab metric
- Production hardening suite (rate limiting, health check, graceful shutdown, CSRF)
- Deep code review with 20 security and quality fixes
- Full project rename from Fetcharr to Triggarr

### What Worked
- Phase dependency graph allowed parallel execution of Phase 18 and 19
- Deep review as dedicated phases (20.1, 20.2) caught real bugs before shipping
- Decimal phase numbering (20.1, 20.2) cleanly inserted review work without renumbering
- Zero new PyPI dependencies for the entire milestone — existing stack + stdlib sufficient
- Verification reports caught ruff violations and edge cases that tests alone missed

### What Was Inefficient
- Some phases (19, 20) had plans created on-the-fly without formal PLAN.md files, making verification harder to trace
- test_search.py test failures from Phase 20.1 sanitization change were deferred across 3 subsequent phases instead of being fixed immediately
- Rename phase (22) required touching 55+ files — could have been done earlier to avoid accumulating "fetcharr" references

### Patterns Established
- Deep code review as a dedicated phase pair (security + quality) before shipping
- Double-checked locking pattern for rate limiting in async contexts
- frozenset allowlists for dynamic SQL column references
- Type-based exception sanitization (_sanitize_exc) to avoid information leakage

### Key Lessons
1. Fix test failures immediately when behavior changes — deferring creates compounding context cost across phases
2. Project renames are easier when done early (fewer files to update) or as a dedicated final phase with no other work mixed in
3. Deep review as a formal phase catches real bugs — the 20 fixes weren't cosmetic

### Cost Observations
- Model mix: ~70% sonnet (execution), ~30% opus (planning, verification, audit)
- Notable: 18 plans across 8 phases in 12 days; deep review phases were the slowest due to investigation time

---

## Milestone: v2.1 — Harden & Fix

**Shipped:** 2026-03-09
**Phases:** 2 | **Plans:** 2

### What Was Built
- Configurable config directory via TRIGGARR_CONFIG_DIR env var
- ROOT_PATH support for reverse proxy deployments
- Config path validation (reject relative/traversal paths)
- Temp file cleanup on os.replace failure

### What Worked
- Small, focused milestone (2 phases) shipped quickly
- Each fix was self-contained with targeted tests

### What Was Inefficient
- Nothing notable — milestone was appropriately scoped

### Patterns Established
- `get_config_dir()` function for testable env var reading
- `request.url_for` everywhere for root_path consistency

### Key Lessons
1. Deployment hardening works best as a focused milestone after initial shipping reveals real-world issues
2. Small milestones (2-3 phases) are efficient for targeted fixes

### Cost Observations
- Model mix: ~80% sonnet, ~20% opus
- Notable: 2 plans in 1 day — minimal overhead

---

## Milestone: v2.2 — Skip Unreleased Media

**Shipped:** 2026-03-09
**Phases:** 4 | **Plans:** 5

### What Was Built
- `skip_unreleased` config field with filter_unreleased_movies() pure function
- Settings UI checkbox with conditional engine pipeline wiring
- Dashboard eligible/total display with amber skip badge
- Code review fixes: badge math, template wrapping, print→loguru, Callable annotation

### What Worked
- TDD approach (RED/GREEN commits) produced clean, testable code from the start
- Phase dependency chain (25→26→27→28) ensured each layer was solid before building on it
- Code review as a dedicated Phase 28 caught the badge math bug before shipping
- Nyquist validation filled retroactively — all 4 phases had tests already, just needed VALIDATION.md updates

### What Was Inefficient
- Phase 27 SUMMARY.md didn't record requirements-completed frontmatter (DASH-01, DASH-02) — caught during audit
- Phase 28 was added mid-milestone for code review findings — could have been caught by running /deep-review earlier

### Patterns Established
- `missing_monitored` intermediate count for accurate badge math (monitored vs raw total)
- Conditional pipeline filter gated by config field: `if settings.general.flag: list = filter(list)`
- Boolean checkbox pattern: `form.get('field') == 'on'` for HTML checkboxes

### Key Lessons
1. Always populate requirements-completed in SUMMARY frontmatter — audit cross-reference depends on it
2. Running deep review mid-milestone (not just at the end) catches bugs earlier and scopes fix phases tighter
3. Pure functions (filter_unreleased_movies) are easy to test and verify — keep pipeline steps pure

### Cost Observations
- Model mix: ~75% sonnet (execution, validation), ~25% opus (audit, completion)
- Notable: 5 plans in 1 day; the entire feature was self-contained and well-defined

---

## Milestone: v2.3 — Multi-Instance & Tag Filtering

**Shipped:** 2026-03-14
**Phases:** 12 | **Plans:** 15

### What Was Built
- Multi-instance support: named Radarr/Sonarr instances with independent config, state, scheduling
- Per-instance tag-based search filtering (missing and cutoff queues)
- Auto-migration from v2.2 flat config to v2.3 nested TOML format
- Instance management UI (add/edit/remove/enable/disable) with tag autocomplete
- Dashboard enhancements: health summary card, tag warning badges, instance stats filter
- GitHub release update notification in nav bar
- Dismissible migration banner for upgrade awareness
- Deep review fixes: XSS, CSRF, version parsing, input validation hardening
- 466 tests (up from 302), 15,079 LOC (up from 8,964)

### What Worked
- Milestone audit after initial phases (33-39) caught 7 requirement gaps early — led to phases 40-44
- Deep review as final phase caught 8 real issues before release
- TDD approach in most plans caught regressions immediately
- Context discussion workflow (discuss-phase) captured user decisions that guided planning accurately
- Gap-closure phases (40-44) cleanly addressed audit findings without scope creep

### What Was Inefficient
- Phases 37-39 were executed as GSD slices outside the planning system, requiring gap-closure phases to finish incomplete work
- Some plans had to be revised due to planner not reading existing code patterns carefully enough
- The _update_info module-level mutable dict pattern (scheduler → routes) inverts the layer dependency — deferred to next milestone

### Patterns Established
- Milestone audit → gap-closure phases as a formal quality gate
- Deep review findings → dedicated bug-fix phase with exact patches
- Instance filter dropdown with `hx-include` for htmx poll persistence
- `HX-Request` header check as CSRF mitigation for htmx DELETE endpoints

### Key Lessons
1. Audit before completing milestone — found 7 gaps that would have shipped incomplete
2. Gap-closure phases are quick when the audit precisely identifies what's missing
3. Module-level mutable state shared between modules is a code smell — use `app.state` instead
4. Pre-release version strings need robust parsing (regex fallback, not just int())
5. Always clear derived state (tag_warnings) on early-return error paths

### Cost Observations
- Model mix: ~60% opus (execution), ~30% sonnet (verification, checking), ~10% haiku (exploration)
- Sessions: ~5 sessions across 5 days
- Notable: 12 phases in 5 days; audit-driven gap closure was efficient

---

## Milestone: v2.4 — Community Polish & Test Hardening

**Shipped:** 2026-04-09
**Phases:** 3 | **Plans:** 6

### What Was Built
- Community health files: CONTRIBUTING.md, SECURITY.md (7-mechanism model summary), MIT LICENSE
- GitHub templates: bug report + feature request YAML forms, PR template, issue config with Discussions link
- Repo metadata: 7 GitHub topics, Discussions enabled
- 45 new unhappy-path tests: connection failures, bad API responses, corrupt state/config, search edge cases
- Test count: 466 → 606 (+140 tests)

### What Worked
- Milestone audit passed clean (26/26 requirements, 4/4 flows) — no gap-closure phases needed
- Test hardening phases (46, 47) were highly parallelizable since they depended on Phase 45 but not each other
- Research phase for test hardening identified exact gaps in existing coverage, avoiding duplicate tests
- Community health files were straightforward — clear requirements, no ambiguity

### What Was Inefficient
- Phase 47 ROADMAP.md still showed `[ ]` instead of `[x]` after execution — roadmap_complete wasn't updated
- Phase 46 VALIDATION.md not updated to nyquist_compliant after execution
- Summary one-liner extraction failed for all 6 summaries — gsd-tools summary-extract didn't parse these SUMMARY formats

### Patterns Established
- Test-only milestones are efficient — no source code changes means no risk of regressions
- Community health files as a dedicated phase with requirement-per-file granularity
- Unhappy-path test organization: one plan per failure domain (connection, API, state, search)

### Key Lessons
1. Test-only milestones can ship quickly — 6 plans in one session when no source code changes are needed
2. Community health files benefit from YAML form templates over markdown templates — structured input, better UX
3. Summary one-liner extraction depends on consistent SUMMARY.md format — current format diversity breaks the tool

### Cost Observations
- Model mix: ~60% opus (execution), ~40% sonnet (planning, verification)
- Sessions: 1 session
- Notable: Entire milestone completed in a single session — test-only work is fast

---

## Milestone: v2.5 — Dashboard UI Refresh

**Shipped:** 2026-04-13
**Phases:** 6 | **Plans:** 15

### What Was Built
- Design-system foundations: focus-visible rings, reduced-motion, Geist Mono, elevation tokens
- Sticky nav with active-tab underline and pulsing update dot
- Compact health strip + hero Grab Rate card with per-app bars
- Redesigned app cards with connection pills, danger stripes, hover elevation, 3-col grid
- Terminal-style application log with TAILING indicator and expandable bottom pane
- Sticky Recent Activity rail with timeline, outcome pills, LIVE indicator

### What Worked
- AIDesigner HTML artifacts as design spec worked well for pixel-exact implementation
- 6 phases shipped in 4 days with minimal rework
- Deep code review caught 26 real issues across 3 rounds

### What Was Inefficient
- Summary one-liner extraction still failing due to format inconsistency across summaries

### Patterns Established
- AIDesigner HTML artifacts as hard design spec for UI phases
- Vanilla JS for interactive components (no framework dependency)
- Conditional stat tiles (only show when respective app is enabled)

### Key Lessons
1. AIDesigner + GSD workflow: generate HTML artifacts first, use as binding spec for implementation
2. Vanilla JS interactive components avoid framework dependency for a server-rendered htmx app
3. Deep review across 3 rounds catches progressively deeper issues

### Cost Observations
- Model mix: ~50% opus (planning, review), ~50% sonnet (execution)
- Sessions: ~3 sessions across 4 days

---

## Milestone: v2.6 — Built-In Authentication

**Shipped:** 2026-04-15
**Phases:** 6 | **Plans:** 16

### What Was Built
- Deny-all auth middleware with Forms/Basic/External/Disabled modes
- First-run setup flow with credential creation and auto-generated API key
- Forms login with signed session cookies (30-day expiry) and ?next= redirect
- Settings security section with password change, auth mode switching, API key management
- 109 auth-specific tests (805 total) covering all middleware paths and edge cases
- Security hardening: login rate limiter, CSP headers, SSRF IPv6 hardening, log sanitization

### What Worked
- TDD approach in every phase caught integration bugs early (e.g., itsdangerous 2.x mock target)
- Shield security scan as input to Phase 59 provided structured, actionable findings
- Code review → fix cycles (multiple rounds in Phase 59) drove quality up significantly
- Design spec upfront (`built-in-auth-design.md`) prevented scope creep across 6 phases
- bcrypt + itsdangerous: lightweight deps that handle auth correctly without over-engineering

### What Was Inefficient
- SUMMARY.md requirements_completed frontmatter was only populated in 1 of 16 summaries — audit had to rely on VERIFICATION.md cross-reference
- Phase 59 was added mid-milestone after Shield scan — correct decision, but broke the original 54-58 scope
- Visual verification (UI-01/UI-02/UI-03) couldn't be automated — 3 requirements left as human_needed
- Nyquist VALIDATION.md files for phases 54-56 were generated during planning but never updated during execution

### Patterns Established
- Shield security scan → dedicated hardening phase as a quality gate before milestone close
- In-memory rate limiter with LRU eviction for single-user homelab tools
- API key as boolean in template context (never raw key) to prevent accidental exposure
- `_sync_auth_state` pattern: centralized auth state refresh called from all config-mutating endpoints

### Key Lessons
1. Shield scan before milestone close finds real vulnerabilities — Phase 59's 11 findings were all actionable
2. In-memory rate limiters need eviction caps — unbounded dicts are a DoS vector
3. Always populate SUMMARY.md requirements_completed — audit 3-source cross-reference breaks without it
4. Visual verification requirements should be flagged early as human-only — automated verification can't assess pixel fidelity
5. Security-hardening phases are efficient when findings are structured (SHIELD-001 through SHIELD-011 format)

### Cost Observations
- Model mix: ~40% opus (planning, verification, audit), ~60% sonnet (execution, code review)
- Sessions: ~4 sessions across 2 days
- Notable: 16 plans in 2 days; TDD approach kept rework minimal despite complex auth logic

---

## Milestone: v2.7 — Dashboard Scale Refresh

**Shipped:** 2026-04-18
**Phases:** 4 | **Plans:** 8

### What Was Built
- Phosphor Icons vendored locally (regular weight, ~144KB woff2, no CDN) with 4 new Tailwind color tokens for app-type identity
- Spacious three-zone `py-4` header with icon-paired `text-[15px]` nav, pipe-separated logout, and htmx-polled Connection Stable pill
- Stat cards scaled to `text-[32px]` hero numbers with Phosphor icons per card and three horizontal per-app mini bars on Grab Rate
- App cards redesigned with colored left borders per app type (orange/blue/green/red), recessed Missing/Cutoff sub-cards, app-colored Search Now hover
- Card-based activity rail with speech bubble pointers, double-circle timeline dots, position-based opacity fading
- Refined log viewer with Phosphor controls, "System Logs" title, font-mono TAILING badge, GRAB row highlighting, font-mono level filter
- Cleaned SVG favicon master + regenerated raster bundle (16/32/180/192/512) closing Mar 11 white-dot aliasing artifact, plus 24×24 in-header app icon

### What Worked
- AIDesigner HTML artifact reused from v2.5/v2.6 as binding spec — zero design drift across 4 phases
- UI-SPEC + VERIFICATION + HUMAN-UAT triad kept structural correctness (class/markup assertions) separate from visual fidelity (live browser) — let the 38 stat/app card tests and 38 rail/log tests run headless while the visual match was confirmed once at milestone close
- Mid-milestone gap-closure (Phase 63 for HDR-06) kept the original phase plans clean — deferral in P60 D-05 was documented, tracked, and resolved in a dedicated phase rather than padding P60 with scope creep
- Live gsd-browser UAT against the dev image with real Radarr (15 missing / 182 cutoff) + Sonarr (630 missing / 4413 cutoff) data confirmed both structural and proportional behavior in a single screenshot
- Milestone audit caught stale `output.css` (missing P62 `--font-mono` alias) and stale Nyquist classification on VALIDATION.md drafts — recompile + audit-refresh resolved both during preflight, no code fixes needed

### What Was Inefficient
- VALIDATION.md files written at plan time classified every requirement as "visual / Browser check" even though the phases subsequently shipped real pytest assertions — had to be refreshed at milestone close to flip `nyquist_compliant: false` → `true`. Lesson: VALIDATION.md must be re-touched during phase verification, not just at plan creation
- Debug sessions from v2.0 and the HTML form `min="1"` bug had been fixed in code weeks before but never administratively closed — surfaced only during milestone-close `audit-open`. Could have been swept during phase-close routines instead of at milestone-close
- `61-HUMAN-UAT.md` was expected to be cleared during Phase 61 but instead carried to milestone-close, forcing a dev-image push for verification
- `pyproject.toml` + `triggarr/__init__.py` version string still showed `2.7.0` from the April 7 Lidarr tag even though this milestone is the actual "v2.7 Dashboard Scale Refresh" — version string drift from the tag namespace required bumping to `v2.7.1` at release time

### Patterns Established
- CSS `--font-mono` alias pattern — enables `font-mono` utility to map to Geist Mono without restructuring the Tailwind v4 theme, while preserving `font-geist-mono` for the version badge. Clean compatibility layer for mixing typography aliases.
- Gap-closure phase pattern — when a phase must defer one requirement (asset quality, external dependency, tool limitation), spawn a dedicated single-plan gap-closure phase rather than letting the parent phase linger open. Keeps both phases' scope crisp.
- SVG-primary favicon + rasters-as-fallback — modern browsers pick the crisp SVG; legacy fall through to PNG/ICO. Same `url_for('static', path='favicon.svg')` also feeds the in-header `<img>`, giving root-path/reverse-proxy safety without duplicating asset refs.
- Three-zone absolute-centered header layout — `w-64 shrink-0` left/right zones + `absolute left-1/2 -translate-x-1/2` center nav gives precise alignment without flexbox justify hacks. Zones provide deterministic space for favicon/version badge + connection pill.
- Nested `gap-2` sub-flex inside outer `gap-3` flex — lets you add a new icon beside existing text without disturbing the outer spacing invariant (D-08: version badge stays at same position after favicon adds).

### Key Lessons
1. VALIDATION.md drafts must be refreshed during phase verification — classifying requirements as "visual only" upfront lies about the eventual test coverage and creates false-negative Nyquist gaps at milestone audit
2. Gap-closure phases beat phase-scope-creep — when execution encounters an unresolvable obstacle mid-phase, defer with explicit documentation and close in a dedicated phase. Phase 63 (1 plan, 1 day) was cheaper than bloating Phase 60
3. Milestone-close `audit-open` is the last line of defense against stale debug sessions and un-updated status files — fixes that shipped weeks ago can silently stay "open" because nobody ran the sweep. Worth running at every phase close, not just milestone close
4. HUMAN-UAT should happen at phase close against the current dev image, not stockpiled for milestone close — a single UAT-blocked phase forces a whole-milestone-ship-to-unblock cycle
5. Tag namespace discipline — `pyproject.toml` version string should track the actual milestone-in-progress, not the last released tag. Stale version = stale nav-bar version badge = stale UAT evidence
6. Live-data UAT (real Radarr + Sonarr) catches proportional rendering in a way fixture data can't — the `style="width: 16%"` inline Jinja2 math was verified at a non-zero value exercising the clamp expression

### Cost Observations
- Model mix: ~40% opus (milestone audit, verification, planning), ~60% sonnet (execution, code review, UAT)
- Sessions: ~3 sessions across 3 days
- Notable: 8 plans across 4 phases in 2 execution days + 1 audit/ship day; deep-review hardening on Phase 63 tightened regex assertions before ship

---

## Milestone: v2.10 — Recovery, Counts & Config Parity

**Shipped:** 2026-06-04 (released as v2.10.0; tag held locally pending manual push)
**Phases:** 4 (72-75) | **Plans:** 11

### What Was Built
- Track A — self-service HTTP password recovery (single-use 15-min token to log + 0600 file, never in any response; session rotation + auto-login; rate-limited; tight `/reset` auth exemption).
- Track B — per-card "Refresh counts" + `POST /api/refresh-counts` updating counts/health without a search wave or cursor advance (shared helper extracted, behavior-preserving).
- Track C — `shutdown_drain_timeout` config field + settings input (`>=1.0`, finite-only) with env-override precedence read at shutdown time; DOCS-01 deferred-record correction.

### What Worked
- The adversarial-review gate earned its keep on Phase 75: codex caught two real planning defects before any code was written — a self-contradicting test (forcing `shutdown_drain_timeout=0.1` against a `ge=1.0` field) and a non-finite-value gap (`nan`/`inf` surviving the clamp into `asyncio.timeout`). Both were fixed in plan rewrites, not in post-hoc debugging.
- Build-verify-before-review (py_compile + ruff + full suite green) let the deep-review reviewers self-filter speculative "this won't compile" findings — the review came back clean with the one medium being a verified false positive.
- The milestone-end NAS walkthrough closed Phase 73's `human_needed` visual-verification gap exactly as the deferred 73-HUMAN-UAT intended — the artifact was designed to be resolved by this walkthrough, and it was.

### What Was Inefficient
- Stale bookkeeping accumulated: Phase 74 shipped in a prior session without a VERIFICATION.md (verifier step skipped); RCOV/CFG requirement checkboxes stayed `[ ]`/Pending despite being shipped. The milestone audit had to reconcile all three before it could pass. Lesson: run the verifier at phase close, every phase, even for phases executed outside the orchestrator.
- The decision-coverage gate fired a false negative because the plan cited decision IDs as `D-01` (no colon) in body text rather than `D-01:` in `must_haves.truths` — a token-format mismatch, not a real coverage gap. And a planner edit silently dropped the `</decisions>` closing tag, making the gate read 0 decisions (a vacuous pass). Both needed manual reconciliation.

### Patterns Established
- For a release deploy where CI builds the image on push (not local), push `main` first to publish the rolling `:main` tag (via the CI→release `workflow_run` chain), pull on the NAS, then hold the version tag for the explicit release cut. Decouples "deploy for walkthrough" from "cut the public release."
- A dedicated `safe_float` (not reusing `safe_int`) for a float config knob, with a `math.isfinite` guard placed after coercion and before the clamp — because `max(nan, 1.0)`/`max(inf, 1.0)` do not neutralize non-finite values.

### Key Lessons
1. Adversarial plan review pays for itself when the defect is a logical contradiction the plan-checker's structural validation can't see (a forbidden test value, a non-finite edge case).
2. Reconcile requirement checkboxes + VERIFICATION.md at phase close, not at milestone audit — stale bookkeeping is cheap to prevent and expensive to untangle later.
3. A "version badge shows the old version" observation at walkthrough time is expected, not a bug — the bump happens at the release tag, after the walkthrough.

### Cost Observations
- Model mix: ~50% opus (orchestration, planning, deep-review architecture, verification, audit), ~50% sonnet (execution, the bug/security/impact/compliance/python review agents, integration check).
- Sessions: 1 long orchestrated session (discuss→plan→adversarial→execute→review per phase, then milestone-end deploy/walkthrough/audit/complete).
- Notable: 2 adversarial rewrites on Phase 75 before codex approved; 6-agent parallel deep-review fan-out; live Playwright walkthrough resolved a deferred human-UAT.

---

## Milestone: v2.11 — Never-Searched-First Search Queue Priority

**Shipped:** 2026-06-04
**Phases:** 1 (Phase 76) | **Plans:** 3

### What Was Built
Replaced the blind integer-cursor search walk (`missing_cursor`/`cutoff_cursor` + `slice_batch`) with an ordered per-instance searched-log on `AppState` and a single pure `prioritize_batch()` dispatcher shared across all three apps: never-searched-first in fetch order, top-up oldest-searched-first, mark-on-attempt, reset-per-pass, prune-to-eligible, commit-at-cycle-end. `_merge_defaults` strips legacy cursor keys on load (no migration step); count-only refresh stays queue-independent.

### What Worked
- A brainstorming spec that resolved every technical decision against the live codebase (10 locked decisions) made discuss/plan fast and gave codex + the review agents a tight, unambiguous target.
- The TDD-first Plan 01 (RED unit matrix + cold-start oracle before any caller depended on `prioritize_batch`) locked the behavior-preservation guarantee early; the oracle-before-`slice_batch`-removal sequencing held across all three waves.
- Codex adversarial review at the **plan** stage caught two genuine design blockers (stale-key persistence — the merge preserves unknown keys, so the "overwritten on next save" assumption was false; and a broken per-plan runtime checkpoint) plus two mediums BEFORE any code was written — far cheaper than catching them in execution or review.
- The deep-review impact + architecture agents caught a real cross-file regression that compile + the full test suite + build-verify all missed: the cursor removal left the dashboard read-side half-migrated (`routes.py`/`app_card.html` still read the deleted keys → "0 of N" frozen). `.get(default)` never raises, so only a diff-aware reviewer reasoning about blast radius found it.
- Live NAS walkthrough confirmed the fix end-to-end (the dashboard numerator climbed in real time as scheduled cycles searched) and exercised the Sonarr composite-key path on real season-level searches.

### What Was Inefficient
- The codex adversarial loop ran **10 rounds** — but only round 1 found design blockers; rounds 2–10 were a long tail of propagating the *same two corrected facts* (strip-on-load; the `bool(batch)` pass guard) through every supporting doc (PATTERNS → RESEARCH → VALIDATION → ROADMAP → PROJECT → the design spec), one file per round. The plans the executor actually used were correct after round 1's fix; the tail was doc-consistency whack-a-mole. A single "propagate this correction across the whole read_first corpus" sweep up front would have collapsed rounds 2–10 into one.
- The walkthrough harness couldn't drive the polled app-card buttons (live htmx re-render races the snapshot→click two-step), so "Search Now" / "Refresh counts" were verified via the identical scheduled-cycle code path + static-page observation rather than direct clicks.

### Patterns Established
- **Diff-aware review catches what compile + tests can't.** A field removal that silently breaks an unchanged consumer via `.get(removed_key, default)` is invisible to the compiler, the test suite, and an import-graph build-verify — but obvious to an impact agent reasoning about blast radius. Keep the impact/architecture agents in the deep-review fan-out even for "internal refactor" phases.
- **Propagate a corrected fact corpus-wide in one pass.** When adversarial review overturns an assumption, grep the entire read_first corpus (plans + all phase docs + the upstream spec + PROJECT/ROADMAP) for every echo and fix them together, rather than letting each subsequent round surface one more stale copy.

### Key Lessons
- A great design spec front-loads quality but can still carry a wrong assumption (here, "leftover cursor keys are overwritten on next save"); adversarial review at the plan stage is where that gets caught cheaply.
- "Internal refactor, low risk" is exactly when to keep the cross-file impact analysis on — the riskiest bug this milestone was a UI regression in a file the phase never touched.

### Cost Observations
- Model mix: ~45% opus (orchestration, planning, 10 codex adversarial rounds, deep-review architecture, verification, audit), ~55% sonnet (3 executor agents, the bug/security/impact/compliance/python review agents, integration check, triage).
- Sessions: 1 long orchestrated session (brainstorm → new-milestone → discuss/plan/adversarial/execute/deep-review for the single phase → deploy/walkthrough/audit/complete).
- Notable: 10-round adversarial loop (1 substantive round + 9 doc-propagation rounds — the inefficiency above); deep review found a regression the test suite missed; live walkthrough confirmed the fix with 0 bugs.

---

## Milestone: v2.12 — Search Correctness & Trustworthy Feedback

**Shipped:** 2026-10-21
**Phases:** 5 | **Plans:** 33

### What Was Built
- Log hygiene, honest cycle grades, tag-scope enforcement, malformed-record robustness, Sonarr season dedup.
- Correct Sonarr grab attribution with grab ownership, stable instance IDs, a one-time cutover and honest disclosure labels; Sonarr v5 support verified live.

### What Worked
- Test-first fixes on every review finding, including PR-time findings from Greptile, Codex and vibe-check, which kept regressions out.
- Codex as an adversarial lane caught real defects that the native agents missed (per-id budget starvation, held rows resolving 'grabbed' early).
- Zero-search, GET-only probes with in-process write guards made live sandbox verification safe and repeatable.
- Owner checkpoints between drafting, read-only preflight and mutation kept live work bounded.

### What Was Inefficient
- My first fix for the starvation bug introduced a new defect (held rows resolving 'grabbed'); it took another review round. Reason about terminal outcomes before declaring a held state safe.
- Planning files and logs carried private infrastructure details, which forced a full history scrub before the first public push.
- The release body was published from a reformatted changelog instead of the owner-approved text and had to be redone.
- v2.11.1's version drift went unnoticed until the v2.12 production walkthrough.

### Patterns Established
- Hand-edit STATE/ROADMAP; verify the Roadmaps page (it keys on words such as "await" and "complete").
- Record review-register dispositions for the exact head before every push.
- Show the exact release text to the owner before publishing.

### Key Lessons
- Never publish tracked planning text that names private hosts, usernames or credential locations.
- A docs-only head still needs a fresh Greptile pass and acceptance under the pilot.

## Milestone: v2.13 — CI & Review Workflow

**Shipped:** 2026-11-14
**Phases:** 6 | **Plans:** 65

### What Was Built
- CI that starts and exercises the exact image it publishes, browser regressions, release-version identity, one required gate that cannot be passed by a skipped job.
- Paired BM + Codex review with per-head evidence, risk-based depth, a content-based review classification, and an isolated path for bot/fork PRs.
- Dependency, image-scan, lint, coverage and permission hardening; a concurrency-safe acceptance register with a readiness check.
- A five-PR pilot, the owner's decision to keep vibe-check for high risk only, and an adoption guide.

### What Worked
- Proving each new gate with a deliberately broken case (broken entrypoint, lockfile mismatch, bad workflow expression) showed the gates fail when they should.
- Fixing the retirement bar for routine vibe-check before looking at pilot results kept the PILOT-03 decision honest.
- One PR per phase with local fix rounds and a single push kept review budgets and owner approvals low.
- Owner exceptions were written down with the unmet criterion named (Phase 85.1, Phase 82 waivers), so the audit could count them as waived, not passed.

### What Was Inefficient
- Review loops ran long: Phase 85 took twelve BM review iterations and Phase 86 several fix rounds; a stopping rule after round two came late.
- Codex could not complete on the two largest diffs (Phases 85 and 85.1) and needed the fallback; large phases should be reviewed in smaller checkpoints.
- Parallel-worktree execution produced merge commits that the trusted-origin check refused, forcing a by-PR-URL Codex run.
- Planning bookkeeping drifted: 20 requirements stayed "Pending" and three verification files stayed `human_needed` after their phases merged, and were only corrected at the milestone audit.
- CI on main broke for date-driven reasons (a new advisory, tests reading the real clock, base-image findings) and needed its own repair PR (#57).

### Patterns Established
- Executors and fixers commit directly on the phase branch; no worktree merges.
- Run the publication gate before committing Codex evidence and withhold raw transcripts.
- Vibe-check is required at high risk only and starts right after BM + Codex on the same commit, for trusted heads.
- Update REQUIREMENTS.md and verification status when a phase merges, not at milestone close.

### Key Lessons
- Tests that read the real clock or live advisory data will fail on a date nobody chose; pin them.
- A check that cannot run before merge (Phase 85.1's live run) needs an agreed outcome for "it ran and was incomplete" before the phase starts.

## Milestone: v2.14 — Reliability

**Shipped:** 2026-12-01 (milestone closed and merged to `main`; not a versioned release, latest tag still v2.12.1)
**Phases:** 6 (87-92) | **Plans:** 26

### What Was Built
- Instance removal saves settings before touching live state; a non-object state file resets to defaults and is set aside (Phase 87)
- Pre-upgrade backups capped at the original plus 3 retries; telemetry-variable startup regression test (Phase 88)
- Partial startup closes what it opened and stops the scheduler; one failed close no longer blocks the rest (Phase 89)
- Removed instances' pending searches end as "Instance removed" for Sonarr, Radarr and Lidarr, never credited to a reused name (Phase 90)
- Search commands that may have arrived are never resent and are tracked as "unconfirmed" (Phase 91)
- CI injects state-file corruption and repeated failed upgrades into the real built image and proves recovery (Phase 92)

### What Worked
- Build order from research (small isolated fixes first, cross-cutting smoke test last) held: no phase had to be reordered
- The Phase 90 production UAT walkthrough found a real defect tests missed (a stale Save Settings form could resurrect or delete instances); fixed and re-tested in production as PR #67
- Phase 92's "fails without the fix" requirement (SMOKE-03) made the built-image demonstrations meaningful rather than green-by-default
- The milestone audit's gaps_found run (17/24) kept the milestone open until Phases 91-92 actually merged, instead of closing on intent

### What Was Inefficient
- Planning records lagged merges again: the re-run audit's only debt in its first group was stale STATE/ROADMAP/REQUIREMENTS entries for already-merged phases (same lesson as v2.13)
- DELIV-04's counter rule was reworded twice on 2026-11-30 (D-18, then amended after the PR #68 BM review found two omitted cases), after implementation had started
- PR #69 needed several fix rounds on CI wait timing (step F) before the owner stopping rule closed it
- Phase 87's deep review found the phase itself had introduced a general-only Save Settings regression that the original test set did not cover

### Patterns Established
- Reorder, don't rebuild: write to disk, then swap live state (Phases 87, 89)
- Honest third outcome: when delivery is unknown, record "unconfirmed" rather than forcing success or failure, and document the residual limit
- Prove fixes on the built image with injected faults that fail when the fix is absent
- Owner stopping rule after fix round 2: only critical/warning findings are fixed, the rest go to backlog/MAINTENANCE.md

### Key Lessons
- Settle grading/counter rules with the owner before planning the phase that implements them; a mid-phase rewording costs a review round
- Walk new behavior through in production before closing a phase that changes settings routes; tests had not covered stale-form submissions
- Update STATE/ROADMAP/REQUIREMENTS in the same session as each merge, not at audit time
- SUMMARY frontmatter `requirements-completed` must be a plain list; inline `# backfilled` comments break `summary-extract`

### Cost Observations
- Model mix: not recorded
- Sessions: not recorded
- Notable: PRs #62-#69, 385 commits on `main` in 16 days; production tracked `:main`, so fixes reached users without a release

---

## Cross-Milestone Trends

### Process Evolution

| Milestone | Phases | Plans | Key Change |
|-----------|--------|-------|------------|
| v1.0 | 8 | 18 | Initial build, all phases sequential |
| v1.1 | 4 | 5 | Same-day ship, lightweight phases |
| v1.2 | 4 | 8 | Deep review convention established |
| v2.0 | 8 | 18 | Decimal phases for inserted work, formal deep review phases |
| v2.1 | 2 | 2 | Small focused milestone for deployment fixes |
| v2.2 | 4 | 5 | TDD approach, code review as dedicated phase |
| v2.3 | 12 | 15 | Milestone audit + gap-closure pattern, deep review as final phase |
| v2.4 | 3 | 6 | Test-only milestone, community health files, single-session ship |
| v2.5 | 6 | 15 | AIDesigner HTML artifacts as design spec, vanilla JS components |
| v2.6 | 6 | 16 | Shield scan → hardening phase, TDD auth, in-memory rate limiter |
| v2.7 | 4 | 8 | Mid-milestone gap-closure phase for deferred requirement, live-data UAT against dev image |
| v2.13 | 6 | 65 | Process milestone: paired BM + Codex review, one PR per phase, protected owner acceptance, vibe-check at high risk only (v2.8–v2.12 rows were not recorded) |
| v2.14 | 6 | 26 | Reliability fixes proven on the built image with injected faults; production UAT walkthrough per phase; owner stopping rule after fix round 2 |

### Cumulative Quality

| Milestone | Tests | LOC (Python) | Zero-Dep Additions |
|-----------|-------|-------------|-------------------|
| v1.0 | 115 | ~3,672 | 0 |
| v1.1 | 145 | ~4,100 | 0 |
| v1.2 | 174 | ~5,225 | 0 |
| v2.0 | 220+ | ~8,010 | 0 (entire milestone) |
| v2.1 | 270 | ~8,322 | 0 |
| v2.2 | 302 | ~8,964 | 0 |
| v2.3 | 466 | ~15,079 | 0 (pydantic-settings added for config, already in deps) |
| v2.4 | 606 | ~15,979 | 0 |
| v2.5 | 668 | ~17,361 | 0 |
| v2.6 | 805 | ~20,225 | 2 (bcrypt, itsdangerous — necessary for auth) |
| v2.7 | 857 | ~20,225 source (pure UI port; +5,792 template/CSS) | 0 (Phosphor Icons vendored as static assets, no PyPI dep) |
| v2.13 | 3282 Python + 613 review/CI script tests | not measured | 0 runtime (dev-only: pytest-cov, Playwright) |
| v2.14 | 4087 Python tests collected | not measured | 0 |

### Top Lessons (Verified Across Milestones)

1. Deep code review as a formal phase catches real bugs — validated in v1.2 (7 fixes), v2.0 (20 fixes), v2.2 (5 fixes), v2.5 (26 fixes)
2. Zero-dependency policy keeps the stack simple and Docker images small — v2.6 added 2 deps (bcrypt, itsdangerous) only because auth requires real crypto; v2.7 stayed at 0 by vendoring Phosphor Icons as static assets
3. Fix test breakage immediately — deferred test debt compounds across phases
4. Always populate requirements-completed in SUMMARY frontmatter — audit depends on it (v2.2, v2.6, v2.7 still partial)
5. Pure functions are easy to test and verify — keep pipeline steps pure (v2.2)
6. Shield security scan before milestone close finds real vulnerabilities — v2.6 hardening phase addressed all 11 findings
7. AIDesigner HTML artifacts as binding spec for UI phases prevents design drift (v2.5, v2.6, v2.7)
8. VALIDATION.md drafts must be refreshed post-execution (v2.7) — classifying requirements as "visual only" at plan time lies about eventual test coverage
9. Milestone-close `audit-open` catches stale debug/quick-task/UAT artifacts that never got administratively closed (v2.7)
10. Keep requirement checkboxes and verification status current when a phase merges; the v2.13 audit found 20 requirements still "Pending" after their phases shipped, and the v2.14 audit found the same for Phases 91-92
