"""Run the boundary suite in every engine that must have evidence and enforce the D-06 fallback rules.

Evidence mode (default): probe each engine, compare with the committed ``ENGINES_WITHOUT_CI_EVIDENCE``
record, run the suite, and require a complete junit result. Smoke mode (``--smoke``): Chromium only, for
iteration, never evidence.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

from tests.browser_boundary.engines import ENGINES, ENGINES_WITHOUT_CI_EVIDENCE, EXPECTED_TESTS

_COMPAT_ID = re.compile(r"COMPAT-0\d")
_SUITE = "tests/browser_boundary"
_CAPTURE_OFF = ("--tracing", "off", "--screenshot", "off", "--video", "off")
_SMOKE_BANNER = "SMOKE ONLY: not D-06 evidence"

_PROCEDURE = (
    "To record the engine instead: add it to ENGINES_WITHOUT_CI_EVIDENCE in tests/browser_boundary/engines.py "
    "with the Phase 95 check that will settle it (COMPAT-01 (browser flows on the built image, run in <engine>)), "
    "change the affected verdict rows (R1, R5, R6a) to 'needs deployment evidence', and commit. "
    "A one-off install or network error is not a reason to record an engine: re-run the job."
)


def plan_run(availability: dict[str, str | None], recorded: dict[str, str]) -> tuple[tuple[str, ...], list[str]]:
    """Decide which engines to run and which problems stop the job.

    ``availability[engine]`` is None when the engine runs, otherwise a short reason.
    """
    problems: list[str] = []
    for engine, check in recorded.items():
        if engine not in ENGINES:
            problems.append(f"ENGINES_WITHOUT_CI_EVIDENCE names unknown engine {engine!r}.")
        elif not _COMPAT_ID.search(check):
            problems.append(f"ENGINES_WITHOUT_CI_EVIDENCE[{engine!r}] must name a Phase 95 COMPAT-0N check.")

    to_run: list[str] = []
    for engine in ENGINES:
        reason = availability.get(engine, "not probed")
        if reason is None:
            if engine in recorded:
                problems.append(
                    f"{engine} runs again but is still in ENGINES_WITHOUT_CI_EVIDENCE: the record is stale. "
                    "Remove it and re-derive the verdict rows that depended on it."
                )
            else:
                to_run.append(engine)
        elif engine not in recorded:
            problems.append(
                f"{engine} cannot run ({reason}) and is not in ENGINES_WITHOUT_CI_EVIDENCE. "
                f"Evidence must not be lost silently: its verdict rows would stay at 'needs deployment evidence'. "
                f"{_PROCEDURE}"
            )
    if not to_run:
        problems.append("No browser engine ran: a run without any browser evidence is never green.")
    return tuple(to_run), problems


def _cases(xml_text: str) -> list[ET.Element]:
    return list(ET.fromstring(xml_text).iter("testcase"))  # noqa: S314 - the file is pytest's own output


def _outcome(case: ET.Element) -> str:
    for tag in ("skipped", "failure", "error"):
        if case.find(tag) is not None:
            return tag
    return "passed"


def passed_counts(xml_text: str, engines: Sequence[str]) -> dict[str, int]:
    counts = dict.fromkeys(engines, 0)
    for case in _cases(xml_text):
        name = case.get("name", "")
        for engine in engines:
            if name.endswith(f"[{engine}]") and _outcome(case) == "passed":
                counts[engine] += 1
    return counts


def check_junit(xml_text: str, engines: Sequence[str], expected_tests: Sequence[str]) -> list[str]:
    """Problems with a junit result: any skip, failure or error, or an expected test that did not pass in an engine."""
    cases = _cases(xml_text)
    problems = [f"{case.get('name')}: {_outcome(case)}" for case in cases if _outcome(case) != "passed"]
    passed = {case.get("name", "") for case in cases if _outcome(case) == "passed"}
    for engine in engines:
        missing = [name for name in expected_tests if f"{name}[{engine}]" not in passed]
        if missing:
            problems.append(f"{engine}: expected tests did not pass: {', '.join(missing)}.")
    return problems


def probe(engine: str, *, install: bool) -> str | None:
    """None when the engine installs (if asked) and launches; otherwise a short reason."""
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}")
    if install:
        done = subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", engine], check=False)
        if done.returncode != 0:
            return f"install failed (exit {done.returncode})"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = getattr(p, engine).launch()
            try:
                browser.new_page().goto("about:blank")
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - any launch failure means "cannot run"; the cause is printed
        print(f"{engine}: launch error: {exc}", file=sys.stderr)
        return f"launch failed ({type(exc).__name__})"
    return None


def run_pytest(args: list[str], env: dict[str, str]) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", *args], env=env, check=False).returncode


def _emit(lines: list[str]) -> None:
    for line in lines:
        print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")


def _smoke() -> int:
    print(_SMOKE_BANNER)
    env = {**os.environ, "TRIGGARR_BROWSER_BOUNDARY": "1", "TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET": "1"}
    args = [_SUITE, "-q", "-x", "-p", "no:cacheprovider", "--browser", "chromium", *_CAPTURE_OFF]
    code = run_pytest(args, env)
    print(_SMOKE_BANNER)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-with-deps", action="store_true", help="install each engine and its system packages")
    parser.add_argument("--junitxml", default="browser-boundary.xml")
    parser.add_argument("--smoke", action="store_true", help="Chromium only, for iteration; never evidence")
    options = parser.parse_args(argv)
    if options.smoke:
        return _smoke()

    availability = {engine: probe(engine, install=options.install_with_deps) for engine in ENGINES}
    engines, problems = plan_run(availability, ENGINES_WITHOUT_CI_EVIDENCE)
    if problems:
        _emit([f"PROBLEM: {p}" for p in problems])
        return 1

    # An inherited PYTEST_ADDOPTS could deselect tests (-k, --deselect); evidence runs exactly the suite.
    env = {k: v for k, v in os.environ.items() if k not in ("TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET", "PYTEST_ADDOPTS")}
    env["TRIGGARR_BROWSER_BOUNDARY"] = "1"
    args = [_SUITE, "-q", "-p", "no:cacheprovider"]
    for engine in engines:
        args += ["--browser", engine]
    args += [*_CAPTURE_OFF, "--junitxml", options.junitxml]
    code = run_pytest(args, env)

    junit_path = Path(options.junitxml)
    if not junit_path.is_file():
        _emit([f"PROBLEM: no junit result at {options.junitxml}"])
        return 1
    xml_text = junit_path.read_text(encoding="utf-8")
    junit_problems = check_junit(xml_text, engines, EXPECTED_TESTS)
    counts = passed_counts(xml_text, engines)
    lines = []
    for engine in ENGINES:
        if engine in engines:
            lines.append(f"{engine}: evidence ({counts[engine]} passed)")
        else:
            lines.append(f"{engine}: NO CI EVIDENCE, recorded, settled by {ENGINES_WITHOUT_CI_EVIDENCE[engine]}")
    lines += [f"PROBLEM: {p}" for p in junit_problems]
    _emit(lines)
    return 0 if code == 0 and not junit_problems else 1


if __name__ == "__main__":
    sys.exit(main())
