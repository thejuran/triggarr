"""Consistency checks for the boundary review verdict table.

The table is a security claim, so it must not drift from the tests that back it. These tests read the
verdict file and the owner-decision file as text and check them against the test sources and the browser
engine record. Browser test modules are read, never imported.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.browser_boundary.engines import ENGINES, ENGINES_WITHOUT_CI_EVIDENCE

PROJECT_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_IDS = [
    "R1", "R1b", "R2a", "R2b", "R3", "R4a", "R4b", "R4c", "R5",
    "R6a", "R6b", "R6c", "R7", "R8", "R9", "R10", "R11",
]  # fmt: skip
OPTIONAL_IDS = {"R12"}
VERDICTS = {"reproduced", "ruled out", "needs deployment evidence"}
BROWSER_ROWS = ("R1", "R5", "R6a")
EVIDENCE_RE = re.compile(r"tests/[\w/]+\.py::test_\w+")
COMPAT_RE = re.compile(r"COMPAT-0[1-4]")
FIX_PLAN_RE = re.compile(r"\b(?:94-(?:0[6-9]|1[0-2])|95-(?:1[5-9]|[2-9]\d))\b")
PLAN_ID_RE = re.compile(r"\b9[45]-\d\d\b")
PHASE95_DECISION_PLAN_RE = re.compile(r"\b95-0[89]\b")
HASH_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
BOUNDARY_TESTS = (
    "tests/test_boundary_*.py",
    "tests/test_basic_rate_limit.py",
)
COLUMNS = ("row", "item", "verdict", "evidence", "settled_by", "resolution")


def _single(pattern: str) -> Path:
    matches = sorted(PROJECT_ROOT.glob(pattern))
    assert len(matches) == 1, (
        f"expected exactly one file matching {pattern} (the glob keeps working if the phase "
        f"directory is archived), found {len(matches)}"
    )
    return matches[0]


def _rows() -> dict[str, dict[str, str]]:
    text = _single(".planning/**/94-VERDICTS.md").read_text(encoding="utf-8")
    rows: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        if not re.match(r"\| R\d", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        assert len(cells) == len(COLUMNS), f"verdict row has {len(cells)} cells, expected {len(COLUMNS)}: {line[:60]}"
        row = dict(zip(COLUMNS, cells, strict=True))
        assert row["row"] not in rows, f"row {row['row']} appears twice"
        rows[row["row"]] = row
    return rows


def _evidence(row: dict[str, str]) -> list[str]:
    return EVIDENCE_RE.findall(row["evidence"])


def test_row_ids_are_exactly_the_expected_set():
    ids = list(_rows())
    extra = set(ids) - set(EXPECTED_IDS) - OPTIONAL_IDS
    missing = set(EXPECTED_IDS) - set(ids)
    assert not extra, f"unknown verdict rows: {sorted(extra)}"
    assert not missing, f"missing verdict rows: {sorted(missing)}"


def test_every_verdict_is_an_allowed_value():
    for row_id, row in _rows().items():
        assert row["verdict"] in VERDICTS, f"row {row_id} has verdict {row['verdict']!r}"


def test_every_row_has_evidence_that_resolves_to_a_real_test():
    for row_id, row in _rows().items():
        entries = _evidence(row)
        assert entries, f"row {row_id} names no tests/<file>.py::test_<name> evidence"
        for entry in entries:
            path_part, name = entry.split("::")
            path = PROJECT_ROOT / path_part
            assert path.is_file(), f"row {row_id} evidence file does not exist: {path_part}"
            source = path.read_text(encoding="utf-8")
            assert re.search(rf"def {re.escape(name)}\(", source), (
                f"row {row_id} evidence names {name}, which is not defined in {path_part}"
            )


def test_deployment_evidence_rows_name_a_phase_95_check():
    for row_id, row in _rows().items():
        if row["verdict"] == "needs deployment evidence":
            assert COMPAT_RE.search(row["settled_by"]), f"row {row_id} names no COMPAT-0N check in Settled by"


def _decisions_95_text() -> str:
    """The Phase 95 owner decisions, or an empty text when the file does not exist."""
    matches = sorted(PROJECT_ROOT.glob(".planning/**/95-OWNER-DECISIONS.md"))
    assert len(matches) <= 1, f"expected at most one 95-OWNER-DECISIONS.md, found {len(matches)}"
    return matches[0].read_text(encoding="utf-8") if matches else ""


def _whole_line(text: str, line: str) -> bool:
    return re.search(rf"^{re.escape(line)}$", text, flags=re.M) is not None


def _settlement_problem(row_id: str, row: dict[str, str], decisions_94: str, decisions_95: str) -> str | None:
    """Why a `reproduced` row is not settled, or None when it is.

    A fixed or documented row needs a fixing plan. A row the owner sent to the backlog has no fixing plan, so it
    needs the owner's exact decision line and the plan that recorded it instead.
    """
    resolution = row["resolution"]
    settled_by = row["settled_by"]
    if resolution.startswith(("fixed", "documented")):
        if FIX_PLAN_RE.search(settled_by):
            return None
        return f"row {row_id} names no fixing plan (94-06 to 94-12, or 95-15 and up)"
    if not resolution.startswith("sent to owner"):
        return f"row {row_id} resolution is {resolution!r}"
    if not _whole_line(decisions_94, f"D05_DECISION: {row_id} backlog"):
        return (
            f"row {row_id} was sent to the owner but 94-OWNER-DECISIONS.md lacks the whole line "
            f"D05_DECISION: {row_id} backlog"
        )
    if not PLAN_ID_RE.search(settled_by):
        return f"row {row_id} was sent to the owner but Settled by names no recording plan"
    if "Phase 95" in resolution:
        if not _whole_line(decisions_95, f"M_DECISION: {row_id} backlog"):
            return (
                f"row {row_id} went to the backlog in Phase 95 but 95-OWNER-DECISIONS.md lacks "
                f"M_DECISION: {row_id} backlog"
            )
        if not PHASE95_DECISION_PLAN_RE.search(settled_by):
            return f"row {row_id} Settled by names neither plan 95-08 nor plan 95-09 as the decision's recorder"
    return None


def test_reproduced_rows_name_a_fix_plan():
    decisions_94 = _decisions_text()
    decisions_95 = _decisions_95_text()
    for row_id, row in _rows().items():
        if row["verdict"] == "reproduced":
            problem = _settlement_problem(row_id, row, decisions_94, decisions_95)
            assert problem is None, problem


_BACKLOG_94 = "D05_DECISION: R11 backlog\n"
_BACKLOG_95 = "M_DECISION: R11 backlog\n"


def _settlement_row(resolution: str, settled_by: str) -> dict[str, str]:
    return {"resolution": resolution, "settled_by": settled_by}


_FIXED_RESOLUTION = "fixed (abc1234, plan 95-16)"
_BACKLOG_RESOLUTION = "sent to owner (backlog, 2026-12-06, Phase 95)"


@pytest.mark.parametrize("plan", ["94-08", "95-15", "95-16", "95-18"])
def test_settlement_fixed_row_accepts_a_fixing_plan(plan):
    row = _settlement_row(_FIXED_RESOLUTION, f"{plan}; COMPAT-03")
    assert _settlement_problem("R11", row, "", "") is None


def test_settlement_fixed_row_rejects_a_phase_95_plan_below_15():
    row = _settlement_row(_FIXED_RESOLUTION, "95-08")
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is not None


def test_settlement_fixed_row_without_a_plan_fails_even_with_both_decision_lines():
    row = _settlement_row(_FIXED_RESOLUTION, "COMPAT-03 (nginx with Host rewriting)")
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is not None


def test_settlement_backlog_row_with_both_lines_and_plan_95_08_passes():
    row = _settlement_row(_BACKLOG_RESOLUTION, "COMPAT-03; owner decision, recorded by plan 95-08")
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is None


def test_settlement_backlog_row_decided_after_a_stopped_fix_plan_passes_with_95_09():
    row = _settlement_row(_BACKLOG_RESOLUTION, "COMPAT-03; recorded by plan 95-09")
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is None


@pytest.mark.parametrize("settled_by", ["95-10", "95-15", "COMPAT-03"])
def test_settlement_backlog_row_naming_another_plan_fails(settled_by):
    row = _settlement_row(_BACKLOG_RESOLUTION, settled_by)
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is not None


@pytest.mark.parametrize(
    "decisions_95",
    [
        "",
        "M_DECISION: R11 fix-now\n",
        "M_DECISION: R12 backlog\n",
        "M_DECISION: R11 backlog because it is minor\n",
        "note: M_DECISION: R11 backlog\n",
    ],
)
def test_settlement_backlog_row_needs_the_whole_phase_95_decision_line(decisions_95):
    row = _settlement_row(_BACKLOG_RESOLUTION, "recorded by plan 95-08")
    assert _settlement_problem("R11", row, _BACKLOG_94, decisions_95) is not None


@pytest.mark.parametrize("decisions_94", ["", "D05_ESCALATIONS: none\n", "D05_DECISION: R11 backlog (see 95)\n"])
def test_settlement_backlog_row_needs_the_whole_phase_94_decision_line(decisions_94):
    row = _settlement_row(_BACKLOG_RESOLUTION, "recorded by plan 95-08")
    assert _settlement_problem("R11", row, decisions_94, _BACKLOG_95) is not None


def test_settlement_other_resolutions_on_a_reproduced_row_are_a_problem():
    row = _settlement_row("-", "95-16")
    assert _settlement_problem("R11", row, _BACKLOG_94, _BACKLOG_95) is not None


def test_owner_escalation_none_and_a_decision_line_never_appear_together():
    decisions = _decisions_text()
    has_decision = re.search(r"^D05_DECISION: ", decisions, flags=re.M) is not None
    assert not (has_decision and "D05_ESCALATIONS: none" in decisions)


def test_r3_and_r7_cite_real_proxy_tests():
    rows = _rows()
    for row_id in ("R3", "R7"):
        assert any(e.startswith("tests/compat/") for e in _evidence(rows[row_id])), (
            f"row {row_id} cites no tests/compat/ test"
        )


def test_r11_is_settled_with_real_proxy_evidence():
    row = _rows()["R11"]
    assert row["verdict"] != "needs deployment evidence"
    assert any(e.startswith("tests/compat/") for e in _evidence(row)), "row R11 cites no tests/compat/ test"


def test_r11_agrees_with_the_slash_redirect_fix_when_plan_95_16_found_it_correct():
    summary_matches = sorted(PROJECT_ROOT.glob(".planning/**/95-16-SUMMARY.md"))
    if not summary_matches:
        pytest.skip("no 95-16 SUMMARY in this checkout")
    summary = summary_matches[0].read_text(encoding="utf-8")
    if "R11_HOST_REWRITE: correct" not in summary:
        return
    row = _rows()["R11"]
    assert row["verdict"] == "reproduced"
    assert "95-16" in row["settled_by"]
    match = re.match(r"fixed \(([0-9a-f]{7,40}), plan 95-16\)", row["resolution"])
    assert match, f"R11 resolution is {row['resolution']!r}"
    feat_lines = [ln for ln in summary.splitlines() if "feat(95-16)" in ln]
    assert any(match.group(1) in ln for ln in feat_lines), "R11 hash is not the feat(95-16) commit in the 95-16 SUMMARY"
    assert "tests/test_compat_regressions.py::test_m20_slash_redirect_stays_on_the_page_origin" in row["evidence"]


def test_verdict_file_has_no_unobserved_evidence_left():
    text = _single(".planning/**/94-VERDICTS.md").read_text(encoding="utf-8")
    assert "not yet observed" not in text


def test_reproduced_rows_have_a_final_resolution():
    allowed = ("fixed", "documented", "sent to owner")
    for row_id, row in _rows().items():
        if row["verdict"] == "reproduced":
            assert row["resolution"].startswith(allowed), f"row {row_id} resolution is {row['resolution']!r}"
            if row["resolution"].startswith("fixed"):
                assert HASH_RE.search(row["resolution"]), f"row {row_id} is fixed but names no commit hash"


def test_ruled_out_browser_rows_have_browser_evidence():
    rows = _rows()
    for row_id in BROWSER_ROWS:
        if rows[row_id]["verdict"] == "ruled out":
            assert any(e.startswith("tests/browser_boundary/") for e in _evidence(rows[row_id])), (
                f"row {row_id} is ruled out without evidence under tests/browser_boundary/"
            )


def test_engine_fallback_record_agrees_with_the_table():
    rows = _rows()
    for engine, check in ENGINES_WITHOUT_CI_EVIDENCE.items():
        assert engine in ENGINES, f"fallback record names unknown engine {engine!r}"
        assert COMPAT_RE.search(check), f"fallback record for {engine} names no COMPAT-0N check"
    if not ENGINES_WITHOUT_CI_EVIDENCE:
        return
    for row_id in BROWSER_ROWS:
        row = rows[row_id]
        assert row["verdict"] == "needs deployment evidence", (
            f"row {row_id} must be needs deployment evidence while an engine lacks CI evidence"
        )
        for engine, check in ENGINES_WITHOUT_CI_EVIDENCE.items():
            assert check in row["settled_by"], f"row {row_id} Settled by does not contain the check for {engine}"


def test_r4c_verdict_agrees_with_its_markers():
    row = _rows()["R4c"]
    source = (PROJECT_ROOT / "tests/test_boundary_realserver.py").read_text(encoding="utf-8")
    fixed = row["resolution"].startswith("fixed")
    marked = "REPRODUCED R4c" in source
    assert (row["verdict"] == "reproduced") == (marked or fixed), (
        f"row R4c verdict {row['verdict']!r} disagrees with the markers (marked={marked}, fixed={fixed})"
    )
    if fixed:
        assert row["resolution"].startswith("fixed (mitigated; residual owner-accepted per OD-5)"), (
            "row R4c may only be recorded as fixed (mitigated; residual owner-accepted per OD-5)"
        )


def test_r8_states_the_basic_disconnect_exception_once_fixed():
    rows = _rows()
    if "R12" in rows:
        return
    if rows["R8"]["resolution"].startswith("fixed"):
        assert "OD-4" in rows["R8"]["resolution"], "row R8 is fixed but its resolution does not state OD-4"


def test_owner_decisions_are_on_file():
    lines = _single(".planning/**/94-OWNER-DECISIONS.md").read_text(encoding="utf-8").splitlines()
    for required in (
        "SCHEME_COMPARISON: agnostic",
        "UNTRUSTED_PROXY_WARNING: detection-only",
        "BROWSER_CI: required-job-with-d06-fallback",
        "BASIC_DISCONNECT_LARGE_BODY: accepted-exception",
        "LIMITER_TABLE_RESIDUAL: accepted-documented",
    ):
        assert lines.count(required) == 1, f"owner decision line {required!r} must appear exactly once"


def test_scheme_deviation_is_recorded_as_owner_approved():
    text = _single(".planning/**/94-VERDICTS.md").read_text(encoding="utf-8")
    assert "## Owner-approved deviations" in text, "verdict file has no Owner-approved deviations section"
    section = text.split("## Owner-approved deviations", 1)[1]
    assert "OD-1" in section, "the scheme deviation does not cite OD-1"
    assert "SCHEME_COMPARISON: agnostic" in section, "the scheme deviation lacks its machine-readable line"


@pytest.mark.parametrize("row_id", ["R3", "R11"])
def test_sub_path_rows_exist(row_id):
    assert row_id in _rows(), f"row {row_id} missing"


def _decisions_text() -> str:
    return _single(".planning/**/94-OWNER-DECISIONS.md").read_text(encoding="utf-8")


def _xfail_markers() -> list[tuple[str, str]]:
    """Every ``xfail(`` call in the boundary tests as (file name, call text), docstrings and comments skipped."""
    found: list[tuple[str, str]] = []
    for pattern in BOUNDARY_TESTS:
        for path in sorted(PROJECT_ROOT.glob(pattern)):
            if path.name == Path(__file__).name:
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped.startswith("#") or "pytest.mark.xfail(" not in stripped:
                    continue
                found.append((path.name, stripped))
    return found


def test_open_markers_need_an_owner_decision():
    rows = _rows()
    decisions = _decisions_text()
    for name, call in _xfail_markers():
        assert "strict=True" in call, f"{name}: every xfail marker must be strict: {call}"
        ids = re.findall(r"\bR\d+[a-c]?\b", call)
        assert ids, f"{name}: xfail reason names no row ID: {call}"
        for row_id in ids:
            resolution = rows[row_id]["resolution"]
            assert resolution.startswith("sent to owner"), f"{row_id} has a marker but was not sent to owner"
            assert f"D05_DECISION: {row_id} backlog" in decisions, f"{row_id} has a marker with no backlog decision"


def test_owner_escalation_record_is_closed_and_matches_the_table():
    decisions = _decisions_text()
    assert "D05_PENDING:" not in decisions
    assert "not yet reviewed" not in decisions
    decided = set(re.findall(r"^D05_DECISION: (R\d+[a-c]?) (backlog|fix-now)$", decisions, flags=re.M))
    assert ("D05_ESCALATIONS: none" in decisions) or decided, "no escalation record"
    rows = _rows()
    for row_id, choice in decided:
        resolution = rows[row_id]["resolution"]
        if choice == "backlog":
            assert resolution.startswith("sent to owner"), f"{row_id}: backlog decision but resolution {resolution!r}"
        else:
            assert resolution.startswith("fixed"), f"{row_id}: fix-now decision but resolution {resolution!r}"
    sent = {r for r, row in rows.items() if row["resolution"].startswith("sent to owner")}
    assert sent == {r for r, choice in decided if choice == "backlog"}, "rows sent to owner differ from owner decisions"


def test_header_claim_is_derived_from_the_outcome():
    rows = _rows()
    security = re.sub(r"\s+", " ", (PROJECT_ROOT / "SECURITY.md").read_text(encoding="utf-8").lower())
    both_fixed = all(rows[r]["resolution"].startswith("fixed") for r in ("R6b", "R6c"))
    if "every response" in security:
        assert both_fixed, "SECURITY.md says every response but R6b or R6c is not fixed"
    if rows["R6c"]["resolution"].startswith("sent to owner"):
        assert "every response" not in security
        assert "internal server error" in security and "known" in security


def test_scheme_deviation_is_documented_in_security_md():
    security = re.sub(r"\s+", " ", (PROJECT_ROOT / "SECURITY.md").read_text(encoding="utf-8").lower())
    sentences = re.split(r"(?<=[.!?]) ", security)
    assert any("scheme" in s and "not compared" in s for s in sentences)


def test_eviction_outcome_is_recorded_and_documented_as_the_owner_decided():
    row = _rows()["R4c"]
    security = re.sub(r"\s+", " ", (PROJECT_ROOT / "SECURITY.md").read_text(encoding="utf-8").lower())
    if row["resolution"].startswith("fixed"):
        assert row["resolution"].startswith("fixed (mitigated; residual owner-accepted per OD-5)")
        assert "fewest failed attempts" in security
        assert "every tracked address has used all its attempts" in security
    elif row["verdict"] == "ruled out":
        assert "fewest failed attempts" not in security


def test_basic_disconnect_exception_is_recorded_and_documented_as_the_owner_decided():
    rows = _rows()
    raw = (PROJECT_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    security = [re.sub(r"\s+", " ", b.lower()) for b in re.split(r"\n\s*\n", raw)]
    if "R12" in rows:
        assert not any("basic" in b and "disconnect" in b and "checked" in b for b in security)
        return
    if rows["R8"]["resolution"].startswith("fixed"):
        assert "OD-4" in rows["R8"]["resolution"]
        # CR-01 (owner decision 2026-12-01) supersedes the OD-4 pass-through for Basic: SECURITY.md states
        # that a chunked or over-64 KiB Basic body is refused with 413 and names OD-4 as replaced.
        assert any("64 kib" in b and "chunked" in b and "413" in b and "od-4" in b for b in security)


def test_verdict_file_has_the_phase_end_sections():
    text = _single(".planning/**/94-VERDICTS.md").read_text(encoding="utf-8")
    for heading in ("Fixed in this phase", "Sent to the owner", "State at phase end"):
        assert heading in text, f"verdict file lacks {heading!r}"
    assert "(D-05)" in text
