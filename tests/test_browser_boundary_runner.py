"""Unit tests for the three-engine evidence runner: the D-06 fallback rules, the junit gate and the smoke mode."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.browser_boundary import run_engines
from tests.browser_boundary.engines import ENGINES, EXPECTED_TESTS
from tests.browser_boundary.run_engines import check_junit, plan_run

ALL_UP: dict[str, str | None] = {"chromium": None, "firefox": None, "webkit": None}
COMPAT = "COMPAT-01 (browser flows on the built image, run in webkit)"


def _junit(cases: dict[str, int], *, extra: str = "") -> str:
    """Passing cases for the first ``n`` expected tests in each engine."""
    body = "".join(
        f'<testcase classname="t" name="{name}[{engine}]"/>'
        for engine, n in cases.items()
        for name in EXPECTED_TESTS[:n]
    )
    return f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{body}{extra}</testsuite></testsuites>'


def test_plan_all_available_runs_everything():
    assert plan_run(ALL_UP, {}) == (ENGINES, [])


def test_plan_recorded_unavailable_engine_is_skipped_without_problem():
    avail = {**ALL_UP, "webkit": "launch failed (Error)"}
    engines, problems = plan_run(avail, {"webkit": COMPAT})
    assert engines == ("chromium", "firefox")
    assert problems == []


def test_plan_unrecorded_unavailable_engine_is_a_problem_with_the_procedure():
    avail = {**ALL_UP, "firefox": "install failed (exit 1)"}
    _, problems = plan_run(avail, {})
    text = "\n".join(problems)
    assert "firefox" in text
    assert "ENGINES_WITHOUT_CI_EVIDENCE" in text
    assert "needs deployment evidence" in text


def test_plan_available_but_recorded_engine_is_stale():
    _, problems = plan_run(ALL_UP, {"webkit": COMPAT})
    assert any("stale" in p and "webkit" in p for p in problems)


def test_plan_recorded_value_needs_a_compat_id():
    avail = {**ALL_UP, "webkit": "launch failed (Error)"}
    _, problems = plan_run(avail, {"webkit": "later"})
    assert any("COMPAT" in p for p in problems)


def test_plan_recorded_key_must_be_a_known_engine():
    _, problems = plan_run(ALL_UP, {"edge": COMPAT})
    assert any("edge" in p for p in problems)


def test_plan_with_no_engine_is_never_green():
    avail = {e: "launch failed (Error)" for e in ENGINES}
    recorded = {e: f"COMPAT-01 ({e})" for e in ENGINES}
    engines, problems = plan_run(avail, recorded)
    assert engines == ()
    assert problems


_ALL = len(EXPECTED_TESTS)


def test_junit_complete_run_has_no_problems():
    assert check_junit(_junit({"chromium": _ALL, "firefox": _ALL}), ("chromium", "firefox"), EXPECTED_TESTS) == []


def test_expected_tests_are_exactly_the_suite_tests():
    """Adding, renaming or removing a boundary test must update EXPECTED_TESTS, or evidence would drift."""
    source = (Path(run_engines.__file__).parent / "test_browser_boundary.py").read_text()
    names = [
        node.name
        for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
    ]
    assert sorted(names) == sorted(EXPECTED_TESTS)
    assert len(set(EXPECTED_TESTS)) == len(EXPECTED_TESTS)


def test_junit_missing_one_distinct_test_is_a_problem_even_with_enough_passes():
    """Greptile 4764909830: six passing cases are not evidence when the seventh test never ran."""
    dropped = EXPECTED_TESTS[-1]
    extra = f'<testcase classname="t" name="{EXPECTED_TESTS[0]}[chromium]"/>'
    problems = check_junit(_junit({"chromium": _ALL - 1}, extra=extra), ("chromium",), EXPECTED_TESTS)
    assert any(dropped in p and "chromium" in p for p in problems)


def test_evidence_run_drops_an_inherited_pytest_addopts_filter(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k not framed")
    calls, _ = _capture(monkeypatch, junit=_junit({e: _ALL for e in ENGINES}))
    assert run_engines.main(["--junitxml", str(tmp_path / "r.xml")]) == 0
    _, env = calls[0]
    assert "PYTEST_ADDOPTS" not in env


@pytest.mark.parametrize(
    "extra",
    [
        '<testcase name="test_s[chromium]"><skipped message="s"/></testcase>',
        '<testcase name="test_f[chromium]"><failure message="f"/></testcase>',
        '<testcase name="test_e[chromium]"><error message="e"/></testcase>',
    ],
)
def test_junit_skip_failure_or_error_is_a_problem(extra):
    junit = _junit({"chromium": _ALL, "firefox": _ALL}, extra=extra)
    assert check_junit(junit, ("chromium", "firefox"), EXPECTED_TESTS)


def test_junit_too_few_cases_for_one_engine_is_a_problem():
    problems = check_junit(_junit({"chromium": _ALL, "firefox": _ALL - 1}), ("chromium", "firefox"), EXPECTED_TESTS)
    assert any("firefox" in p for p in problems)


def test_junit_cases_of_an_unrequested_engine_do_not_count():
    problems = check_junit(_junit({"chromium": _ALL, "webkit": _ALL}), ("chromium", "firefox"), EXPECTED_TESTS)
    assert any("firefox" in p for p in problems)


def _capture(monkeypatch, *, probe_result=None, junit: str | None = None, code: int = 0):
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_pytest(args: list[str], env: dict[str, str]) -> int:
        calls.append((args, env))
        if junit is not None and "--junitxml" in args:
            Path(args[args.index("--junitxml") + 1]).write_text(junit)
        return code

    probes: list[str] = []

    def fake_probe(engine: str, *, install: bool) -> str | None:
        probes.append(engine)
        return (probe_result or {}).get(engine)

    monkeypatch.setattr(run_engines, "run_pytest", fake_pytest)
    monkeypatch.setattr(run_engines, "probe", fake_probe)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return calls, probes


def test_smoke_runs_chromium_only_and_says_so(monkeypatch, capsys):
    calls, probes = _capture(monkeypatch)
    assert run_engines.main(["--smoke"]) == 0
    args, env = calls[0]
    assert args.count("--browser") == 1 and args[args.index("--browser") + 1] == "chromium"
    assert "-x" in args
    assert "TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET" in env
    assert probes == []
    assert "SMOKE ONLY" in capsys.readouterr().out


def test_evidence_run_passes_with_a_complete_junit(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET", "1")
    calls, _ = _capture(monkeypatch, junit=_junit({e: _ALL for e in ENGINES}))
    assert run_engines.main(["--junitxml", str(tmp_path / "r.xml")]) == 0
    args, env = calls[0]
    assert "TRIGGARR_BROWSER_BOUNDARY_ALLOW_SUBSET" not in env
    assert env["TRIGGARR_BROWSER_BOUNDARY"] == "1"
    assert args[args.index("--tracing") + 1] == "off"
    assert args[args.index("--screenshot") + 1] == "off"
    assert args[args.index("--video") + 1] == "off"
    assert [args[i + 1] for i, a in enumerate(args) if a == "--browser"] == list(ENGINES)
    assert f"chromium: evidence ({_ALL} passed)" in capsys.readouterr().out


def test_evidence_run_fails_on_a_plan_problem_even_if_pytest_would_pass(monkeypatch, tmp_path):
    calls, _ = _capture(monkeypatch, probe_result={"webkit": "launch failed (Error)"})
    assert run_engines.main(["--junitxml", str(tmp_path / "r.xml")]) != 0
    assert calls == []


def test_evidence_run_fails_when_junit_is_incomplete(monkeypatch, tmp_path):
    _capture(monkeypatch, junit=_junit({"chromium": _ALL, "firefox": _ALL, "webkit": 3}))
    assert run_engines.main(["--junitxml", str(tmp_path / "r.xml")]) != 0


def test_runner_source_has_no_shell_and_no_outside_fallback_record():
    lines = [ln for ln in Path(run_engines.__file__).read_text().splitlines() if not ln.strip().startswith("#")]
    assert not [ln for ln in lines if "shell=True" in ln]
    env_reads = [ln for ln in lines if "environ" in ln or "getenv" in ln]
    assert not [ln for ln in env_reads if "WITHOUT" in ln or "UNAVAILABLE" in ln]
