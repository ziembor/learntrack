from __future__ import annotations

from datetime import date

from app_ui.data.mock_repo import MockRepository
from app_ui.data.sidebar_view import glance, in_days
from tests.conftest import TODAY


def test_in_days():
    t = date(2026, 11, 29)
    assert in_days(t, t) == "today"
    assert in_days(date(2026, 11, 30), t) == "tomorrow"
    assert in_days(date(2026, 12, 15), t) == "in 16 days"
    assert in_days(date(2027, 6, 1), t) == "on 01 Jun 2027"
    assert in_days(date(2026, 11, 27), t) == "2 days ago"


def test_glance_empty_workspace():
    g = glance(TODAY, [], [], [], [], set())
    assert (g.urgent, g.to_check, g.next_event) == (0, 0, None)


def test_glance_matches_dashboard_data():
    repo = MockRepository({}, "alex", TODAY)
    g = glance(TODAY, repo.list_activities(), repo.list_credentials(), repo.cycle_summary(),
               repo.list_cpe_entries(), {e["entry_id"] for e in repo.list_evidence()})
    assert g.urgent + g.to_check > 0
    assert g.next_event is not None and g.next_event.when >= TODAY
