<!-- review-checkpoint head=26e6ba2d70e9e24f5cb20108286dbdebe72be196 -->

### Commit identities

| Field | Value |
|---|---|
| PR head SHA | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| PR base SHA | `b23a2b3e4847714282b27d788e2dc0bcb3bf0ccf` |
| Tested SHA (if different from PR head) | same as PR head |
| Codex inspected head (`inspected_head_sha`) | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| Codex inspected base (`inspected_base_sha`) | `b23a2b3e4847714282b27d788e2dc0bcb3bf0ccf` |

Reconciliation: All fields match; no reconciliation needed. The base is `origin/main` (the PR #66 merge commit), which is the merge-base of the PR base and head.

### Classification

```json
{"schema":1,"head":"26e6ba2d70e9e24f5cb20108286dbdebe72be196","classification":"code","classes_present":["code","ordinary-docs"],"rationale":"Code: triggarr/models/config.py (Settings.from_values), triggarr/config.py (load_settings and ID backfill use it), triggarr/web/routes.py (stale-form fingerprint check, unknown-instance refusal, form-key parsing, rejected notice), triggarr/templates/settings.html (hidden fingerprint field and two notices), tests/test_web.py and tests/test_config.py. Ordinary-docs: review reports and Codex evidence under .planning/phases/90-*/, 90-HUMAN-UAT.md, .planning/backlog/MAINTENANCE.md and the Phase 90 UAT and PR #66 evidence commits that ride in this PR. No agent instructions, workflows, hooks, policy files, plan files or BM configuration changed.","supersedes_head":null}
```

### Risk note (RISK-01)

- **Scope:** thejuran/triggarr PR #67, head `26e6ba2d70e9e24f5cb20108286dbdebe72be196`, base `b23a2b3e4847714282b27d788e2dc0bcb3bf0ccf`; whole PR. Behavior changes: settings built from a dict never re-read `triggarr.toml`; Save Settings refuses a form whose instance-list fingerprint (checked under `search_lock`) is missing or no longer matches, and a form naming an instance that does not exist; a rejected save shows a fixed "Settings not saved" notice; form keys parse correctly for instance names ending in `_` and for empty names.
- **Risk:** high. Settings persistence and the login settings are on this path. Failure scenarios:
  1. a save silently drops or resets a field, an instance or `[auth]` (a dropped `[auth]` would wipe the login and reopen first-run setup);
  2. a legitimate save from an up-to-date page is wrongly refused, locking the owner out of Settings;
  3. a stale tab deletes a newer instance (API key, pending searches) or resurrects a removed one.
  Accepted by the owner (2026-11-29): last save wins on values between two up-to-date tabs; in-memory auth overwrites live hand edits to `[auth]`; tabs open across the upgrade lose one save; hand-edited instance names with a line break or an empty name are backlogged for config-load validation.
- **Recommended review:** BM standard depth with the paired Codex pass on every checkpoint, plus the required vibe-check (high risk); full-PR scope on the first checkpoint, incremental after each fix round.
- **Required evidence:** regression tests that fail with each fix undone (TOML re-merge, auth carry-over, stale and missing fingerprints, non-ASCII token, unknown name, trailing-underscore and empty names, rejected notice); full suite and CI green on this head; the production two-tab re-test of UAT test 2 after merge and redeploy.
- **What this recommendation cannot establish:** real-browser behavior of the refusal on production until the re-test; behavior for hand-edited configs beyond the names covered by tests.

### Vibe-check (RISK-02)

- **Required vibe-check:** high risk (settings persistence and login settings). Scope: each local checkpoint's incremental code diff (`.planning/` excluded), then this PR head.

- **Vibe-check status:** ran because risk is high. Passes 1-5 on `a335996c`, `4d844a3e`, `ce5de57a`, `6abd7633`, `a788a047` (deep review, 7 lanes plus Codex lane each; pass 5: 0 reported). Pass 6 on this head: no code change since pass 5 (`git diff a788a047..26e6ba2d -- . ':!.planning'` empty), nothing carried, "No new changes since pass 5". State: `.turingmind/state/format-53/triggarr-fix-stale-settings-form-omission.json` (local, not committed).

### BM review

| Field | Value |
|---|---|
| Path | explicit `/bm:code-review` round 1 on `a335996c`, then review after fixes on `4d844a3e`, `ce5de57a`, `6abd7633`, `a788a047` and this PR head |
| Requested depth | `standard` |
| Actual depth | `standard` |
| Large-scope warning | not printed |
| Responsible files | `.planning/config.json` key: `workflow.code_review_depth`; BM workflow file/step: `workflows/code-review.md`:`spawn_reviewer` |
| Report location | `.planning/phases/90-removed-instance-pending-search-lifecycle/90-F2-REVIEW-6.md` (`reviewed_head` = this head); earlier rounds `90-F2-REVIEW.md`, `-2`, `-3`, `-4`, `-5` |
| Status | complete. This head: 0 blockers, 0 warnings, 2 info (backlog wording). Code byte-identical to `a788a047` (round 5: 0 blockers, 0 warnings, 3 info). |

### Codex

| Field | Value |
|---|---|
| Status | complete (trusted mode, verified via `gh pr view` on PR #67; `.status.json` complete; no audited inputs changed in the diff) |
| Fallback | none |
| Attempts | 1 |
| Raw output paths | `.prompt.txt`, `.meta.json`, `.last.json`, `.status.json`, `.pytest.txt` under `.planning/phases/90-removed-instance-pending-search-lifecycle/codex/26e6ba2d70e9-pr67-a1`. The `.jsonl` transcript is withheld from the repository. Local-checkpoint runs: `a335996ce723-`, `4d844a3e1fc3-`, `ce5de57aea6b-`, `6abd7633395e-`, `a788a0475473-f2-local-a1`. |
| Review complete | `review_complete: true`, `incomplete_reasons: []` |
| Coverage | All six in-scope changed files and their tests; the phase-plan diff was empty. Traced form rendering, the fingerprint check under `search_lock`, unknown-instance refusal, notices, serialization, scheduler and client cleanup, pending-search close-out, config loading, ID backfill, partial defaults, auth preservation and CSRF boundaries; considered concurrent add/remove, missing and malformed tokens, same-name replacement IDs, omitted instances and unusual names. |
| Exclusions | `.planning/**/codex/**`; `.planning/**/*.jsonl`; `.planning/**/*.md` except changed `*-PLAN.md` files (none) |
| Commands run | 17, all exit 0 |
| Limitations | pytest not re-run in the read-only sandbox (harness evidence at this exact head: 3540 passed, 1 skipped); no live browser or external-service testing; no mutation testing (the harness side confirmed each new test fails with its fix undone). |

Findings: none on this head. Earlier checkpoints: `codex:4d844a3e1fc3:a1:F001` (low, reproduced: non-ASCII token caused a 500), fixed in `ce5de57a`.

### Greptile

Ran on this head: check `Greptile Review` succeeded. The summary comment gives confidence 5/5 with no new actionable defect; there are 0 inline review comments.

### CI

| Required check | Run ID | Result |
|---|---|---|
| test | 46337464526 | success |
| lint | 46337464526 | success |
| secrets | 46337464526 | success |
| actionlint | 46337464526 | success |
| dependencies | 46337464526 | success |
| docker | 46337464526 | success |
| image-smoke | 46337464526 | success |
| os-scan | 46337464526 | success |
| browser-e2e | 46337464526 | success |
| CI ready | 46337464526 | success |
| CodeQL / Analyze (actions, javascript-typescript, python) | 46337461880 | success |
| Review acceptance | 46337464547 | waiting for owner acceptance (to be re-run after the register write) |

### Dispositions

| Qualified ID | Source | Head | Decision | Evidence | Verified SHA |
|---|---|---|---|---|---|
| `codex:4d844a3e1fc3:a1:F001` | codex | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | fixed | `ce5de57a` compares the fingerprint as bytes; parametrized refusal test (non-ASCII, wrong-hex, empty) | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:a335996ce723:WR-01..03, IN-01..02` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | fixed | `4d844a3e` (missing-section guard, load_settings/backfill via from_values, behavioral field test, comment, add_instance test) | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:4d844a3e1fc3:WR-01..02, IN-01..02` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | fixed | `ce5de57a` (bytes compare, race test asserts refusal, distinct logs, malformed-token tests) | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:ce5de57aea6b:CR-01, WR-01, IN-01` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | fixed | `6abd7633` (right-to-left key parse, `?rejected=1` notice, docstring); vibe-check bugs and impact lanes confirmed on recheck | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:6abd7633395e:WR-01, IN-01..02` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | fixed | `a788a047` (empty-name guard removed, docstring, test location) | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:a788a0475473:IN-01..03` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | nonblocking_debt | Owner stopping rule (2026-11-29): no blocker/warning remains; test-docstring wording, an extra survivor assertion, and three blank lines at `routes.py:196-198` | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:26e6ba2d70e9:IN-01..02` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | nonblocking_debt | Backlog-wording notes in `.planning/backlog/MAINTENANCE.md`; fixing them would move the PR head | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |
| `bm:6abd7633395e:SA-01`, `bm:a788a0475473:SA-01` | bm | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` | nonblocking_debt | Owner rulings 2026-11-29: hand-edited instance names with line breaks or empty names accepted; backlogged as "Validate instance names when the config loads" | `26e6ba2d70e9e24f5cb20108286dbdebe72be196` |

### Incomplete items

- None for review evidence on this head. Owner acceptance of this exact head is outstanding.
- After merge: main CI on the merge commit, NAS redeploy, and the production re-test of UAT test 2 (a stale tab's save is refused; Spare stays configured).
