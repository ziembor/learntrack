from __future__ import annotations

from datetime import date

from app_ui.data.mock_repo import MockRepository
from app_ui.data.roadmap_view import board_key, effort_text, timeline_bars, when_label
from tests.conftest import TODAY


def act(**kw):
    return {"id": "x", "title": "T", "status": "planned", "priority": 2} | kw


def test_when_label_cases():
    t = date(2026, 11, 29)
    assert when_label(act(exam_date="2026-12-15"), t).text == "Exam 15 Dec 2026 · in 16 d"
    assert when_label(act(exam_date="2026-12-15"), t).tone == "soon"
    assert when_label(act(status="paid", exam_date="2026-11-01"), t).tone == "late"
    assert when_label(act(status="failed-rework", exam_date="2026-09-20"), t).text == "Retake not scheduled"
    assert when_label(act(status="it-happens-now", start_date="2026-10-01", end_date="2026-11-01"), t).tone == "late"
    assert when_label(act(start_date="2027-06-01"), t).text == "Starts 01 Jun 2027 · in 6 mo"
    assert when_label(act(status="it-happens-now", start_date="2026-11-01", end_date="2027-01-15"), t).text \
        == "Due 15 Jan 2027 · in 47 d"
    assert when_label(act(), t).text == "No date yet"
    assert when_label(act(status="done", end_date="2026-03-01"), t).tone == "muted"
    assert when_label(act(status="abandon"), t) is None
    assert when_label(act(status="postponed", start_date="2026-10-26"), t).text == "Postponed, no new date"


def test_board_order():
    items = [act(id="a", priority=2, start_date="2027-01-01"), act(id="b", priority=0),
             act(id="c", priority=2, start_date="2026-12-01")]
    assert [a["id"] for a in sorted(items, key=board_key)] == ["b", "c", "a"]
    done = [act(id="old", status="done", end_date="2025-01-01"), act(id="new", status="done", end_date="2026-06-01")]
    assert [a["id"] for a in sorted(done, key=board_key)] == ["new", "old"]


def test_timeline_bars_for_demo_user():
    acts = MockRepository({}, "alex", TODAY).list_activities()
    bars = timeline_bars(acts, TODAY)
    assert bars and all(b.group not in ("Done", "Closed") for b in bars)
    assert all(b.end > b.start for b in bars)
    assert not any(b.title == "Kubernetes security deep dive" for b in bars)  # no dates
    with_done = timeline_bars(acts, TODAY, include_done_since=date(2026, 1, 1))
    assert any(b.group == "Done" for b in with_done) and len(with_done) > len(bars)


def test_effort_text():
    assert effort_text(act(status="it-happens-now", duration_minutes=840, actual_minutes=480)) == "8 h of 14 h"
    assert effort_text(act(status="done", duration_minutes=60, actual_minutes=75)) == "1.2 h (est. 1 h)"
    assert effort_text(act(actual_minutes=90)) == "1.5 h spent"
    assert effort_text(act(duration_minutes=45)) == "est. 0.8 h"
    assert effort_text(act()) is None
