from __future__ import annotations

from datetime import date

from app_ui.data.insights import (
    PAGE_CREDENTIALS,
    PAGE_ROADMAP,
    PAGE_SETTINGS,
    agenda,
    attention_items,
    effort_summary,
    learning_year,
)
from app_ui.data.mock_repo import MockRepository
from tests.conftest import TODAY


def alex():
    return MockRepository({}, "alex", TODAY)


def test_attention_for_demo_user_is_sorted_by_severity():
    r = alex()
    items = attention_items(TODAY, r.list_activities(), r.list_credentials(), r.cycle_summary(),
                            r.list_cpe_entries(), {e["entry_id"] for e in r.list_evidence()})
    severities = [i.severity for i in items]
    assert severities == sorted(severities, key=["critical", "warning", "info"].index)
    assert items[0].severity == "critical" and "AZ-500" in items[0].text and items[0].page == PAGE_CREDENTIALS
    assert any("AI-102" in i.text and "retake" in i.text and i.page == PAGE_ROADMAP for i in items)
    assert any("SC-100" in i.text and i.severity == "info" for i in items)
    assert any("without evidence" in i.text for i in items)


def test_overdue_open_item_and_amf():
    today = date(2026, 6, 1)
    acts = [{"id": "1", "code": "X-1", "title": "X", "status": "it-happens-now", "end_date": "2026-05-01"},
            {"id": "2", "code": "Y-1", "title": "Y", "status": "postponed", "end_date": "2026-05-01"}]
    cycles = [({"credential": "CISSP", "amf_due": "2026-06-20", "amf_paid": False, "end": "2028-01-01"},
               type("P", (), {"state": "on-track", "missed_years": 0, "annual_minimum": 0, "year_earned": 0})(), 0)]
    items = attention_items(today, acts, [], cycles, [], set())
    texts = [i.text for i in items]
    assert any("X-1" in t and "still" in t for t in texts)
    assert not any("Y-1" in t for t in texts)
    amf = next(i for i in items if "maintenance fee" in i.text)
    assert amf.severity == "critical" and amf.page == PAGE_SETTINGS


def test_agenda_window_and_order():
    r = alex()
    events = agenda(TODAY, r.list_activities(), r.list_credentials(), r.list_cycles(), horizon_days=90)
    assert all(TODAY <= e.when <= date(2027, 2, 27) for e in events)
    assert [e.when for e in events] == sorted(e.when for e in events)
    kinds = {(e.kind, e.title) for e in events}
    assert ("Exam", "Cybersecurity Architect Expert exam") in kinds
    assert ("Expires", "AZ-500") in kinds and ("Expires", "AZ-104") in kinds
    assert not any("Security Congress" in e.title for e in events)  # postponed items are hidden


def test_learning_year():
    acts = [{"status": "done", "end_date": "2026-03-01"}, {"status": "done", "end_date": "2025-03-01"},
            {"status": "it-happens-now"}, {"status": "planned"}]
    assert learning_year(date(2026, 11, 29), acts) == {"done": 1, "in_progress": 1}


def test_effort_summary():
    t = date(2026, 11, 29)
    acts = [
        {"status": "done", "end_date": "2026-03-01", "knowledge_area": "AI", "duration_minutes": 600, "actual_minutes": 900},
        {"status": "it-happens-now", "start_date": "2026-11-01", "knowledge_area": "AI", "duration_minutes": 1200,
         "actual_minutes": 120},
        {"status": "done", "end_date": "2025-06-01", "knowledge_area": "AI", "duration_minutes": 60, "actual_minutes": 60},
        {"status": "done", "end_date": "2026-05-01", "knowledge_area": "Security", "duration_minutes": 60},
        {"status": "planned", "start_date": "2026-12-01", "duration_minutes": 60, "actual_minutes": 0},
    ]
    e = effort_summary(t, acts)
    assert e.real_hours == 17 and e.by_area == {"AI": 17}
    assert e.ratio == 1.5  # only finished items: 15 h real vs 10 h planned
    assert e.missing == 1
    items = attention_items(t, acts, [], [], [], set())
    assert any("without real effort" in i.text and i.page == PAGE_ROADMAP for i in items)
