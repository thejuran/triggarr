"""The routing-record check: a routed item ends fixed, or sent to the backlog by the owner.

Every case uses made-up record texts written here; nothing reads the real phase records except the
`main` cases, which build their own temporary directory.
"""

from __future__ import annotations

from pathlib import Path

from tests.harness.fix_routing import Row, check_routing, main, pending_reclassifications, routed_ids

STOPPED = "STOPPED: M21 reclassified to owner; no fix made"
HASH = "b8319293a1981f5395c2947465f8b5937e4c67af"


def _entry(item: str = "M21", why: str = "small contained fix", kind: str = "FIX_PLAN_NEEDED: {} small") -> str:
    return f"{kind.format(item)}\nWHY: {why}\nTEST: tests/x.py::t\nFILES: triggarr/web/routes.py\nMIRROR: in-process\n"


def _stopped(item: str = "M21", plan: str = "95-19") -> str:
    return f"RECLASSIFY: {item} owner (stopped plan {plan})\nFOUND: it turned out larger.\n"


def _answered(answer: str, item: str = "M21", plan: str = "95-19") -> str:
    return f"RECLASSIFIED: {item} {answer} (owner decision 2026-12-07, stopped plan {plan})\n"


def _backlog_routing(why: str = "small contained fix") -> str:
    return _entry(why=why) + _stopped() + _answered("backlog")


BACKLOG_ROW = {"M21": Row("owner", "sent to owner (backlog, 2026-12-07, after plan 95-19 stopped)")}
BACKLOG_DECISIONS = "M_DECISION: M21 backlog\n\nThe owner said so.\n"
STOPPED_SUMMARIES = {"95-19": STOPPED}


def _check(routing: str, decisions: str = "", rows: dict | None = None, summaries: dict | None = None) -> list[str]:
    return check_routing(routing, decisions, rows or {}, summaries or {})


def _backlog_problems(routing: str | None = None, decisions: str = BACKLOG_DECISIONS, rows: dict | None = None,
                      summaries: dict | None = None) -> list[str]:
    return _check(
        _backlog_routing() if routing is None else routing,
        decisions,
        BACKLOG_ROW if rows is None else rows,
        STOPPED_SUMMARIES if summaries is None else summaries,
    )


def test_nothing_routed_empty_text_is_no_problem():
    assert _check("") == []
    assert routed_ids("") == ()


def test_fix_plan_needed_item_with_fixed_resolution_passes():
    rows = {"M20": Row("fix-here", f"fixed ({HASH}, plan 95-18)")}
    assert _check(_entry("M20", "blocks sign-in in a supported setup"), rows=rows) == []


def test_urgent_fixed_item_with_fixed_resolution_passes():
    rows = {"R3": Row("fix-here", f"fixed ({HASH[:8]}, plan 95-15)")}
    assert _check(f"URGENT_FIXED: R3 ({HASH[:8]}, plan 95-15)\nTEST: t\nREGRESSION: r\n", rows=rows) == []


def test_unfixed_item_is_a_problem_naming_the_id():
    problems = _check(_entry("M20"), rows={"M20": Row("fix-here", "-")})
    assert problems and all("M20" in p for p in problems)


def test_owner_backlog_end_state_is_accepted():
    assert _backlog_problems() == []


def test_owner_backlog_end_state_is_accepted_for_owner_chose_fix_now():
    assert _backlog_problems(_entry(why="owner chose fix-now") + _stopped() + _answered("backlog")) == []


def test_pending_reclassification_is_a_problem_and_listed():
    routing = _entry() + _stopped()
    assert pending_reclassifications(routing) == ("M21",)
    assert _backlog_problems(routing)
    assert pending_reclassifications(_backlog_routing()) == ()


def test_backlog_without_owner_decision_line_is_a_problem():
    assert _backlog_problems(decisions="M_ESCALATIONS: none\n")


def test_backlog_with_fix_now_decision_line_is_a_problem():
    assert _backlog_problems(decisions="M_DECISION: M21 fix-now\n")


def test_backlog_decision_line_for_another_id_is_a_problem():
    assert _backlog_problems(decisions="M_DECISION: M22 backlog\n")


def test_backlog_decision_line_with_trailing_text_is_a_problem():
    assert _backlog_problems(decisions="M_DECISION: M21 backlog (maybe)\n")


def test_backlog_decision_line_twice_is_a_problem():
    assert _backlog_problems(decisions=BACKLOG_DECISIONS + "M_DECISION: M21 backlog\n")


def test_backlog_reclassification_of_an_exploitable_entry_is_a_problem():
    assert _backlog_problems(_entry(why="exploitable") + _stopped() + _answered("backlog"))


def test_backlog_reclassification_of_a_sign_in_blocking_entry_is_a_problem():
    why = "blocks sign-in in a supported setup"
    assert _backlog_problems(_entry(why=why) + _stopped() + _answered("backlog"))


def test_backlog_reclassification_of_an_urgent_id_is_a_problem():
    urgent = "URGENT_FIXED: M21 (abc1234, plan 95-15)\nTEST: t\nREGRESSION: r\n"
    assert _backlog_problems(_backlog_routing() + urgent)


def test_backlog_reclassification_of_the_pending_fix_id_is_a_problem():
    assert _backlog_problems(decisions=BACKLOG_DECISIONS + "HOST_REWRITE_DEFAULT: pending-fix M21\n")


def test_backlog_with_a_fixed_resolution_is_a_problem():
    rows = {"M21": Row("owner", f"fixed ({HASH}, plan 95-19)")}
    assert _backlog_problems(rows=rows)


def test_backlog_with_a_wrong_class_is_a_problem():
    rows = {"M21": Row("fix-here", "sent to owner (backlog, 2026-12-07, after plan 95-19 stopped)")}
    assert _backlog_problems(rows=rows)


def test_backlog_with_missing_stopped_summary_is_a_problem():
    assert _backlog_problems(summaries={})


def test_backlog_with_a_summary_that_is_not_stopped_is_a_problem():
    assert _backlog_problems(summaries={"95-19": "M21: fixed"})


def test_backlog_without_the_fix_plan_entry_is_a_problem():
    assert _backlog_problems(_stopped() + _answered("backlog"))


def test_backlog_without_the_reclassify_line_is_a_problem():
    assert _backlog_problems(_entry() + _answered("backlog"))


def test_fix_now_after_reclassification_passes_with_a_later_fix():
    routing = _entry() + _stopped() + _answered("fix-now")
    rows = {"M21": Row("owner", f"fixed ({HASH}, plan 95-20)")}
    assert _check(routing, "M_DECISION: M21 fix-now\n", rows) == []


def test_fix_now_after_reclassification_without_the_fix_is_a_problem():
    routing = _entry() + _stopped() + _answered("fix-now")
    assert _check(routing, "M_DECISION: M21 fix-now\n", {"M21": Row("owner", "-")})


def _write_phase(tmp_path: Path, routing: str | None, resolution: str = "-") -> Path:
    if routing is not None:
        (tmp_path / "95-FIX-ROUTING.md").write_text(routing, encoding="utf-8")
    (tmp_path / "95-OWNER-DECISIONS.md").write_text("M_ESCALATIONS: none\n", encoding="utf-8")
    table = "| Row | Check | Outcome | Evidence | Class | Resolution |\n| --- | --- | --- | --- | --- | --- |\n"
    table += f"| M20 | a check | reproduced | tests/x.py::t | fix-here | {resolution} |\n"
    (tmp_path / "95-MATRIX-VERDICTS.md").write_text(table, encoding="utf-8")
    return tmp_path


def test_main_exits_1_and_prints_problems_for_a_bad_record(tmp_path, capsys):
    phase = _write_phase(tmp_path, _entry("M20", "exploitable"))
    assert main(["--phase-dir", str(phase)]) == 1
    assert "M20" in capsys.readouterr().out


def test_main_exits_0_with_one_summary_line_for_a_good_record(tmp_path, capsys):
    phase = _write_phase(tmp_path, _entry("M20", "exploitable"), f"fixed ({HASH}, plan 95-18)")
    assert main(["--phase-dir", str(phase)]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def test_main_exits_0_when_the_routing_file_does_not_exist(tmp_path, capsys):
    phase = _write_phase(tmp_path, None)
    assert main(["--phase-dir", str(phase)]) == 0
    assert capsys.readouterr().out.strip()
