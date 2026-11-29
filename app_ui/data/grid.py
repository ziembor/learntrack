"""Convert activities to and from the roadmap grid's DataFrame (kept out of the page so it can be tested)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pandas as pd

from backend.domain.enums import PRIORITY_LABELS

LABEL_TO_PRIORITY = {v: k for k, v in PRIORITY_LABELS.items()}
DATE_COLS = ("start_date", "end_date", "exam_date")
COLUMNS = ["id", "code", "title", "activity_type", "status", "priority", "delivery_method", "level",
           "knowledge_area", "start_date", "end_date", "exam_date", "duration_minutes", "actual_minutes", "cost_amount",
           "cost_currency", "funding_source", "pathway", "comment"]


def _clean(v: Any) -> Any:
    try:
        return None if pd.isna(v) else v
    except (TypeError, ValueError):
        return v


def _to_date(v: Any) -> date | None:
    v = _clean(v)
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def activities_to_frame(activities: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(activities, columns=COLUMNS).astype(object)
    for c in DATE_COLS:
        df[c] = df[c].map(_to_date)
    df["priority"] = df["priority"].map(
        lambda p: PRIORITY_LABELS.get(int(p), PRIORITY_LABELS[2]) if _clean(p) is not None else PRIORITY_LABELS[2]
    )
    df["hours"] = df.pop("duration_minutes").map(lambda m: round((_clean(m) or 0) / 60, 2))
    # Real effort stays empty (not 0) until the learner logs it.
    df["real_hours"] = df.pop("actual_minutes").map(lambda m: None if _clean(m) is None else round(m / 60, 2))
    return df


def frame_to_records(df: pd.DataFrame) -> list[dict]:
    """Rows with a title become activity records; rows without an id are new."""
    out = []
    for row in df.to_dict("records"):
        rec = {k: _clean(v) for k, v in row.items()}
        if not str(rec.get("title") or "").strip():
            continue
        for c in DATE_COLS:
            d = _to_date(rec.get(c))
            rec[c] = d.isoformat() if d else None
        rec["priority"] = LABEL_TO_PRIORITY.get(rec.get("priority"), 2)
        rec["duration_minutes"] = int(round(float(rec.pop("hours", 0) or 0) * 60))
        real = _clean(rec.pop("real_hours", None))
        rec["actual_minutes"] = None if real is None else int(round(float(real) * 60))
        rec["cost_amount"] = float(rec.get("cost_amount") or 0)
        rec["id"] = rec.get("id") or None
        out.append(rec)
    return out
