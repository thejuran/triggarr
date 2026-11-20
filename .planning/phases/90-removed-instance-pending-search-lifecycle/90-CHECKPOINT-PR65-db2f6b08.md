<!-- review-checkpoint head=db2f6b0804cfd18954731533c5b61b2595e3e9db -->

### Commit identities

| Field | Value |
|---|---|
| PR head SHA | `db2f6b0804cfd18954731533c5b61b2595e3e9db` |
| PR base SHA | `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd` |
| Tested SHA (if different from PR head) | same as PR head |
| Codex inspected head (`inspected_head_sha`) | `db2f6b0804cfd18954731533c5b61b2595e3e9db` |
| Codex inspected base (`inspected_base_sha`) | `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd` |

Reconciliation: All fields match; no reconciliation needed. The base is the merge-base of `origin/main` and the head. `origin/main` is `abcad6d1`, the PR #64 merge commit, whose tree is identical to `4c9abdae`.

### Classification

```json
{"schema":1,"head":"db2f6b0804cfd18954731533c5b61b2595e3e9db","classification":"code","classes_present":["code","sensitive","ordinary-docs"],"rationale":"Application code and tests: triggarr/db.py, triggarr/search/scheduler.py, triggarr/tracking.py, triggarr/web/routes.py, the history_results.html and activity_rail.html partials, and seven test modules (one new: tests/test_removed_instance_lifecycle.py). Sensitive: phase plan files .planning/phases/90-removed-instance-pending-search-lifecycle/90-01-PLAN.md through 90-08-PLAN.md (agent instructions BM executors follow); no CLAUDE.md, .claude/**, workflow, hook, config.json or acceptance/release-policy changes. Ordinary-docs: other planning markdown, review reports, backlog entries, and Codex evidence under .planning/, including Phase 89's post-merge PR #64 review evidence.","supersedes_head":null}
```

### Risk note (RISK-01)

- **Scope:** thejuran/triggarr PR #65, head `db2f6b0804cfd18954731533c5b61b2595e3e9db`, base `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd`; whole PR. What changes in behavior:
  - Removing an instance, through Remove or by leaving it out of Save Settings, closes its pending searches as `instance_removed` inside the search lock.
  - A one-time startup sweep closes pending searches that no configured instance owns.
  - Radarr and Lidarr tracking now selects and credits searches by stable instance ID.
  - Scheduled and manual searches that were queued are revalidated inside the lock.
  - History and the activity rail get a new badge and filter.
  - The sensitive content is the 8 phase plan files, all already executed and verified.
- **Risk:** high, unchanged from the phase's earlier heads. The application code is byte-identical to `22b99325`, which was assessed high. Failure scenarios:
  1. The upgrade sweep could relabel searches that a configured instance still owns. It is one-time, takes no backup, and relabeled rows can then age out of History. This is the owner's ruling of 2026-11-19, with a per-app count logged before the writes.
  2. A cancelled or failed close-out could leave an open transaction or a dead connection on the shared database.
  3. A same-name instance could still select or credit the removed instance's searches.
  4. A queued search could run against a removed or replaced instance.
  5. A log line could leak exception text.
- **Recommended review:**
  - BM at standard depth over the full phase diff, focused on transaction and cancellation handling, the stable-ID selection and credit paths, in-lock revalidation, and log sanitization.
  - A Codex contract pass on the full diff, including the plan files.
  - The required vibe-check (RISK-02).
- **Required evidence:**
  - Regression tests that fail on the pre-phase code for each requirement: the three-app end-to-end lifecycle tests, real-database fault injection for rollback and retire, race barriers for queued work, and the same-name stats test.
  - Full suite green at this exact head.
  - The 3 human checks in `90-HUMAN-UAT.md`: a real browser, a live *arr server, and a first start on a copy of the production database.
- **What this recommendation cannot establish:**
  - How many real production rows the upgrade sweep relabels. Human check 3 and the startup log cover this.
  - Visual distinctness from Legacy in a real browser (human check 1).
  - Behavior against a live *arr server (human check 2).
  - The accepted leftovers: a cancelled removal leaves its rows open until the next start (IN-01), and the queued Refresh-counts race (SA-01). Both were accepted by the owner and are backlogged, not fixed.

### Vibe-check (RISK-02)

- **Required vibe-check:** risk is high, so this head needs its own vibe-check (`/vibe-check:deep-review`, GSD phase 90) on the exact commit. Scope is the phase's code since the last vibe-checked head, plus recheck of every carried row.

- **Vibe-check status:** ran because risk is high. Pass 6 ran on `db2f6b08` with HEAD checked out at exactly that commit, after the BM review and the paired Codex pass:
  - Since pass 5 (`22b99325`) there were 0 application or test changes; the 23 changed files are all planning or evidence. The tool therefore took its carry-forward-only path: no agents were dispatched and both carried rows were rechecked at this head.
  - Result: no new findings. The two still-open rows are both earlier owner decisions, with their code unchanged:
    - the duplicated shield-and-wait loops, deferred and backlogged;
    - the hand-edited or lost instance-id case, dismissed because ids are Triggarr-managed.
  - The tool's own Codex lane did not run on this path.
  - Report: local state `.turingmind/state/format-53/90-removed-instance-pending-search-lifecycle.json`, pass 6 (gitignored), plus the session transcript. Earlier vibe-check passes 1-5 (`669280d4` through `22b99325`) are recorded in `90-REVIEW-096928a7a56f.md` and are not counted as this head's evidence.

### BM review

| Field | Value |
|---|---|
| Path | explicit `/bm:code-review` (PR head review, iteration 4) |
| Requested depth | `standard` |
| Actual depth | `standard` |
| Large-scope warning | not printed |
| Responsible files | `.planning/config.json` key: `workflow.code_review_depth`; BM workflow file/step: `workflows/code-review.md`:`spawn_reviewer` |
| Report location | `.planning/phases/90-removed-instance-pending-search-lifecycle/90-REVIEW.md` (`reviewed_head` = this head); the previous report is snapshotted at `90-REVIEW-096928a7a56f.md` |
| Status | complete: 0 critical, 0 warning, 1 info (IN-01), 1 set aside for an owner ruling (SA-01) |

### Codex

| Field | Value |
|---|---|
| Status | complete (trusted mode, verified via `gh pr view`; `.status.json` complete; no audited inputs changed in the diff) |
| Fallback | none |
| Attempts | 1 |
| Raw output paths | `.prompt.txt`, `.meta.json`, `.last.json`, `.status.json`, `.pytest.txt` under `.planning/phases/90-removed-instance-pending-search-lifecycle/codex/db2f6b0804cf-pr65-a1`. The `.jsonl` transcript was withheld from the repository under the phase's publication rule, as for this phase's earlier heads. |
| Review complete | `review_complete: true`, `incomplete_reasons: []` |
| Coverage | All 13 application and test files in the filtered diff and all 8 added phase plans. Traced: removal through Remove and Save Settings, stable-ID tracking, queued searches, same-name recreation, disabled instances and empty configurations. Reviewed: transaction cancellation, rollback retries, connection retire and replace, startup and shutdown cleanup, NULL outcomes, Legacy preservation, retention, rates, lifetime credit, History and activity-rail labels, regression assertions, fault injection, race barriers, log sanitization, SQL parameterization. |
| Exclusions | Planning markdown other than changed `*-PLAN.md`; `.planning/**/codex/**`; `.planning/**/*.jsonl` |
| Commands run | 28, all exit 0 |
| Limitations | pytest was not re-run inside the read-only sandbox (harness evidence at this exact head: 3520 passed, 1 skipped, exit 0); no live browser, *arr server or production filesystem fault test; no reads outside the working copy |

Findings:

| Qualified ID | Severity | Location | Reproduced / hypothesis | Title |
|---|---|---|---|---|
| `codex:db2f6b0804cf:a1:F001` | low | `.planning/phases/90-removed-instance-pending-search-lifecycle/90-07-PLAN.md` | reproduced | Narrow the queued-work acceptance check to the false claim it targets |

### Greptile

Ran on this head: check `Greptile Review` succeeded. Summary comment: confidence 5/5, "No new actionable findings"; backlogged items recognised as recorded owner decisions. 0 inline review comments.

### CI

| Required check | Run ID | Result |
|---|---|---|
| test | 44640360176 | success |
| lint | 44640360176 | success |
| secrets | 44640360176 | success |
| actionlint | 44640360176 | success |
| dependencies | 44640360176 | success |
| docker | 44640360176 | success |
| image-smoke | 44640360176 | success |
| os-scan | 44640360176 | success |
| browser-e2e | 44640360176 | success |
| CI ready | 44640360176 | success |
| CodeQL / Analyze (actions, javascript-typescript, python) | 44640356477 | success |
| Review acceptance | 44640360044 | waiting for owner acceptance (to be re-run after the register write) |

### Dispositions

| Qualified ID | Source | Head | Decision | Evidence | Verified SHA |
|---|---|---|---|---|---|
| `codex:db2f6b0804cf:a1:F001` | codex | `db2f6b0804cfd18954731533c5b61b2595e3e9db` | nonblocking_debt | Same 90-07 plan check Codex raised at `4b1f9f1b` and `22b99325`. The plan is already executed and is not edited. The item is in `.planning/backlog/MAINTENANCE.md` ("Phase 90 review leftovers", item 3) under the owner's 2026-11-19 stopping rule. | `db2f6b0804cfd18954731533c5b61b2595e3e9db` |
| `bm:db2f6b0804cf:IN-01` | bm | `db2f6b0804cfd18954731533c5b61b2595e3e9db` | nonblocking_debt | Owner ruling 2026-11-19: accept and backlog. Info-level; a cancelled removal's rows are closed by the next startup sweep. Recorded in `.planning/backlog/MAINTENANCE.md` ("Phase 90 PR #65 head review leftovers", item 1). | `db2f6b0804cfd18954731533c5b61b2595e3e9db` |
| `bm:db2f6b0804cf:SA-01` | bm | `db2f6b0804cfd18954731533c5b61b2595e3e9db` | nonblocking_debt | Owner ruling 2026-11-19: accept and backlog. A queued Refresh counts behind a removal can return a server error; it changes no stored data. Recorded in `.planning/backlog/MAINTENANCE.md` (item 2), and the 90-VERIFICATION.md note was widened. | `db2f6b0804cfd18954731533c5b61b2595e3e9db` |

### Incomplete items

- None for review evidence on this head.
- Owner acceptance of this exact head is outstanding.
- The 3 human checks in `90-HUMAN-UAT.md` remain pending. The owner approved the phase verification with them left open.
- The disposition records above and the widened verification note are committed locally after this head and are not part of it. They ride with the next push.
