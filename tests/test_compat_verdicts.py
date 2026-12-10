"""Consistency checks for the compatibility matrix record.

The matrix verdicts are a compatibility claim, so they must not drift from the tests that back them, from the
owner's decisions, from the fix-routing record, from the expected-failure markers or from the CI gates. These
tests read the records as text and check them against each other. Nothing here needs Docker.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

from tests.harness.fix_routing import Row, check_routing, pending_reclassifications
from tests.test_boundary_verdicts import EVIDENCE_RE, PROJECT_ROOT, _single

BASELINE = "7e5175ecbb3c0eb8fc83cb33aa8ca102c5ea3e67"
MATRIX_ROWS = (
    "direct", "nginx", "nginx-host-rewrite", "swag-style", "swag-style-custom-port",
    "traefik", "caddy", "subpath-nginx", "subpath-traefik", "subpath-caddy",
)  # fmt: skip
CLIENT_GROUPS = ("api-key", "basic", "cycle-during-burst", "browser-flows-legacy-hash")
OUTCOMES = {"passes", "documented-setting", "reproduced"}
CLASSES = {"passes", "documented-setting", "fix-here", "owner"}
COLUMNS = ("row", "check", "outcome", "evidence", "klass", "resolution")
FIXED_RESOLUTION_RE = re.compile(r"^fixed \([0-9a-f]{7,40}, plan 95-\d\d\)")
FIX_PLAN_FILE_RE = re.compile(r"^95-(\d\d)-PLAN\.md$")
BOUNDARY_RE = re.compile(
    r"^PRE_MERGE_BOUNDARY: plans 95-01 to 95-12 and (no fix plan|fix plans (95-\d\d(?:, 95-\d\d)*))$"
)
MARKER_FILES = (
    "tests/compat/**/*.py",
    "tests/e2e/test_legacy_hash.py",
    "tests/e2e/test_password_change_reset.py",
    "tests/test_compat_regressions.py",
)
ITEM_ID_RE = re.compile(r"\b(?:M\d{2}|R\d+[a-c]?)\b")


def _matrix_path() -> Path:
    return _single(".planning/**/95-MATRIX-VERDICTS.md")


def _phase_dir() -> Path:
    return _matrix_path().parent


def _matrix_text() -> str:
    return _matrix_path().read_text(encoding="utf-8")


def _read(name: str) -> str:
    return _single(f".planning/**/{name}").read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The body of the `## <heading>` section, up to the next `## ` heading ('' when absent)."""
    match = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
    return match.group(1) if match else ""


def _verdict_rows() -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    for line in _section(_matrix_text(), "Verdicts").splitlines():
        if not line.startswith("| ") or line.startswith("| Row ") or line.startswith("|--"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        assert len(cells) == len(COLUMNS), f"verdict line has {len(cells)} cells, expected {len(COLUMNS)}: {line[:50]}"
        row = dict(zip(COLUMNS, cells, strict=True))
        assert row["row"] not in rows, f"row {row['row']} appears twice"
        rows[row["row"]] = row
    return rows


def _fix_plan_ids(plan_names: list[str]) -> list[str]:
    """Fix plan ids (95-15 upward) among the given plan file names, in number order."""
    numbers = sorted(int(m.group(1)) for n in plan_names if (m := FIX_PLAN_FILE_RE.match(n)) and int(m.group(1)) >= 15)
    return [f"95-{n:02d}" for n in numbers]


def _boundary_problem(record_text: str, plan_names: list[str]) -> str | None:
    """Why the boundary line does not name exactly the fix plans on disk, or None."""
    lines = [ln for ln in record_text.splitlines() if ln.startswith("PRE_MERGE_BOUNDARY:")]
    if len(lines) != 1:
        return f"expected one PRE_MERGE_BOUNDARY line, found {len(lines)}"
    match = BOUNDARY_RE.match(lines[0])
    if not match:
        return f"PRE_MERGE_BOUNDARY line has the wrong shape: {lines[0]!r}"
    named = [] if match.group(1) == "no fix plan" else match.group(2).split(", ")
    on_disk = _fix_plan_ids(plan_names)
    if named != on_disk:
        return f"boundary line names {named}, the phase directory has fix plans {on_disk}"
    return None


# --- the matrix table ---------------------------------------------------------------------------------------


def test_matrix_has_every_row_and_client_group():
    rows = _verdict_rows()
    missing = [r for r in (*MATRIX_ROWS, *CLIENT_GROUPS) if r not in rows]
    assert not missing, f"matrix rows missing: {missing}"


def test_every_outcome_and_class_is_an_allowed_value():
    for row_id, row in _verdict_rows().items():
        assert row["outcome"] in OUTCOMES, f"{row_id}: outcome {row['outcome']!r}"
        assert row["klass"] in CLASSES, f"{row_id}: class {row['klass']!r}"


def test_every_evidence_entry_resolves_to_a_real_test_function():
    text = _matrix_text()
    entries = set(EVIDENCE_RE.findall(text))
    assert entries, "the matrix record names no tests"
    for entry in sorted(entries):
        path_part, name = entry.split("::")
        path = PROJECT_ROOT / path_part
        assert path.is_file(), f"evidence file does not exist: {path_part}"
        assert re.search(rf"def {re.escape(name)}\(", path.read_text(encoding="utf-8")), (
            f"evidence names {name}, which is not defined in {path_part}"
        )


def test_every_non_reproduced_row_has_evidence():
    for row_id, row in _verdict_rows().items():
        assert EVIDENCE_RE.search(row["evidence"]), f"{row_id} names no tests/<file>.py::test_<name> evidence"


def test_baseline_line_is_present():
    assert f"PHASE95_BASELINE: {BASELINE}" in _matrix_text().splitlines()


def test_reproduced_rows_end_fixed_or_sent_to_the_owner():
    for row_id, row in _verdict_rows().items():
        if row["outcome"] == "reproduced":
            assert FIXED_RESOLUTION_RE.match(row["resolution"]) or row["resolution"].startswith("sent to owner"), (
                f"{row_id}: resolution {row['resolution']!r}"
            )


def test_owner_items_are_not_described_as_serious():
    for row_id, row in _verdict_rows().items():
        if row["klass"] == "owner" or row["resolution"].startswith("sent to owner"):
            reasoning = row["check"].lower().replace("not exploitable", "")
            assert "exploitable" not in reasoning, f"{row_id}: an owner item calls itself exploitable"
            assert "blocks sign-in" not in reasoning, f"{row_id}: an owner item calls itself sign-in-blocking"


# --- the owner decisions ------------------------------------------------------------------------------------


def test_owner_decisions_are_closed_and_valid():
    decisions = _read("95-OWNER-DECISIONS.md")
    assert "M_PENDING" not in decisions
    assert "pending-fix" not in decisions
    assert "trust-forwarded-host" not in decisions
    match = re.search(r"^HOST_REWRITE_DEFAULT: (\S+)$", decisions, flags=re.M)
    assert match, "HOST_REWRITE_DEFAULT line missing"
    assert match.group(1) in {"document-setting", "works-by-default"}


# --- the fix routing record ---------------------------------------------------------------------------------


def _real_rows() -> dict[str, Row]:
    return {
        row_id: Row(klass=row["klass"], resolution=row["resolution"])
        for row_id, row in _verdict_rows().items()
        if re.fullmatch(r"M\d\d|R\d+[a-c]?", row_id)
    }


def _summary_first_lines() -> dict[str, str]:
    return {
        p.name[:5]: (p.read_text(encoding="utf-8").splitlines() or [""])[0]
        for p in sorted(_phase_dir().glob("95-[0-9][0-9]-SUMMARY.md"))
    }


def test_fix_gate_passed_and_every_routed_item_has_an_accepted_end_state():
    routing = _read("95-FIX-ROUTING.md")
    assert re.search(r"^FIX_GATE: passed\b", routing, flags=re.M), "FIX_GATE: passed is missing"
    assert pending_reclassifications(routing) == ()
    problems = check_routing(routing, _read("95-OWNER-DECISIONS.md"), _real_rows(), _summary_first_lines())
    assert problems == []


def _made_up_entry(item: str, why: str) -> str:
    return f"FIX_PLAN_NEEDED: {item} large\nWHY: {why}\nTEST: tests/x.py::t\nFILES: triggarr/x.py\nMIRROR: none\n"


def _made_up_reclassified(item: str, why: str) -> str:
    return (
        _made_up_entry(item, why)
        + f"RECLASSIFY: {item} owner (stopped plan 95-19)\nFOUND: larger than planned.\n"
        + f"RECLASSIFIED: {item} backlog (owner decision 2026-12-07, stopped plan 95-19)\n"
    )


_STOPPED_SUMMARY = {"95-19": "STOPPED: M21 reclassified to owner; no fix made"}
_OWNER_ROW = {"M21": Row(klass="owner", resolution="sent to owner (backlog, 2026-12-07)")}


def test_routing_negative_control_unresolved_id_is_reported():
    routing = _made_up_entry("M21", "small contained fix")
    problems = check_routing(routing, "", {"M21": Row(klass="fix-here", resolution="-")}, {})
    assert problems and "M21" in problems[0]


def test_routing_negative_control_owner_backlog_with_decision_line_is_accepted():
    routing = _made_up_reclassified("M21", "small contained fix")
    assert check_routing(routing, "M_DECISION: M21 backlog\n", _OWNER_ROW, _STOPPED_SUMMARY) == []


def test_routing_negative_control_missing_decision_line_is_reported():
    routing = _made_up_reclassified("M21", "small contained fix")
    problems = check_routing(routing, "", _OWNER_ROW, _STOPPED_SUMMARY)
    assert any("M_DECISION: M21 backlog" in p for p in problems)


@pytest.mark.parametrize("why", ["exploitable", "blocks sign-in in a supported setup"])
def test_routing_negative_control_serious_item_never_goes_to_the_backlog(why):
    routing = _made_up_reclassified("M21", why)
    problems = check_routing(routing, "M_DECISION: M21 backlog\n", _OWNER_ROW, _STOPPED_SUMMARY)
    assert any("mandatory fix" in p for p in problems)


def test_routing_backlog_ids_are_listed_as_sent_and_never_name_the_stopped_plan_as_a_fix():
    routing = _read("95-FIX-ROUTING.md")
    text = _matrix_text()
    fixed_section = _section(text, "Fixed in this phase (D-02)")
    sent_section = _section(text, "Sent to the owner (D-02)")
    rows = _verdict_rows()
    for match in re.finditer(r"^RECLASSIFIED: (\S+) backlog \(.*stopped plan (95-\d\d)\)$", routing, flags=re.M):
        item, stopped_plan = match.group(1), match.group(2)
        assert item in sent_section, f"{item} is closed by the owner but not listed under Sent to the owner"
        assert item not in fixed_section, f"{item} is closed by the owner but listed under Fixed in this phase"
        row = rows[item]
        for cell in (row["evidence"], row["resolution"]):
            assert not _names_stopped_plan_as_fix(cell, stopped_plan), (
                f"{item}: stopped plan {stopped_plan} named as a fixing plan"
            )


def _names_stopped_plan_as_fix(cell: str, stopped_plan: str) -> bool:
    """True when ``cell`` names ``stopped_plan`` anywhere except the history wording plan 95-09 requires in a
    backlog resolution ("after plan 95-NN stopped"), which records that the plan stopped, not that it fixed."""
    return stopped_plan in cell.replace(f"after plan {stopped_plan} stopped", "")


def test_stopped_plan_history_wording_is_not_a_fix_claim():
    resolution = "sent to owner (backlog, 2026-12-07, after plan 95-19 stopped)"
    assert not _names_stopped_plan_as_fix(resolution, "95-19")


def test_stopped_plan_named_as_fixing_plan_is_caught():
    assert _names_stopped_plan_as_fix("fixed in plan 95-19", "95-19")
    assert _names_stopped_plan_as_fix("tests/x.py::test_m21 (95-19)", "95-19")
    assert _names_stopped_plan_as_fix("sent to owner (backlog, after plan 95-19 stopped); fixed by 95-19", "95-19")


def test_routing_consistency_accepts_the_plan_required_backlog_resolution(monkeypatch):
    """Positive control: a backlog record written exactly as plan 95-09 prescribes passes the consistency test."""
    resolution = "sent to owner (backlog, 2026-12-07, after plan 95-19 stopped)"
    routing = _made_up_reclassified("M21", "small contained fix")
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "_read", lambda name: routing)
    monkeypatch.setattr(
        module, "_matrix_text", lambda: "## Fixed in this phase (D-02)\nnone\n## Sent to the owner (D-02)\nM21\n"
    )
    monkeypatch.setattr(
        module, "_verdict_rows", lambda: {"M21": {"evidence": "tests/x.py::test_m21", "resolution": resolution}}
    )
    test_routing_backlog_ids_are_listed_as_sent_and_never_name_the_stopped_plan_as_a_fix()


# --- markers and CI gates -----------------------------------------------------------------------------------


def _xfail_markers() -> list[tuple[str, str]]:
    """Every pytest.mark.xfail call as (file name, source text), found in the syntax tree so docstrings and
    comments never count."""
    found: list[tuple[str, str]] = []
    for pattern in MARKER_FILES:
        for path in sorted(PROJECT_ROOT.glob(pattern)):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "xfail":
                    found.append((path.name, ast.unparse(node)))
    return found


def test_every_expected_failure_marker_is_strict_names_an_id_and_has_an_owner_decision():
    decisions = _read("95-OWNER-DECISIONS.md").splitlines()
    for name, call in _xfail_markers():
        assert "strict=True" in call, f"{name}: every xfail marker must be strict: {call}"
        ids = ITEM_ID_RE.findall(call)
        assert ids, f"{name}: xfail reason names no id: {call}"
        for item in ids:
            assert f"M_DECISION: {item} backlog" in decisions, f"{name}: {item} has a marker but no backlog decision"


def test_expected_failures_file_and_ci_gates_agree_with_the_markers():
    ci = (PROJECT_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    registry = PROJECT_ROOT / "tests/expected-failures.json"
    markers = _xfail_markers()
    if not markers:
        assert not registry.exists(), "tests/expected-failures.json exists but no marker does"
        assert "junit_gate.py" not in ci, "ci.yml runs junit_gate.py but no expected failure exists"
        return
    assert registry.exists(), "a marker exists but tests/expected-failures.json does not"
    listed = json.dumps(json.loads(registry.read_text(encoding="utf-8")))
    for _name, call in markers:
        for item in ITEM_ID_RE.findall(call):
            assert item in listed, f"{item} has a marker but is not in tests/expected-failures.json"
    assert "junit_gate.py" in ci, "markers exist but ci.yml never runs junit_gate.py"


# --- the end of the phase's pre-merge work ------------------------------------------------------------------


def test_boundary_line_names_exactly_the_fix_plans_in_the_phase_directory():
    names = [p.name for p in _phase_dir().glob("95-[0-9][0-9]-PLAN.md")]
    assert _boundary_problem(_matrix_text(), names) is None


def test_boundary_scope_negative_controls():
    line = "PRE_MERGE_BOUNDARY: plans 95-01 to 95-12 and fix plans 95-15, 95-16\n"
    plans = ["95-12-PLAN.md", "95-15-PLAN.md", "95-16-PLAN.md"]
    assert _boundary_problem(line, plans) is None
    assert _boundary_problem(line, [*plans, "95-17-PLAN.md"]) is not None, "a fix plan the line omits must fail"
    assert _boundary_problem(line, plans[:2]) is not None, "a fix plan that does not exist must fail"
    assert _boundary_problem("PRE_MERGE_BOUNDARY: plans 95-01 to 95-12 and no fix plan\n", plans) is not None
    assert _boundary_problem("PRE_MERGE_BOUNDARY: plans 95-01 to 95-12 and no fix plan\n", ["95-12-PLAN.md"]) is None
    assert _boundary_problem("nothing here\n", plans) is not None


def test_fix_plans_are_numbered_from_15_upward():
    assert _fix_plan_ids(["95-13-PLAN.md", "95-14-PLAN.md", "95-15-PLAN.md", "95-20-PLAN.md"]) == ["95-15", "95-20"]


def test_record_does_not_claim_the_phase_is_finished():
    text = _matrix_text()
    lines = text.splitlines()
    assert "COMPAT-04: open" in lines
    assert any(ln.startswith("PRE_MERGE_BOUNDARY:") for ln in lines)
    assert not re.search(r"phase 95 is (finished|complete)|COMPAT-04: (done|complete|verified)", text, flags=re.I)


def test_record_keeps_the_standing_phase_execution_review_still_due():
    text = _matrix_text()
    assert "PHASE_EXECUTION_REVIEW: after plan 95-14" in text.splitlines()
    assert not re.search(r"single code review|only code review|final code review", text, flags=re.I)
