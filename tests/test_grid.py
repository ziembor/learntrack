import json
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
