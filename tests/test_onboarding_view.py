from __future__ import annotations

from datetime import date

from app_ui.data.mock_repo import MockRepository
from app_ui.data.onboarding_view import Answers, build_workspace, isc2_problems
from tests.conftest import TODAY


def test_isc2_problems():
    today = date(2026, 11, 29)
    ok = {"cert": "CISSP", "membership": "member", "start": date(2026, 1, 1)}
    future = {"cert": "CCSP", "membership": "member", "start": date(2027, 1, 1)}
    ended = {"cert": "CC", "membership": "associate", "start": date(2025, 1, 1)}  # ended 31 Dec 2025
    problems = isc2_problems([ok, future, ended], today)
    assert len(problems) == 2
    assert problems[0].startswith("CCSP") and "future" in problems[0]
    assert problems[1].startswith("CC:") and "ended" in problems[1]


def test_build_workspace_minimal():
    ws = build_workspace(Answers(name="  Sam  ", base="PLN"))
    assert ws["profile"] == {"display_name": "Sam", "headline": "", "base_currency": "PLN", "bodies": [],
                             "onboarded": True}
    assert ws["cycles"] == ws["credentials"] == ws["activities"] == []


def test_build_workspace_full():
    a = Answers(name="Sam", base="EUR",
                isc2=[{"cert": "CISSP", "membership": "member", "start": date(2026, 1, 1)},
                      {"cert": "CC", "membership": "associate", "start": date(2026, 6, 1)}],
                goal={"type": "exam", "title": "Azure security exam", "code": "", "target": date(2027, 3, 1),
                      "hours": 12.5})
    ws = build_workspace(a)
    assert ws["profile"]["bodies"] == ["ISC2"]
    assert [c["credential"] for c in ws["cycles"]] == ["CISSP", "CC"]
    assert [c["cert_id"] for c in ws["credentials"]] == ["CISSP", "CC"]
    (goal,) = ws["activities"]
    assert goal["exam_date"] == goal["end_date"] == "2027-03-01" and goal["duration_minutes"] == 750
    assert goal["code"] == "AZURE SECURITY E" and goal["cost_currency"] == "EUR" and goal["status"] == "planned"


def test_goal_without_title_is_dropped_and_course_has_no_exam_date():
    assert build_workspace(Answers(name="S", goal={"type": "exam", "title": "  "}))["activities"] == []
    (g,) = build_workspace(Answers(name="S", goal={"type": "course", "title": "X", "target": date(2027, 1, 1)}))[
        "activities"]
    assert g["exam_date"] is None and g["end_date"] == "2027-01-01"


def test_wizard_records_fit_the_repository():
    repo = MockRepository({}, "sam", TODAY)
    ws = build_workspace(Answers(name="Sam", isc2=[{"cert": "CISSP", "membership": "member",
                                                     "start": date(TODAY.year, 1, 1)}],
                                 goal={"type": "book", "title": "A book", "hours": 3}))
    for c in ws["cycles"]:
        repo.add_cycle(c)
    for c in ws["credentials"]:
        repo.add_credential(c)
    for act in ws["activities"]:
        repo.upsert_activity(act)
    repo.update_profile(**ws["profile"])
    assert repo.get_profile()["onboarded"] and len(repo.list_activities()) == 1
    assert [rec["credential"] for rec, _p, _r in repo.cycle_summary()] == ["CISSP"]
