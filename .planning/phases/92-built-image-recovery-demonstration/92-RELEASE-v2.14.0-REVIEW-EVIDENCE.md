# v2.14.0 release PR: local review checkpoints (before the push)

Recorded 2026-12-01. Not Phase 92 work: the v2.14.0 release has no phase of its own, so its review reports and Codex output sit in the last v2.14 phase folder, as v2.12.1's sat in Phase 86's. Branch `release-v2.14.0`, base `98bed220fb3867f3848846a4c0bbbdcdd6592033` (`git merge-base origin/main HEAD`, after the PR #68/#69 merges).

The owner approved the release notes, the version v2.14.0, and rolling in Dependabot PR #61 (2026-11-30, "yes to 1 and 2"), and chose to fix the startup crash found in round 1 in this release ("Fix it in v2.14.0").

| Head | BM report | BM result | Codex (`<head12>-release-v2-14-0-a1`) | What changed next |
|------|-----------|-----------|----------------------------------------|-------------------|
| `c6841aad8956f189aa7cf07ea3403e06e3e136fc` | `92-REVIEW-release-c6841aad8956.md` | 2 warnings (WR-01 state.json changelog bullet wrong for the unreadable-file case; WR-02 non-UTF-8 or too-deeply-nested state.json crashes startup), 5 info, 2 ruling items | not run: the runner refused the head because the main merge was a plain `git merge` (trust check); no attempt consumed | Branch rebuilt (merge as `commit (merge)`, release files re-applied with the round-1 fixes below; this head is no longer on the branch). Changelog reworded (WR-01, IN-01, IN-03, IN-05, SA-01 reworded upgrade note, SA-02 v2.13 note); lockfile replaced by PR #61's own (IN-02); WR-02 fixed test-first |
| `7b5b315567a85d8176777c448cd9ce4b6c0a4665` | `92-REVIEW-release-7b5b315567a8.md` | 1 warning (WR-01: a number over 4300 digits still crashes startup), 5 info | complete, 0 findings (harness 4088 passed, 1 skipped) | WR-01 fixed test-first; IN-02/IN-05 wording |
| `9a633087863243eb857c7d54d24e3785014102fc` | `92-REVIEW-release-9a6330878632.md` | 0 critical, 0 warning, 4 info | complete, 0 findings (harness 4089 passed, 1 skipped) | No further code change. Info items to backlog/MAINTENANCE.md ("v2.14.0 release review info items") |

One Codex run (`7b5b3155`) was first launched with a hand-typed, wrong head SHA; the runner refused it before doing anything (base not an ancestor of the named head) and it was re-run with `git rev-parse HEAD`.

Raw output kept: `codex/<head12>-release-v2-14-0-a1.{prompt.txt,meta.json,last.json,status.json,pytest.txt}`. The `.jsonl` transcripts are withheld from the repository (publication gate) and kept by the owner locally. gitleaks and the 32-hex scan are clean on the codex folder; no local account or host details in the committed files.

## Classification (last local head `9a633087`; the PR heads are restated in their PR #70 checkpoint comments)

```json
{"schema":1,"head":"9a633087863243eb857c7d54d24e3785014102fc","classification":"code","classes_present":["code","ordinary-docs"],"rationale":"uv.lock (runtime and dev dependencies), pyproject.toml and triggarr/__init__.py (version), CHANGELOG.md (shipped in the image and rendered in-app), triggarr/state.py and tests/test_state.py (startup recovery fix) are code class. The rest is ordinary-docs planning: v2.14 milestone closeout and archives, state and backlog notes, review evidence. No agent instructions, workflows, hooks, permissions, acceptance or release policy, or plan files changed.","supersedes_head":null}
```

## Risk (RISK-01)

- **Scope:** local branch `release-v2.14.0`, head `9a633087` against base `98bed220`. Affected behavior: the published image's libraries (loguru 0.8.0, fastapi 0.162.5), the displayed version, the in-app changelog, and startup when `state.json` content is rejected by the JSON parser.
- **Risk:** moderate. Failure scenarios: a loguru 0.8 change breaking the redacting sinks (mitigated: Triggarr sets explicit formats; BM ran both sinks under 0.8.0 with secrets in messages, tracebacks and exception groups, all redacted; full suite passes); the broadened `ValueError` catch hiding an access failure (BM traced both calls inside the `try`, not reachable for an existing file); a wrong user-facing changelog claim (three review rounds checked every claim against code and README); a version mismatch failing the release-identity gate (BM confirmed the policy accepts `refs/tags/v2.14.0`).
- **Vibe-check (RISK-02):** not required; risk is below high.
- **What this cannot establish:** CI's container, browser and image-smoke jobs, which run only after a push; the published release workflow, which runs only on the tag.

## PR #70

| Head | BM report | BM result | Codex (`<head12>-pr70-a1`) | CI / Greptile | What changed next |
|------|-----------|-----------|-----------------------------|---------------|-------------------|
| `6673f0c574000b0ff6201d099d41f6406a12cf77` | `92-REVIEW-release-6673f0c57400.md` | 0 critical, 0 warning, 7 info (code identical to `9a633087`; planning wording items) | complete, 0 findings (harness 4089 passed, 1 skipped) | CI run 46560001068 all jobs passed; Greptile 4/5 with one P2 (archived v2.14 roadmap's relative links broken) | P2 fixed (links rewritten for `.planning/milestones/`, every target checked to exist); BM IN-04..IN-06 wording fixed in STATE and this record |
