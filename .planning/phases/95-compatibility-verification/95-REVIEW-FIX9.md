---
phase: 95-compatibility-verification
reviewed: 2026-12-10T03:17:46Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/e2e/conftest.py
  - tests/test_e2e_secret_hygiene.py
findings:
  critical: 0
  warning: 0
  info: 4
  total: 4
status: issues_found
---

# Phase 95: Code Review Report (FIX9, review after fixes)

**Reviewed:** 2026-12-10T03:17:46Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (Info only)
**Scope:** `git diff 90c88dbe~1..90c88dbe` (fixes for 95-REVIEW-FIX8 WR-01, WR-02, IN-04)

## Summary

FIX8 WR-01, WR-02 and IN-04 are closed. Under the owner's stopping rule, no finding is a Warning: none of them leaks a value or breaks a test or CI as they run today (default `--tb`, no xdist, no `-rA`, `CI=true`). All four findings are Info. IN-01 is a dead-code leftover. IN-02 describes over-redaction that already happens today but hides only a public username. IN-03 and IN-04 are latent: no current test or CI setting reaches them.

- **FIX8 WR-01 (diff prints the end of a value): closed.** I re-ran the leading-skip probe (`CI=true`, `--tb=long`, `-p tests.e2e.conftest`). The value's side of the diff now prints `+ ***`, and the CI summary line shows the same. Only the unregistered side (`pq7ZpOTHER123`) stays readable.
- **FIX8 WR-02 (inherited environment): closed.** `FORCE_COLOR=1 PYTEST_ADDOPTS=--tb=line uv run pytest tests/test_e2e_secret_hygiene.py` gives 12 passed. The inner run now drops the colour and `PYTEST_*` variables and pins `--color=no --tb=long`.
- **FIX8 IN-04: closed.** Both docstrings now say every report's sections are redacted. The function is still named `redact_failed_report`. That is acceptable because its docstring is accurate.
- **Over-redaction from the public constants (the concern named in the brief): it does no harm today.** The 10-or-more-character start and end pieces of `LEGACY_PASSWORD` and `STUB_API_KEY` (`legacy-fix…`, `ci-stub-ke…`, `…t-a-secret`) appear nowhere in `tests/`, `triggarr/` or `docs/` except in those constants and the fixture TOMLs that hold the stub key. The two constants share the tail `-not-a-secret`. I traced both registration orders and each still ends fully redacted, with no remainder under 10 characters. The hex `api_key` and `session_secret` and the generated tokens are random, so an accidental 10-character match is negligible. The over-redaction that does reach real reports comes from **session cookies** instead (IN-02).
- **Byte scan unaffected.** `pytest_sessionfinish` calls `scrub(..., registry.values)`, which still matches whole values only. The new piece rule changes only the report text and the saved `*-logs.txt` files.
- **Tooling:** ruff is clean on both files. The conventions check returned no findings. `tests/test_e2e_secret_hygiene.py` passes 12 tests.

## Narrative Findings (AI reviewer)

## Info

### IN-01: The old fragment loop is still in the file, unreachable, after the new `return`

**File:** `tests/e2e/conftest.py:145-149`
**Issue:** The new `_redact_cut_fragments` returns at line 145. The previous implementation's loop and its `return text` (lines 146-149) were left in place underneath and can never run. The ruff rule set in use (E, F, I, UP, B, SIM) does not flag unreachable code, so CI will not catch it. A later reader could take it for a second pass that is meant to run, or "fix" the function by moving the first `return`. That would not leak anything, but it would muddy the next edit. Nothing breaks today.
**Fix:** Delete lines 146-149.

### IN-02: A registered session cookie starts with the username, so `legacy-admin` (and `e2e-admin.`) is redacted throughout failure reports and saved logs

**File:** `tests/e2e/conftest.py:139-142` (registrations at `tests/e2e/test_legacy_hash.py:30`, `tests/e2e/conftest.py:569`, `tests/compat/flows.py:129,137,269`, `tests/compat/envs.py:268`)
**Issue:** A triggarr session cookie is `TimestampSigner(secret).sign(username)` (`triggarr/auth.py:306-307`), so it reads `<username>.<timestamp>.<signature>`. With the new rule, any start piece of 10 or more characters is redacted wherever it appears. For a legacy cookie that rule catches `legacy-adm`, `legacy-admi`, `legacy-admin` and so on, so once `test_legacy_hash` registers its cookie, the public username `legacy-admin` becomes `***` everywhere for the rest of the session. That covers traceback source lines, assertion messages, the CI summary line, the JUnit `message`, captured stdout/log sections, compat "Captured container log" sections, and the `*-logs.txt` files. For the suite's `e2e-admin` cookie, the shortest start piece is `e2e-admin.`, so the username is hidden only when a period follows it. I confirmed this with a real-pytest probe. Registering `legacy-admin.Z5kQ2w.<sig>` turned `print("login ok for user legacy-admin")` into `login ok for user ***` and `assert "heading: Welcome legacy-admin" == ...` into `+ heading: Welcome ***`. Nothing leaks and no test fails. The cost is diagnostic: when a legacy-login test fails, the report hides which account was shown or logged, and a `***` where a username belongs can be mistaken for a leaked secret that was caught. Under the stopping rule this is Info. It happens today, but it hides only a public test constant.
**Fix:** Have the registry treat the username part of a cookie as public. For example, add a `register_cookie(value)` that registers both the whole cookie and `value.partition(".")[2]` (timestamp plus signature), and apply the loose start-piece rule only to the second value. A simpler option is to skip loose start pieces that are a prefix of `value.partition(".")[0] + "."` when the value looks like a signed cookie. Whole-value replacement already turns the full cookie into `***`.

### IN-03 (latent): A diff that skips both leading and trailing characters prints a middle piece of a value, which neither rule removes

**File:** `tests/e2e/conftest.py:132-145`
**Issue:** pytest's `_diff_text` can skip identical leading characters and then identical trailing characters in the same diff. When the two strings differ near the middle of a registered value, what remains printed is a slice from inside the value. That slice is neither a start nor an end piece, so neither the loose rule nor the `...` rule touches it. Probe: a random 120-character value compared with itself with character 60 changed printed `Skipping 50 identical leading characters`, `Skipping 50 identical trailing characters`, and then `+ ktyVjEg7CHk5PaZMGTC6`, which is 20 real characters of the value, on both the traceback and the CI summary line. This is **latent**. No test in `tests/e2e` or `tests/compat` compares a registered value with a near-identical string, and CI does not change `--tb` or verbosity, so today's tests and CI never reach this path.
**Fix:** Do one of the following. (a) When the text contains `identical leading characters in diff` or `identical trailing characters in diff`, also redact every substring of each value that is 10 or more characters long. In practice that means replacing each 10-character window `value[i:i+10]`, applied after whole-value and piece replacement. (b) Backlog it together with a written rule that browser and compat tests never assert equality on registered values.

### IN-04 (latent): The new diff probe passes vacuously if the inner run never reaches the assertion

**File:** `tests/test_e2e_secret_hygiene.py:196-205`
**Issue:** `test_real_pytest_assertion_diff_does_not_show_the_end_of_a_value` checks only `returncode == 1` and that `TAILEND9`/`pTAILEND` are absent. A setup error also exits with 1 and never prints the value. I confirmed this by running the same probe without `-p tests.e2e.conftest`: the result was `fixture 'sensitive_registry' not found`, rc=1, and zero matches for either string, so the test would pass. The same thing would happen if the fixture were renamed, the plugin failed to load, or a future pytest changed the diff wording. The sibling test guards against this by checking `"forced failure in helper"` in the JUnit message, but this test has no such check. Today the probe does exercise the diff (verified above), so this is **latent**.
**Fix:** Add positive checks that the diff path ran:
```python
terminal = result.stdout + result.stderr
assert "identical leading characters in diff" in terminal, terminal[-2000:]
assert "OTHER123" in terminal  # the unregistered side stays readable
```

## Set aside (needs ruling)

### SA-01: Cost of the loose piece pass

**Where:** `tests/e2e/conftest.py:137-145`
**Why excluded:** Performance is out of scope for v1. The `...` gate no longer skips the loop, so every `redact` call now makes about 2·(L−10) whole-text `replace` passes per registered value. That covers every report section on every phase and every saved container log.
**Effect if left as is:** With roughly 10 to 20 values of 24 to 64 characters, plus cookies of about 60, a 200-line log tail costs a few thousand short replacements. That is milliseconds, and no user-visible effect is expected.
**Needs:** Accept, unless the registry is later used on large artifacts.

---

_Reviewed: 2026-12-10T03:17:46Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-09)

- **No warnings under the owner's stopping rule:** the redaction review loop ends here (FIX5-FIX9).
- **IN-01..IN-04:** backlogged in `.planning/backlog/MAINTENANCE.md`.
- **SA-01 (start/end-piece scan runs on every section and log; cost is milliseconds):** owner decision 2026-12-09: accepted. Recorded in the backlog.

## Paired Codex pass and vibe-check on e66dc645

- **Codex (contract run, pre-merge a1, trusted):** complete, `review_complete: true`, verdict `no-findings`, on `e66dc64582361b505ba2ae73744872cb9d612397` (base `6212e471`). Evidence: `codex/e66dc6458236-pre-merge-a1.*`; the transcript is withheld. No fallback needed.
- **vibe-check deep review (required, high risk):** pass 1 on range `b4c6bb90..e66dc645` (code only). Six lanes ran, plus its own Codex lane, which returned 0 findings. One Warning survived: the unreachable leftover loop at `tests/e2e/conftest.py:146`, which is the same item as IN-01. Owner decision 2026-12-09: keep it in the backlog. State: `.turingmind/state/format-53/triggarr-phase-95-compatibility-verification.json` (local).
- **Pushed** to PR #78 as head `e66dc645`; checkpoint record: PR comment 7574159993 (durable copy in `95-CHECKPOINTS.md`).
