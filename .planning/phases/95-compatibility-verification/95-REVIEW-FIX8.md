---
phase: 95-compatibility-verification
reviewed: 2026-12-08T02:20:04Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/e2e/conftest.py
  - tests/test_e2e_secret_hygiene.py
findings:
  critical: 0
  warning: 2
  info: 4
  total: 6
status: issues_found
---

# Phase 95: Code Review Report (FIX8, review after fixes)

**Reviewed:** 2026-12-08T02:20:04Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found
**Scope:** `git diff 70a87afc~1..70a87afc` (fixes for 95-REVIEW-FIX7 WR-01..03, IN-01..03)

## Summary

FIX7 WR-01 and WR-02 are closed. WR-03 is only partly closed.

- **WR-01 (summary line and JUnit message): closed.** In pytest 9.2.0, `_get_line_with_reprcrash_message` reads `rep.longrepr.reprcrash.message`. junitxml `append_failure` and `append_error` read `reprcrash.message`. `_getcrashline` uses `str(reprcrash)`. `BaseReport.toterminal` and `longreprtext` use `toterminal`. Pastebin catches the `AttributeError` raised when `reprtraceback` is missing. `--lf` stores only node IDs. A probe run with `CI=true` gave `FAILED ... - RuntimeError: boom` and `message="RuntimeError: boom"`, and the redacted message came through for a `pytest.fail(..., pytrace=False)` failure.
- **WR-02 (teardown sections): closed.** Sections are now redacted on every report. The compat wrapper still adds its container logs after delegating, and it redacts them itself.
- **WR-03 (cut values): partly closed.** The `...` cut from saferepr and reprlib is handled. That covers frame arguments, `--showlocals`, and the roughly 38-character cut that assertion rewriting makes (a probe showed `'***...***'`). The assertion-diff cut that WR-03 also named ("Skipping N identical leading characters") is not handled, and it still prints the end of a registered value (WR-01 below).

Other checks:

- **Cost:** `_redact_cut_fragments` scans the text about 2·(L−6) times for a value of length L, and only when the text contains `...`. Registered values are 24 to 64 characters, so this is negligible.
- **Over-redaction:** text is wrongly redacted only when a piece of at least 6 characters from the start or end of a registered value sits right next to `...`. Examples are `legacy...` (from `LEGACY_PASSWORD`) or `ci-stu...` (from `STUB_API_KEY`). This is rare, and the only cost is less detail in a failure report.
- **Short values:** a value of 6 characters or fewer is never checked for cut pieces, but whole-value replacement still covers it. See IN-03.
- **xdist:** not installed. See IN-02.
- **Subprocess test:** `-p tests.e2e.conftest` does not register the plugin twice. The probe file lives under `tmp_path`, outside the repository, so the inner run never finds the repository conftest. No ini file is found either, so `rootdir=tmp_path` holds. The timeout raises `TimeoutExpired`, which shows up as a test error rather than a hang. The test does inherit the developer's environment as-is, and that breaks it (WR-02 below).
- **Tooling:** ruff is clean, the conventions check found nothing, and `tests/test_e2e_secret_hygiene.py` passed (11 tests).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: The "Skipping N identical leading characters" assertion diff still prints the end of a registered value (FIX7 WR-03 only partly closed)

**File:** `tests/e2e/conftest.py:119-137`
**Issue:** `_redact_cut_fragments` only finds pieces that sit right next to `...`. pytest's `_diff_text` cuts a different way. When two compared strings share more than 42 leading characters, it removes all but the last 10 of them, adds the header `Skipping N identical leading characters in diff, use -v to show`, and prints the rest of each string with no marker. If the cut falls inside a registered value, the end of that value is printed as a `+` diff line, which matches neither the whole value nor a `...` piece. I reproduced this in a scratch probe (`CI=true`, `-p tests.e2e.conftest`, value registered through `sensitive_registry`) with `assert "triggarr_session=" + value == "triggarr_session=" + value[:-3] + "XYZ"`. The output was:
```
E         Skipping 97 identical leading characters in diff, use -v to show
E         - Zpq7ZpTAILXYZ
E         + Zpq7ZpTAILEND
```
The last 13 characters of the registered value appeared in the traceback, in the CI short summary line, and in the JUnit `message` attribute. Today no test in `tests/e2e` or `tests/compat` compares a registered value for equality, so nothing leaks now. But FIX7 WR-03 named this path explicitly, and its disposition reports WR-03 as fixed.
**Fix:** Take one of these steps:
(a) Inside a diff block, also redact any line that contains a piece of a registered value at least `_MIN_FRAGMENT` characters long, wherever it sits:
```python
def _redact_diff_tails(text: str, value: str) -> str:
    if "identical leading characters in diff" not in text or len(value) <= _MIN_FRAGMENT:
        return text
    for size in range(len(value) - 1, _MIN_FRAGMENT - 1, -1):
        text = text.replace(value[-size:], "***")
    return text
```
(b) Narrow the WR-03 disposition to cover only the `...` cut, and backlog the diff path along with a rule that browser and compat tests must not assert equality on registered values.
Either way, add the probe above as a regression case in `test_real_pytest_run_redacts_terminal_and_junit`, or as a sibling test.

### WR-02: The real-pytest regression test inherits the caller's environment and fails under `FORCE_COLOR`/`PY_COLORS`/`PYTEST_ADDOPTS`

**File:** `tests/test_e2e_secret_hygiene.py:157-175`
**Issue:** The test passes `env = {**os.environ, "CI": "true", ...}`, so the inner pytest picks up whatever the outer shell sets. I confirmed two failures:
- `FORCE_COLOR=1 uv run pytest tests/test_e2e_secret_hygiene.py -k real_pytest` fails with `AssertionError: []`. The summary line becomes `\x1b[31mFAILED\x1b[0m ...`, so `line.startswith("FAILED ")` matches nothing.
- `PYTEST_ADDOPTS="--tb=line"` also fails. Teardown sections are not printed with `--tb=line`, so the `"teardown printed ***"` check fails.

CI sets neither variable today. A developer or a future CI step that does will get a red suite with no real defect behind it. A run with `FORCE_COLOR` also means `str(longrepr)`, built with a `StringIO` `TerminalWriter` that follows `FORCE_COLOR`, writes ANSI escapes into the JUnit body. No leak resulted (probed), but the test is not checking the plain-text form it was written for.
**Fix:** Make the subprocess hermetic:
```python
env = {k: v for k, v in os.environ.items()
       if k not in {"PYTEST_ADDOPTS", "FORCE_COLOR", "PY_COLORS", "NO_COLOR", "PYTEST_PLUGINS"}}
env.update({"CI": "true", "PYTHONPATH": str(repo)})
cmd = [..., "--color=no", "--tb=long", ...]
```

## Info

### IN-01: `_RedactedCrash` prints the whole multi-line message where pytest prints only the first line (`--tb=line`), and the redacted traceback loses its colors

**File:** `tests/e2e/conftest.py:284-288, 298-300`
**Issue:** pytest's `ReprFileLocation.toterminal` (which `str()` also goes through) keeps only the first line of `message`. `_RedactedCrash.toterminal` and `__str__` print every line. With `--tb=line`, an assertion failure printed its whole explanation (`assert ... == 'nope'`, blank line, `- nope`, `+ ***`) where stock pytest prints one line (probed). `_RedactedFailure.toterminal` also writes plain lines, so the red and bold `E` lines and the highlighted source are lost on the terminal. Both are cosmetic.
**Fix:** In `_RedactedCrash`, cut the message at its first newline: `msg = self.message.split("\n", 1)[0]`. Leave `message` itself whole, because junit and the CI summary read the full value.

### IN-02: Under pytest-xdist, the report reaches the controller as a plain string and FIX7 WR-01 comes back

**File:** `tests/e2e/conftest.py:291-303`
**Issue:** `_report_to_json` (`_pytest/reports.py:637-643`) serializes the object field by field only when it has both `reprtraceback` and `reprcrash`. `_RedactedFailure` has only `reprcrash`, so it is sent as `str(longrepr)`, and on the controller `isinstance(rep.longrepr, str)` sends the whole traceback back into the CI summary line and the JUnit `message`. The text stays redacted. xdist is not installed and CI does not pass `-n`, so this is latent.
**Fix:** Leave it as is, and add a one-line comment above `_RedactedFailure` noting that xdist would lose `reprcrash`. If xdist is ever adopted, rebuild a real `ReprExceptionInfo` (redacting `reprentries`) instead.

### IN-03: Cut pieces of 1-5 characters, and values of 6 characters or fewer, are not redacted when cut

**File:** `tests/e2e/conftest.py:126-137`
**Issue:** Assertion rewriting cuts each side of a comparison to about 38 characters, so a registered value near the cut can leave a 1-5 character piece next to `...`. That piece is printed. Values of 6 characters or fewer skip the piece check entirely. Every value registered today is at least 24 characters (`token_urlsafe(18)`, API keys, cookies), so at most 5 characters of a long random value could be exposed. That is negligible, but the threshold is not explained.
**Fix:** Add one line to the comment on `_MIN_FRAGMENT` saying that shorter pieces are accepted because every registered value is at least 24 random characters.

### IN-04: The function name and the hook docstring still say "failed report only"

**File:** `tests/e2e/conftest.py:265-266, 306`
**Issue:** `redact_failed_report` now redacts the sections of every report, and the `pytest_runtest_makereport` docstring still says "A failing report is also redacted here." A later reader could restore the old early return for passing reports and reopen FIX7 WR-02.
**Fix:** Rename the function to `redact_report`, or at least change the hook docstring to "Every report's captured sections, and a failing report's traceback, are redacted here."

## Set aside (needs ruling)

### SA-01: A registered value that contains a quote or backslash is escaped in reprs and never matches

**Where:** `tests/e2e/conftest.py:119-121`
**Why excluded:** This predates the FIX8 diff, and `secrets.token_urlsafe`, hex API keys and the fixture constants never contain `'`, `"` or `\`.
**Effect if left as is:** If someone registers a value with those characters, such as a user-typed password, `repr()` prints it as `\'` or `\\`, and neither whole-value nor cut-piece redaction would match it in frame arguments.
**Needs:** A ruling. Either accept the risk (all registered values are generated), or also register `repr(value)[1:-1]` inside `register`.

---

_Reviewed: 2026-12-08T02:20:04Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-09)

- **WR-01:** fixed in `90c88dbe`. `SensitiveRegistry.redact` removes any start or end piece of a value of 10 or more characters wherever it appears, and 6 or more against `...`. A new real-pytest diff probe fails on the previous hook and passes now. This also corrects the FIX7 WR-03 disposition, which had covered only the `...` cut.
- **WR-02:** fixed in `90c88dbe`. The probe runs with `--color=no --tb=long` and drops inherited `FORCE_COLOR`/`PY_COLORS`/`NO_COLOR`/`PYTEST_*` settings. It passes under `FORCE_COLOR=1 PYTEST_ADDOPTS=--tb=line`.
- **IN-04:** fixed in the same edit (docstrings). **IN-01, IN-02, IN-03:** backlogged under the stopping rule.
- **SA-01 (escaped quote or backslash forms not redacted):** owner decision 2026-12-09: accepted as a backlog note. Every registered value is generated and contains neither character.
- **Owner stopping rule for this loop (2026-12-09):** run FIX9. Fix only warnings that leak or break something with today's tests and CI. Backlog latent ones, then move to Codex, vibe-check and push.
