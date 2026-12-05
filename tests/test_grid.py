import json
from datetime import date
from pathlib import Path

import pandas as pd

from app_ui.data.grid import activities_to_frame, frame_to_records

ALEX = json.loads(Path("fixtures/personas/alex.json").read_text(encoding="utf-8"))["activities"]


def test_round_trip_preserves_activities():
    records = frame_to_records(activities_to_frame(ALEX))
    assert len(records) == len(ALEX)
    by_id = {r["id"]: r for r in records}
    for a in ALEX:
        r = by_id[a["id"]]
        for k in ("title", "status", "priority", "start_date", "exam_date", "duration_minutes", "cost_currency"):
            assert r[k] == a[k], (a["id"], k, r[k], a[k])
        assert r["cost_amount"] == float(a["cost_amount"])
        assert r["actual_minutes"] == a.get("actual_minutes")  # empty stays empty, not 0
        assert r["comment"] == a.get("comment")


def test_new_row_and_blank_row():
    df = activities_to_frame(ALEX[:1])
    new = {c: None for c in df.columns} | {"title": "Brand new", "status": "planned", "hours": 1.5}
    blank = {c: None for c in df.columns}
    df = pd.concat([df, pd.DataFrame([new, blank])], ignore_index=True)
    records = frame_to_records(df)
    assert len(records) == 2
    added = records[1]
    assert added["id"] is None and added["duration_minutes"] == 90 and added["priority"] == 2
    assert added["start_date"] is None and added["cost_amount"] == 0.0 and added["actual_minutes"] is None


def test_grid_changes_only_real_edits():
    from app_ui.data.grid import describe_change, grid_changes
    acts = [dict(a) for a in ALEX[:4]]
    df = activities_to_frame(acts)
    assert not grid_changes(acts, df).dirty  # round trip alone changes nothing

    df.loc[0, "status"] = "paid"
    df.loc[1, "real_hours"] = 2.5
    df = df.drop(index=3)
    ch = grid_changes(acts, df)
    assert [o["id"] for o, _ in ch.changed] == [acts[0]["id"], acts[1]["id"]]
    assert ch.changed[0][1] == {"status": "paid"} and ch.changed[1][1] == {"actual_minutes": 150}
    assert [d["id"] for d in ch.deleted] == [acts[3]["id"]] and not ch.errors
    assert ch.summary() == "2 edited · 1 to delete"
    line = describe_change(acts[0] | {"actual_minutes": None}, {"status": "paid", "priority": 3, "actual_minutes": 90})
    assert line.startswith(f"Status: {acts[0]['status']} → paid · Priority: ")
    assert "→ 3 – Low" in line and line.endswith("Real h: — → 1.5 h")


def test_grid_blank_title_is_an_error_not_a_delete():
    from app_ui.data.grid import grid_changes
    acts = [dict(a) for a in ALEX[:2]]
    df = activities_to_frame(acts)
    df.loc[0, "title"] = "  "
    ch = grid_changes(acts, df)
    assert ch.deleted == [] and ch.changed == []
    assert len(ch.errors) == 1 and "cannot be empty" in ch.errors[0]


def test_grid_new_rows_and_checks():
    from app_ui.data.grid import grid_changes
    acts = [dict(a) for a in ALEX[:1]]
    df = activities_to_frame(acts)
    good = {c: None for c in df.columns} | {"title": "New course", "activity_type": "course", "status": "planned",
                                             "priority": "2 – Normal", "cost_currency": "PLN"}
    bad_dates = good | {"title": "Backwards", "start_date": date(2027, 2, 1), "end_date": date(2027, 1, 1)}
    untitled = {c: None for c in df.columns} | {"code": "X-1", "activity_type": "course", "status": "planned"}
    editor_blank = {c: None for c in df.columns} | {"activity_type": "course", "status": "planned",
                                                     "cost_currency": "PLN"}
    df = pd.concat([df, pd.DataFrame([good, bad_dates, untitled, editor_blank])], ignore_index=True)
    ch = grid_changes(acts, df)
    assert [r["title"] for r in ch.added] == ["New course", "Backwards"]
    assert all(r["id"] is None for r in ch.added)
    assert any("before the start date" in e for e in ch.errors)
    assert any(e.startswith("New row 4") and "title" in e for e in ch.errors)
    assert len(ch.errors) == 2  # the editor's empty row is ignored


def test_grid_learning_source_changes():
    from app_ui.data.grid import describe_change, grid_changes
    acts = [dict(a) | {"provider_id": None} for a in ALEX[:2]]
    acts[1]["provider_id"] = "old"
    df = activities_to_frame(acts)
    assert not grid_changes(acts, df, frozenset({"old"})).dirty  # an archived source may stay where it is
    df.loc[0, "provider_id"] = "old"
    df.loc[1, "provider_id"] = None
    ch = grid_changes(acts, df, frozenset({"old"}))
    assert [fields for _, fields in ch.changed] == [{"provider_id": "old"}, {"provider_id": None}]
    assert len(ch.errors) == 1 and "archived" in ch.errors[0]
    assert describe_change(acts[0], {"provider_id": "old"}, {"old": "Old school"}) == "Source: — → Old school"


def test_grid_fingerprint_follows_data():
    from app_ui.data.grid import grid_fingerprint
    acts = [dict(a) for a in ALEX[:3]]
    fp = grid_fingerprint(acts)
    assert grid_fingerprint([dict(a) for a in acts]) == fp
    acts[1]["status"] = "done"
    assert grid_fingerprint(acts) != fp
