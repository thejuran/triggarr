<!-- review-checkpoint head=d4719c63d8e9c5303904856444fee74e7ace5ec8 -->

### Commit identities

| Field | Value |
|---|---|
| PR head SHA | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| PR base SHA | `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd` |
| Tested SHA (if different from PR head) | same as PR head |
| Codex inspected head (`inspected_head_sha`) | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| Codex inspected base (`inspected_base_sha`) | `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd` |

Reconciliation: All fields match; no reconciliation needed. The base is the merge-base of `origin/main` and the head. `origin/main` is `abcad6d1`, whose tree is identical to `4c9abdae`.

### Classification

```json
{"schema":1,"head":"d4719c63d8e9c5303904856444fee74e7ace5ec8","classification":"code","classes_present":["code","sensitive","ordinary-docs"],"rationale":"Same classes as the prior head. This head adds the UAT F1 fix: separate 'instance_removed' budget in the resolved-row trim of triggarr/db.py, regression tests in tests/test_db.py, a config comment in triggarr/models/config.py and the Max History Rows help text in triggarr/templates/settings.html. Sensitive content is unchanged: the eight executed phase plan files 90-01..08-PLAN.md. Ordinary-docs: UAT results, review reports, backlog entries and Codex evidence under .planning/.","supersedes_head":"db2f6b0804cfd18954731533c5b61b2595e3e9db"}
```

### Risk note (RISK-01)

- **Scope:** thejuran/triggarr PR #65, head `d4719c63d8e9c5303904856444fee74e7ace5ec8`, base `4c9abdaed29ddf7c2d5861f7e324947cb78b2ddd`; whole PR. It refreshes the record for prior head `db2f6b08` after the owner's 2026-11-19 ruling "fix before merge" on UAT finding F1.
  - New behavior since `db2f6b08`: "Instance removed" rows have their own `max_history_rows` budget in the finished-row trim, so up to 2 × `max_history_rows` finished rows are kept. The Settings help text says so.
  - Everything else is as described for `db2f6b08`.
- **Risk:** high, unchanged. The phase still carries the one-time unbacked relabel at upgrade, plus database writes under cancellation and concurrency.
  - The new trim's specific failure modes:
    - (1) a wrong predicate deletes pending, NULL-outcome or Legacy rows;
    - (2) "Instance removed" rows are never bounded;
    - (3) a failed second DELETE leaves a partial transaction.
  - All three are covered by tests and by review: rows are bounded per class, pending rows are excluded by the shared rule, and both DELETEs sit inside the single rollback-protected transaction.
- **Recommended review:** BM standard depth on the fix range plus a PR-head re-review, the Codex contract pass on the full diff, and the required vibe-check (RISK-02).
- **Required evidence:**
  - new regression tests that fail on the old trim (shown) and pass now;
  - full suite green at this head;
  - the UAT walkthrough evidence for F1 (run 20261119-190915);
  - the owner checks that remain after merge (see Incomplete items).
- **What this recommendation cannot establish:**
  - real-browser rendering of the activity rail at 1280 px or wider, and a two-tab Save Settings omission (owner checks after merge);
  - live-server behavior beyond the walkthrough;
  - the backlogged `max_history_rows = 0` bug, which is unchanged and out of scope.

### Vibe-check (RISK-02)

- **Required vibe-check:** risk is high. This head needs its own vibe-check on the exact commit, covering the code changed since the last vibe-checked head (`db2f6b08`, pass 6) plus recheck of every carried row.

- **Vibe-check status:** ran because risk is high. Pass 7 (`/vibe-check:deep-review 90`) ran with HEAD checked out at exactly `d4719c63`, after the BM review and the paired Codex pass.
  - Agents: bugs, security, architecture, impact, compliance and language-python, plus the tool's own Codex lane (verdict approve, 0 findings). test-sufficiency was not dispatched because no coverage artifact matched this code.
  - Result: no new findings.
    - Two low items were filtered: the backlogged `max_history_rows = 0` behavior (below threshold), and a temporary budget overshoot between a close-out and the next insert (silenced next to an existing `# noqa`).
    - The two carried rows remain your earlier decisions (deferred and dismissed). Their lanes rechecked both as still-applies, and their code is unchanged.
  - Report: local state `.turingmind/state/format-53/90-removed-instance-pending-search-lifecycle.json`, pass 7 (gitignored), plus the session transcript.

### BM review

| Field | Value |
|---|---|
| Path | review after fixes (round 3 on fix commit `a4d6e399`; round 4 on this PR head) |
| Requested depth | `standard` |
| Actual depth | `standard` |
| Large-scope warning | not printed |
| Responsible files | `.planning/config.json` key: `workflow.code_review_depth`; BM workflow file/step: `workflows/code-review.md`:`spawn_reviewer` |
| Report location | `.planning/phases/90-removed-instance-pending-search-lifecycle/90-REVIEW-FIXES-4.md` (`reviewed_head` = this head); round 3 at `90-REVIEW-FIXES-3.md` |
| Status | complete. Round 4: 0 critical, 0 warning, 1 info (IN-01, accepted). Round 3's WR-01 was fixed in `edd9d948`; its SA-01 is backlogged. |

### Codex

| Field | Value |
|---|---|
| Status | complete (trusted mode, verified via `gh pr view` on PR #65; `.status.json` complete; no audited inputs changed in the diff) |
| Fallback | none |
| Attempts | 1 |
| Raw output paths | `.prompt.txt`, `.meta.json`, `.last.json`, `.status.json`, `.pytest.txt` under `.planning/phases/90-removed-instance-pending-search-lifecycle/codex/d4719c63d8e9-pr65b-a1`. The `.jsonl` transcript was withheld from the repository. An earlier local-checkpoint pass on this same head (`d4719c63d8e9-f1fix-a1`) was also complete, with 0 findings. |
| Review complete | `review_complete: true`, `incomplete_reasons: []` |
| Coverage | The full scoped application and test diff and all 8 phase plans. Covered: close-out identity scoping, NULL outcomes, Legacy exclusion, statistics and the separate bounded retention; Remove and Save Settings callers, write ordering, cancellation, rollback, connection retire and replace, and shutdown; startup ordering, orphan repair and configuration validation; tracking isolation across all three apps; same-name reuse; queued-work revalidation; History and activity rendering. |
| Exclusions | Planning markdown other than changed `*-PLAN.md`; `.planning/**/codex/**`; `.planning/**/*.jsonl` |
| Commands run | 35. All exited 0 except a first targeted pytest attempt (exit 1, temp-file capture in the sandbox), which passed when re-run with capture disabled. |
| Limitations | The full suite was not re-run in the read-only sandbox (harness evidence at this exact head: 3522 passed, 1 skipped). No browser or live *arr server test. |

Findings:

| Qualified ID | Severity | Location | Reproduced / hypothesis | Title |
|---|---|---|---|---|
| `codex:d4719c63d8e9:a1:F001` | low | `.planning/phases/90-removed-instance-pending-search-lifecycle/90-07-PLAN.md` | reproduced | Narrow the plan's false-safety-claim acceptance check |

### Greptile

Ran on this head: check `Greptile Review` succeeded. The updated summary comment (review 2, last reviewed commit `d4719c63`) gives confidence 5/5 with no new blocking findings. 0 inline review comments.

### CI

| Required check | Run ID | Result |
|---|---|---|
| test | 45064956462 | success |
| lint | 45064956462 | success |
| secrets | 45064956462 | success |
| actionlint | 45064956462 | success |
| dependencies | 45064956462 | success |
| docker | 45064956462 | success |
| image-smoke | 45064956462 | success |
| os-scan | 45064956462 | success |
| browser-e2e | 45064956462 | success |
| CI ready | 45064956462 | success |
| CodeQL / Analyze (actions, javascript-typescript, python) | 45064950771 | success |
| Review acceptance | 45064956425 | waiting for owner acceptance (re-run after the register write) |

### Dispositions

| Qualified ID | Source | Head | Decision | Evidence | Verified SHA |
|---|---|---|---|---|---|
| `codex:d4719c63d8e9:a1:F001` | codex | `d4719c63d8e9c5303904856444fee74e7ace5ec8` | nonblocking_debt | The same executed 90-07 plan check raised at `4b1f9f1b`, `22b99325` and `db2f6b08`. It is in `.planning/backlog/MAINTENANCE.md` ("Phase 90 review leftovers", item 3) under the owner's 2026-11-19 stopping rule. | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| `bm:a4d6e399151c:WR-01` | bm | `d4719c63d8e9c5303904856444fee74e7ace5ec8` | fixed | `edd9d948` updated the docstring, the argument text, the config comment and the Settings help text; round 4 confirmed all four are accurate. | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| `bm:a4d6e399151c:SA-01` | bm | `d4719c63d8e9c5303904856444fee74e7ace5ec8` | nonblocking_debt | Owner 2026-11-20: backlog. `max_history_rows = 0` behaves the same before and after this change. Recorded in `.planning/backlog/MAINTENANCE.md`. | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| `bm:d4719c63d8e9:IN-01` | bm | `d4719c63d8e9c5303904856444fee74e7ace5ec8` | nonblocking_debt | Optional docstring wording; the meaning is already stated in the same sentence. | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |
| `uat:F1` | uat | `d4719c63d8e9c5303904856444fee74e7ace5ec8` | fixed | Owner ruling 2026-11-19: fix before merge. `a4d6e399`: separate budget, with regression tests that fail on the old trim. Full suite 3522 passed, 1 skipped. | `d4719c63d8e9c5303904856444fee74e7ace5ec8` |

Original vs. refreshed findings: the prior head's BM IN-01 and SA-01 and Codex F001 carry forward unchanged as nonblocking debt. No prior finding was reopened.

### Incomplete items

- None for review evidence on this head.
- Owner acceptance of this exact head is outstanding.
- Two owner checks remain on production after merge (`90-HUMAN-UAT.md`): the activity-rail pill and its hover text at a window width of 1280 px or more, and removal through a Save Settings omission (two tabs).
- The evidence commits after this head (`5a6f6e9a` and later) are local and ride with the next push.
