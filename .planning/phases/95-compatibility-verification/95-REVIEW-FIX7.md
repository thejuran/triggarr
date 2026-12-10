---
phase: 95-compatibility-verification
reviewed: 2026-12-08T02:07:55Z
depth: standard
files_reviewed: 2
files_reviewed_list:
  - tests/e2e/conftest.py
  - tests/test_e2e_secret_hygiene.py
findings:
  critical: 0
  warning: 3
  info: 3
  total: 6
status: issues_found
---

# Phase 95: Code Review Report (FIX7, review after fixes)

**Reviewed:** 2026-12-08T02:07:55Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found
**Scope:** `git diff 980e484f~1..980e484f` (fix for Codex 464f42a52d1b:a1:F001)

## Summary

The fix puts redaction in the right place in the hook order. `pytest_runtest_makereport` is a `wrapper=True` hook in a conftest. Conftest wrappers are registered after the built-in plugins, so this one wraps `skipping`'s xfail rewrite and returns before `call_and_report` fires `pytest_runtest_logreport`. That is the hook the terminal reporter, junitxml and xdist's worker serializer all consume. The fixture checks of `rep_call.failed` / `rep_setup.failed` still work because `outcome` is never changed. `--lf` stores only node IDs. In compat, `_record_phase_report` is not registered a second time because its name does not start with `pytest_`, and the container logs it appends are redacted separately. Ruff is clean, the conventions check found nothing, and `tests/test_e2e_secret_hygiene.py` passes (10 tests).

Pytest 9.2.0 probes in a scratch project confirmed three defects:

1. Replacing `longrepr` with a plain `str` changes the "short test summary info" line. On CI (`CI=true`), that line now contains the whole traceback. In the JUnit `message` attribute, the error message is replaced by the first lines of source code.
2. The report of a passing teardown is never redacted. However, the terminal prints its "teardown" sections under every failing test.
3. Redaction replaces only exact substrings. A registered value that pytest's `saferepr` truncates (or that an assertion diff cuts) is still printed in part.

No finding exposes a value that is both whole and registered on the paths CI uses now. Each one weakens the protection the fix claims to provide or makes failures harder to diagnose. All of them are WARNING, not BLOCKER.

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: A plain-text `longrepr` puts the whole traceback in the CI summary line and drops the error from the JUnit message

**File:** `tests/e2e/conftest.py:270-271`
**Issue:** In pytest 9.2.0, `_get_line_with_reprcrash_message` (`_pytest/terminal.py:1590`) has a special case: `if isinstance(rep.longrepr, str): msg = rep.longrepr`. When `running_on_ci()` is true, it appends `f" - {msg}"` without trimming. In GitHub Actions `CI=true` is set, so each redacted failure prints its whole traceback a second time under "short test summary info". Off CI, only the first line is kept, and that line is the test's `def` line, not the error.

junitxml has the same problem. `append_failure` / `append_error` fall back to `str(report.longrepr)` when there is no `reprcrash`, so the `<failure message=...>` attribute becomes `def test_x():\n>  helper(...` instead of `RuntimeError: ...`. Tools that read failures from the junit file show source code as the failure reason.

Reproduced in a scratch probe: `FAILED test_p.py::test_x - def test_x():` followed by the full traceback, and the junit attribute was `message="def test_x():&#10;&gt; helper(...`. Nothing leaks, because the text is redacted, but failures in the browser and compat jobs become hard to diagnose. Since the job uploads only its junit file, that file is the primary evidence for a failure.
**Fix:** Keep the crash location and message when replacing the object, so `reprcrash` still exists:
```python
from _pytest._code.code import ReprFileLocation  # or duck-type it

class _RedactedRepr:
    def __init__(self, text: str, crash: Any, registry: SensitiveRegistry) -> None:
        self._text = text
        self.reprcrash = (
            ReprFileLocation(crash.path, crash.lineno, registry.redact(crash.message)) if crash is not None else None
        )
    def toterminal(self, tw: Any) -> None:
        tw.line(self._text)
    def __str__(self) -> str:
        return self._text

...
if redacted != text:
    report.longrepr = _RedactedRepr(redacted, getattr(report.longrepr, "reprcrash", None), registry)
```
(xdist's `_report_to_json` falls back to `str(longrepr)` for an object that has `toterminal` but no `reprtraceback`, so this still serializes.) Add a test that checks `report.longrepr.reprcrash.message` is the redacted exception line.

### WR-02: Teardown output printed under a failing test is never redacted

**File:** `tests/e2e/conftest.py:265-266`
**Issue:** `redact_failed_report` returns early unless `report.failed`. For a test whose call failed, the teardown report normally passes, so its `sections` are left as they are. `TerminalReporter.summary_failures_combined` calls `_handle_teardown_sections(rep.id)` → `print_teardown_sections`, and that prints every `"Captured ... teardown"` section from the passing teardown report under the FAILURES entry (`_pytest/terminal.py:1204-1219`).

Reproduced: a value printed during teardown of a failing test appeared in the terminal output unredacted. In this suite, fixture teardowns log through loguru to stderr (`tests/e2e/conftest.py:446`, `tests/compat/envs.py:117`, `tests/harness/stack.py:123-127`). Today they log docker stderr and resource names, so no known value is exposed. But the boundary the fix claims ("before the terminal sees it") has a gap that any future teardown log would fall through.
**Fix:** Always redact `sections`, and keep only the `longrepr` replacement limited to failed reports:
```python
def redact_failed_report(report, registry):
    report.sections = [(title, registry.redact(content)) for title, content in report.sections]
    if not getattr(report, "failed", False):
        return
    ...
```
This also covers the `-rP`/`-rA` "PASSES" output and `junit_logging=all`, which print the sections of passing reports (see SA-01).

### WR-03: Exact-substring redaction misses a value that pytest truncates or splits

**File:** `tests/e2e/conftest.py:269-271` (with `SensitiveRegistry.redact`, lines 110-122)
**Issue:** pytest renders frame arguments and `--showlocals` values through `saferepr`, which cuts any repr over 240 characters to `head...tail`. Assertion diffs on long strings also cut the text ("Skipping N identical leading characters"). When the cut falls inside a registered value, the remaining fragment no longer equals the value, so `str.replace` misses it and the fragment is printed.

Reproduced with a `headers` dict argument containing `Cookie: triggarr_session=<value>`. The traceback printed `'Cookie': 'triggarr_session=S3cr3tValueA...yyyy'`, which is a prefix of the value. Nothing in the suite passes such a long container today: `context.add_cookies([...])` reprs come to about 170 characters. However, Playwright's internal frames (`params` dicts) and long headers or bodies are plausible. The FIX7 evidence ("registered value 0 times") checked only for whole-value matches.
**Fix:** Take one of these steps, or combine them:
(a) In `redact`, also replace any prefix or suffix of a registered value at least 8 characters long that sits next to `...` (the `saferepr` cut marker).
(b) Recommended: for the browser and compat jobs, run with `--tb=short` (no `funcargs`), so plain-argument reprs are not printed at all and redaction is the second defence rather than the only one.

Add a regression test with a value that straddles the 240-character cut.

## Info

### IN-01: The unit test imports a private pytest module

**File:** `tests/test_e2e_secret_hygiene.py:94`
**Issue:** `from _pytest._code import ExceptionInfo` is private API. `pytest.ExceptionInfo` is the public export of the same class.
**Fix:** `longrepr = pytest.ExceptionInfo.from_current().getrepr(...)`.

### IN-02: The regression tests do not exercise the hook path or the reporter output

**File:** `tests/test_e2e_secret_hygiene.py:89-120`
**Issue:** The tests call `redact_failed_report` on a `SimpleNamespace`. Nothing checks that the conftest hook is wired in, or what the terminal and junit output contain. The forced-failure probe through real pytest, which is the evidence that actually counts, was run by hand and not committed. A future rename, or a reorder of the `registry is not None` guard, would pass these tests. WR-01 and WR-02 are also invisible to these tests.
**Fix:** Add a `pytester`-based test (`pytest_plugins = ["pytester"]`) that writes a conftest importing the hook, forces a failure (and teardown output) containing a registered value, runs with `--junitxml`, and asserts the value is absent from `result.outlines`, the junit file, and the summary line's crash message.

### IN-03: A stray triple blank line in the test module

**File:** `tests/test_e2e_secret_hygiene.py:82-84`
**Issue:** Three blank lines come before `_helper_that_fails`. Ruff passes because E303 is not enabled in stable mode.
**Fix:** Reduce them to two.

## Set aside (needs ruling)

### SA-01: Captured output of passing tests (`-rP`/`-rA`, `junit_logging=all`)

**Where:** `tests/e2e/conftest.py:265-266`
**Why excluded:** CI runs the browser and compat suites with `-q` and the default `junit_logging=no`, so passing-test sections are never printed or written today. WR-02's fix would cover this anyway.
**Effect if left as is:** If someone adds `-rA` or `junit_logging` to these jobs later, captured stdout or logs of passing tests would be printed unredacted.
**Needs:** A ruling. Either accept the risk given current CI flags, or fold it into WR-02.

### SA-02: Traceback of an xfail test (`--xfail-tb`)

**Where:** `tests/e2e/conftest.py:265`
**Why excluded:** No test in `tests/e2e` or `tests/compat` uses `xfail`, and CI does not pass `--xfail-tb`. An xfailed report has `outcome == "skipped"`, so it is skipped here even though it still carries the exception's `longrepr`.
**Effect if left as is:** If an xfail marker and `--xfail-tb` were both added, the xfail traceback would be printed unredacted.
**Needs:** A ruling. Accept, or also redact when `hasattr(report, "wasxfail")`.

---

_Reviewed: 2026-12-08T02:07:55Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-08)

- **WR-01, WR-02, WR-03:** fixed in `70a87afc`. The redacted failure keeps a redacted error line (`reprcrash`), the captured sections of every report are redacted, and value pieces cut at `...` are removed. A new end-to-end test runs a forced failure through real pytest with `CI=true`. It checks the terminal and the JUnit file for whole and cut values, the teardown section, the one-line summary and the JUnit `message`. It fails on the previous hook (`980e484f`) and passes now. Full suite: 5142 passed, 1 skipped. Docker reset, password-change, API-key and nginx host-rewrite tests: 12 passed.
- **IN-01, IN-03:** fixed in the same edit (public `pytest.ExceptionInfo`; blank lines). **IN-02:** fixed by the end-to-end test above.
- **SA-01 (captured output of passing tests under `-rA`/`-rP` or `junit_logging=all`):** covered by the WR-02 fix, which redacts every report's sections.
- **SA-02 (an `xfail` traceback under `--xfail-tb`):** not applicable today. No test in these suites uses `xfail`, and CI does not pass `--xfail-tb`. Backlogged as a note; raised with the owner in the round summary.

## Paired Codex pass on 464f42a5 (contract run, pre-merge a1, local checkpoint)

- **Status:** INCOMPLETE on `464f42a52d1bf86fb2068d5301d82c7d571b6c8a` (base `6212e471`), trusted mode. It self-declared incomplete: plans 95-04..95-18 were not fully inspected. Evidence: `codex/464f42a52d1b-pre-merge-a1.*`; the transcript is withheld. An earlier launch with the PR URL was refused before it ran (the PR head was still `b4c6bb90`), so no attempt was used.
- **`codex:464f42a52d1b:a1:F001` (medium, reproduced): throwaway passwords passed as plain helper arguments print in failure tracebacks.** Owner decision 2026-12-08: fix it at one choke point. Fixed in `980e484f` (the makereport hook redacts failing reports) and hardened in `70a87afc` (FIX7).
- **`codex:464f42a52d1b:a1:F002` (low): the 95-03-PLAN form-login status expectation.** This is the same item as `codex:b4c6bb903185:a1:F001`, which is already backlogged. Duplicate.
- **The automatic retry (a2) was not run on `464f42a5`:** the owner chose to fix F001, so the head moved. Codex runs fresh on the new head.
