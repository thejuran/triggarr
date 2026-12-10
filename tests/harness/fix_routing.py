"""Routing-record check: every routed item ends fixed, or sent to the backlog by the owner.

Plain functions over text, standard library only. Only `main` prints.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ID = r"(?:R[0-9]+[a-c]?|M[0-9]{2})"
_ROUTED_RE = re.compile(rf"^(FIX_PLAN_NEEDED|URGENT_FIXED): ({ID})\b", re.MULTILINE)
_RECLASSIFY_RE = re.compile(rf"^RECLASSIFY: ({ID}) owner \(stopped plan (95-[0-9]{{2}})\)$", re.MULTILINE)
_RECLASSIFIED_RE = re.compile(
    rf"^RECLASSIFIED: ({ID}) (backlog|fix-now) \(owner decision [^,)]+, stopped plan [^)]+\)$", re.MULTILINE
)
_FIXED_RE = re.compile(r"^fixed \([0-9a-f]{7,40}, plan 95-[0-9]{2}\)")
_SERIOUS_WHY = ("exploitable", "blocks sign-in in a supported setup")
_MINOR_WHY = ("small contained fix", "owner chose fix-now")
_TABLE_ROW_RE = re.compile(rf"^\|\s*({ID})\s*\|")


@dataclass(frozen=True)
class Row:
    klass: str
    resolution: str


def routed_ids(routing_text: str) -> tuple[str, ...]:
    """Every id with a ``FIX_PLAN_NEEDED:`` or ``URGENT_FIXED:`` line, in first-seen order."""
    return tuple(dict.fromkeys(m.group(2) for m in _ROUTED_RE.finditer(routing_text)))


def pending_reclassifications(routing_text: str) -> tuple[str, ...]:
    """Ids with more ``RECLASSIFY:`` lines than ``RECLASSIFIED:`` lines."""
    asked = [m.group(1) for m in _RECLASSIFY_RE.finditer(routing_text)]
    answered = [m.group(1) for m in _RECLASSIFIED_RE.finditer(routing_text)]
    return tuple(dict.fromkeys(i for i in asked if asked.count(i) > answered.count(i)))


def _why(routing_text: str, item: str) -> str | None:
    """The ``WHY:`` of the item's ``FIX_PLAN_NEEDED:`` entry, or None when it has no entry."""
    lines = routing_text.splitlines()
    for n, line in enumerate(lines):
        if line.startswith(f"FIX_PLAN_NEEDED: {item} "):
            for follow in lines[n + 1:]:
                if _ROUTED_RE.match(follow):
                    break
                if follow.startswith("WHY: "):
                    return follow[5:].strip()
            return ""
    return None


def _backlog_problems(item: str, routing: str, decisions: str, row: Row | None, summaries: dict[str, str]) -> list[str]:
    problems: list[str] = []
    why = _why(routing, item)
    if why is None:
        problems.append(f"{item}: sent to the backlog but its FIX_PLAN_NEEDED entry (routing history) is missing")
    elif why not in _MINOR_WHY:
        problems.append(f"{item}: WHY '{why}' is never reclassified to the backlog; it is a mandatory fix")
    if re.search(rf"^URGENT_FIXED: {item}\b", routing, re.MULTILINE):
        problems.append(f"{item}: an urgent item is never sent to the backlog")
    stopped = [m.group(2) for m in _RECLASSIFY_RE.finditer(routing) if m.group(1) == item]
    if not stopped:
        problems.append(f"{item}: sent to the backlog but its RECLASSIFY line is missing")
    decision_lines = decisions.splitlines()
    if decision_lines.count(f"M_DECISION: {item} backlog") != 1:
        problems.append(f"{item}: the whole line 'M_DECISION: {item} backlog' must appear exactly once")
    if f"M_DECISION: {item} fix-now" in decision_lines:
        problems.append(f"{item}: an 'M_DECISION: {item} fix-now' line contradicts the backlog decision")
    if f"HOST_REWRITE_DEFAULT: pending-fix {item}" in decision_lines:
        problems.append(f"{item}: it is the pending-fix item and is fixed at any size")
    if row is None or row.klass != "owner":
        problems.append(f"{item}: its Class must be 'owner'")
    if row is None or not row.resolution.startswith("sent to owner (backlog"):
        problems.append(f"{item}: its Resolution must start 'sent to owner (backlog'")
    if row is not None and row.resolution.startswith("fixed ("):
        problems.append(f"{item}: no fix ran, but its Resolution claims one")
    for plan in stopped[-1:]:
        if not summaries.get(plan, "").startswith(f"STOPPED: {item} reclassified to owner; no fix made"):
            problems.append(f"{item}: the SUMMARY of stopped plan {plan} is missing or does not start with STOPPED:")
    return problems


def check_routing(routing_text: str, decisions_text: str, rows: dict[str, Row],
                  summary_first_lines: dict[str, str]) -> list[str]:
    """Problems, each naming an id. Empty means every routed id has an accepted end state."""
    problems: list[str] = []
    pending = set(pending_reclassifications(routing_text))
    mentioned = {m.group(1) for m in _RECLASSIFY_RE.finditer(routing_text)}
    for item in dict.fromkeys((*routed_ids(routing_text), *sorted(mentioned))):
        if item in pending:
            problems.append(f"{item}: a reclassification is pending the owner's decision")
            continue
        answers = [m.group(2) for m in _RECLASSIFIED_RE.finditer(routing_text) if m.group(1) == item]
        row = rows.get(item)
        if answers and answers[-1] == "backlog":
            problems.extend(_backlog_problems(item, routing_text, decisions_text, row, summary_first_lines))
        elif row is None or not _FIXED_RE.match(row.resolution):
            shown = "no row" if row is None else f"Resolution '{row.resolution}'"
            problems.append(f"{item}: not fixed ({shown})")
    return problems


def _read_rows(path: Path) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not _TABLE_ROW_RE.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) == 6:
            rows[cells[0]] = Row(klass=cells[4], resolution=cells[5])
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the fix-routing records.")
    parser.add_argument("--phase-dir", required=True, type=Path)
    phase = parser.parse_args(argv).phase_dir
    routing_path = phase / "95-FIX-ROUTING.md"
    if not routing_path.exists():
        print("fix routing: nothing routed")
        return 0
    routing = routing_path.read_text(encoding="utf-8")
    decisions = (phase / "95-OWNER-DECISIONS.md").read_text(encoding="utf-8")
    rows = _read_rows(phase / "95-MATRIX-VERDICTS.md")
    summaries = {
        p.name[:5]: (p.read_text(encoding="utf-8").splitlines() or [""])[0]
        for p in sorted(phase.glob("95-[0-9][0-9]-SUMMARY.md"))
    }
    problems = check_routing(routing, decisions, rows, summaries)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(f"fix routing: {len(routed_ids(routing))} routed item(s), every one has an accepted end state")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
