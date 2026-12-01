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
FIX_PLAN_RE = re.compile(r"94-(0[6-9]|1[0-2])")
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


def test_reproduced_rows_name_a_fix_plan():
    for row_id, row in _rows().items():
        if row["verdict"] == "reproduced":
            assert FIX_PLAN_RE.search(row["settled_by"]), f"row {row_id} names no fixing plan 94-06 to 94-12"


def test_reproduced_rows_have_a_resolution():
    allowed = ("pending", "fixed", "documented", "sent to owner")
    for row_id, row in _rows().items():
        if row["verdict"] == "reproduced":
            assert row["resolution"].startswith(allowed), f"row {row_id} resolution is {row['resolution']!r}"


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
