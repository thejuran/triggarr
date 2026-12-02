# Phase 95: Compatibility Verification - Context

**Gathered:** 2026-12-02
**Status:** Ready for planning

<domain>
## Phase Boundary

Prove on the built image that every supported way of reaching and signing in to Triggarr still works after this milestone's changes (Phases 93 and 94), then check the owner's production deployment live after merge as one real-world sample.

- COMPAT-01: browser first-run setup, login, logout, password change and password reset on the built image, including a start from a settings file whose password hash predates v2.15.
- COMPAT-02: API-key requests without Origin/Referer succeed. Basic clients get 200 with valid credentials and 401 plus `WWW-Authenticate` with invalid ones. A scheduled cycle completes on time while a sign-in burst is in progress.
- COMPAT-03: a real-server matrix covering direct HTTP, nginx with and without Host rewriting, Traefik, Caddy, SWAG-style nginx and a sub-path deployment. For each, browser-style login, a state-changing request, the Secure cookie over HTTPS and the rate-limiter client address behave as documented. This matrix is the release guarantee for all users.
- COMPAT-04 (after merge): re-confirm how production is reached (D-04), then do a recorded live walkthrough.

This phase also settles the Phase 94 rows that were left for it: R3 (sub-path), R7 (Origin check behind a proxy) and R11 (the `/login/` slash redirect behind a Host-rewriting proxy). It also covers the D-06 browser-engine fallback if any engine lacked CI evidence.

</domain>

<decisions>
## Implementation Decisions

### Carried forward (already decided, not re-discussed)
- **Milestone D-04:** production is reached directly, not through a proxy. Re-confirm this read-only before choosing live checks (the `cloudflared` routes are managed remotely). If a proxy or tunnel to Triggarr now exists, choose the matching COMPAT-03 checks with the owner before running them. COMPAT-03 does not depend on this fact.
- **Phase 94 D-01..D-03, SA-01:** these protections are what this phase verifies stays compatible: the Basic-auth limit, wrong-username counting and the `Sec-Fetch-Site: cross-site` rejection. They are not re-opened here.
- **Phase 94 OD-3:** `browser-boundary` is a required CI job. Phase 95 settles any engine listed in `ENGINES_WITHOUT_CI_EVIDENCE` via COMPAT-01 in that engine.

### Proxy matrix permanence
- **D-01:** the COMPAT-03 proxy matrix ships as a **required CI job that runs on every PR**, like `browser-boundary`. It is not one-time evidence and not release-only. It uses real proxy software (nginx, Traefik, Caddy and SWAG-style nginx) in containers against the built CI image. Proxy images are pinned by digest to keep flakes down. The job must not be path-filtered or skippable (the existing `test_required_jobs_no_skip.py` rule applies).

### Defects the matrix finds
- **D-02:** reproduced defects follow the Phase 94 rules (94 D-04/D-05):
  - Anything exploitable, or anything that blocks sign-in in a supported setup, is always fixed in Phase 95.
  - Small, contained fixes are made here, each with a regression test that fails on the unfixed code.
  - A minor issue that needs a large change stops and goes to the owner, who chooses between fixing it now and sending it to the backlog.
  - Record which items were fixed and which went to the owner.
- **D-03:** a proxy setup that works once a standard proxy setting is applied counts as **supported**, provided that setting is documented and tested. Examples of standard settings: forwarding Host or `X-Forwarded-Proto`, stripping a sub-path prefix, setting `TRUSTED_PROXY_IPS`. Triggarr's code changes only when no reasonable proxy setting works, or when the proxy's default setup would be unsafe.

### Live production walkthrough (COMPAT-04)
- **D-04:** **The owner logs in and Claude inspects.** Claude opens the owner's Chrome to the LAN URL through the browser extension, and the owner types the password. The password never passes through Claude: it is not typed by Claude, not put in env vars or commands, and not logged. Claude then checks the cookie flags over plain HTTP, makes the state-changing request, logs out, and confirms scheduled cycles continue. Each step is recorded with screenshots and results. Recorded evidence must not include cookie values or credentials.
- **D-05:** the live state-changing request is **saving Settings with no changes**. It is a real browser write through the cross-site and Origin protection, with no effect on the media apps. Do not trigger a manual search on production.
- **D-06:** **Claude redeploys after the owner says go.** Once #72, #75 and the Phase 95 PR are merged and the owner gives the go-ahead, Claude runs the standard `ssh nas 'cd /volume1/docker && sudo /usr/local/bin/docker compose pull triggarr && sudo /usr/local/bin/docker compose up -d triggarr'`. Before starting the walkthrough, Claude confirms the running image matches the merged `main` commit. Production reads are allowlist-only, and anything outside the plan is a stop-and-ask.

### Proxy documentation
- **D-07:** **Ship tested example config files** in the repository: nginx, nginx with Host rewriting, Traefik, Caddy, SWAG-style nginx and sub-path. The CI matrix loads these exact files, so the docs cannot drift from what is tested. The README keeps a short Reverse Proxy section that links to them and names the proxy versions tested. Any proxy setting a setup needs (D-03) appears in its example file and the linked docs.

### Claude's Discretion
- Where the example configs live (for example `docs/reverse-proxy/`), how they are named, and how the README links to them. The existing README guidance on `TRUSTED_PROXY_IPS` and sub-paths must stay accurate.
- How HTTPS is provided in the matrix (for example self-signed certs generated in CI) so the Secure cookie flag can be checked.
- Which browser engine(s) run the matrix's browser-style login. Chromium is enough unless D-06 fallback rows need another engine.
- The pre-v2.15 hash fixture. Preferred: a settings file created by the released v2.14.0 image and committed as a fixture, never a live credential.
- How "a scheduled cycle completes on time during a sign-in burst" is staged (the existing `tests/harness/arr_stub.py` stack) and what timing tolerance is used. The tolerance should be justified in the plan.
- How the new CI job is split or combined with `image-smoke`/`browser-e2e`, as long as D-01 holds.
- Where the COMPAT-04 walkthrough record lives in the phase directory and what it looks like.

</decisions>

<specifics>
## Specific Ideas

- SWAG means "SWAG-style nginx": nginx using SWAG's standard proxy include conventions. The full linuxserver/swag image needs a real domain and certificates, so it is not used.
- Each Phase 94 verdict row that names a Phase 95 check (R3, R7, R11 and any D-06 fallback engine) must be marked settled, with its evidence, in the verdict record.
- COMPAT-04 cannot run until the Phase 95 PR is merged. The phase is not finished until the walkthrough is recorded, and the post-merge record rides with the next substantive PR (no docs-only PRs).

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements and scope
- `.planning/REQUIREMENTS.md`: COMPAT-01..04 acceptance, and D-04 (how production is reached)
- `.planning/ROADMAP.md` (Phase 95 section): success criteria and notes on COMPAT-04 timing

### Phase 94 handoff
- `.planning/phases/94-auth-boundary-review-reproduce-then-fix/94-VERDICTS.md`: rows R3, R7, R11 and the D-06/OD-3 fallback, each naming the Phase 95 check that settles it
- `.planning/phases/94-auth-boundary-review-reproduce-then-fix/94-CONTEXT.md`: D-04/D-05 defect rules (reused as Phase 95 D-02) and D-06 engine evidence
- `.planning/phases/94-auth-boundary-review-reproduce-then-fix/94-OWNER-DECISIONS.md`: OD-3 and OD-5 owner decisions

### Deployment docs
- `README.md` §Reverse Proxy (subsections "Proxy in another Docker container", "Proxy on the Docker host" and "Example: subpath behind a reverse proxy"): the current proxy guidance the example files must agree with

### Review and process rules
- `CLAUDE.md`: review workflow, one PR per phase, no docs-only PRs
- `docs/PLANNING-FORMAT.md`: STATE and ROADMAP updates

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `tests/realserver.py`: real-uvicorn fixture from Phase 94
- `tests/harness/image_smoke.py`, `tests/harness/stack.py` and `tests/harness/arr_stub.py`: built-image harness and fake *arr stack. Use them for COMPAT-02 (API-key, Basic and the cycle during a burst).
- `tests/e2e/` (`test_setup_login_logout.py`, `conftest.py`): the existing browser end-to-end suite, run against the built image in the `browser-e2e` CI job (COMPAT-01)
- `tests/browser_boundary/` (`engines.py`, `run_engines.py`): three-engine runner and `ENGINES_WITHOUT_CI_EVIDENCE`
- `tests/test_boundary_realserver.py` and `tests/test_boundary_proxy.py`: the existing sub-path, client-address and proxy characterization to extend behind real proxies

### Established Patterns
- CI jobs in `.github/workflows/ci.yml` load the audited image artifact (`triggarr:ci-test`) and verify its image ID. A new matrix job should follow the same pattern.
- Required jobs must not skip (`tests/test_required_jobs_no_skip.py`), and the workflow wiring is tested (`tests/test_github_workflows.py`). The new job must be added to the `ci-ready` gate.
- Secret hygiene in e2e evidence (`tests/test_e2e_secret_hygiene.py`, `tests/test_e2e_capture_guard.py`): screenshots and traces must not capture credentials.

### Integration Points
- `.github/workflows/ci.yml`: the new required proxy-matrix job, wired into `ci-ready`
- `README.md` Reverse Proxy section, linking to the new example config files
- `94-VERDICTS.md` rows R3, R7, R11: mark them settled with Phase 95 evidence

</code_context>

<deferred>
## Deferred Ideas

None. The discussion stayed within the phase scope.

</deferred>

---

*Phase: 95-compatibility-verification*
*Context gathered: 2026-12-02*
