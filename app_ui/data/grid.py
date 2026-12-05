"""Convert activities to and from the roadmap grid's DataFrame (kept out of the page so it can be tested)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import pandas as pd

from backend.domain.enums import PRIORITY_LABELS

LABEL_TO_PRIORITY = {v: k for k, v in PRIORITY_LABELS.items()}
DATE_COLS = ("start_date", "end_date", "exam_date")
COLUMNS = ["id", "code", "title", "activity_type", "status", "priority", "delivery_method", "level",
           "knowledge_area", "start_date", "end_date", "exam_date", "duration_minutes", "actual_minutes", "cost_amount",
           "cost_currency", "funding_source", "provider_id", "pathway", "comment"]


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


# ---- change review ------------------------------------------------------------------
COMPARED = ["code", "title", "activity_type", "status", "priority", "delivery_method", "level", "knowledge_area",
            "start_date", "end_date", "exam_date", "duration_minutes", "actual_minutes", "cost_amount",
            "cost_currency", "funding_source", "provider_id", "pathway", "comment"]
FIELD_LABELS = {"code": "Code", "title": "Title", "activity_type": "Type", "status": "Status", "priority": "Priority",
                "delivery_method": "Delivery", "level": "Level", "knowledge_area": "Area", "start_date": "Start",
                "end_date": "End", "exam_date": "Exam", "duration_minutes": "Expected h", "actual_minutes": "Real h",
                "cost_amount": "Cost", "cost_currency": "Currency", "funding_source": "Funded by",
                "provider_id": "Source", "pathway": "Pathway", "comment": "Comment"}


@dataclass
class GridChanges:
    added: list[dict] = field(default_factory=list)
    changed: list[tuple[dict, dict]] = field(default_factory=list)  # (original activity, {field: new value})
    deleted: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def dirty(self) -> bool:
        return bool(self.added or self.changed or self.deleted or self.errors)

    def summary(self) -> str:
        parts = [f"{len(self.changed)} edited" if self.changed else "", f"{len(self.added)} new" if self.added else "",
                 f"{len(self.deleted)} to delete" if self.deleted else ""]
        return " · ".join(p for p in parts if p) or "No changes"


def _same(a: Any, b: Any) -> bool:
    a = None if a == "" else a
    b = None if b == "" else b
    if isinstance(a, str) and isinstance(b, str):
        return a.strip() == b.strip()
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def _row_problems(rec: dict, name: str) -> list[str]:
    out = []
    if not rec.get("activity_type"):
        out.append(f"{name}: choose a type.")
    if not rec.get("status"):
        out.append(f"{name}: choose a status.")
    start, end = rec.get("start_date"), rec.get("end_date")
    if start and end and end < start:
        out.append(f"{name}: the end date {end} is before the start date {start}.")
    if (rec.get("cost_amount") or 0) > 0 and not rec.get("cost_currency"):
        out.append(f"{name}: a cost needs a currency.")
    return out


def _blank(row: dict) -> bool:
    return all(_clean(v) in (None, "") for k, v in row.items() if k not in ("priority", "status", "hours", "activity_type", "cost_currency"))  # defaults


def grid_changes(original: list[dict], edited: pd.DataFrame, archived: frozenset[str] = frozenset()) -> GridChanges:
    """Compare the editor's frame with the activities it was built from: only real changes, plus problems.

    *archived* holds learning source ids that may stay on a row but cannot be newly picked.
    """
    by_id = {a["id"]: a for a in original}
    before = {r["id"]: r for r in frame_to_records(activities_to_frame(original))}
    out = GridChanges()
    seen: set[str] = set()
    for i, row in enumerate(edited.to_dict("records"), start=1):
        rid = _clean(row.get("id")) or None
        title = str(_clean(row.get("title")) or "").strip()
        if rid in by_id:
            seen.add(rid)
            name = f"“{by_id[rid]['title']}”"
            if not title:
                out.errors.append(f"{name}: the title cannot be empty. To remove the item, delete its row.")
                continue
            rec = frame_to_records(pd.DataFrame([row]))[0]
            diff = {k: rec[k] for k in COMPARED if not _same(before[rid].get(k), rec.get(k))}
            if diff:
                out.changed.append((by_id[rid], diff))
                out.errors.extend(_row_problems(rec, name))
                if diff.get("provider_id") in archived:
                    out.errors.append(f"{name}: that learning source is archived. Pick another one.")
        elif _blank(row):
            continue  # an empty row the editor added; ignore it
        elif not title:
            out.errors.append(f"New row {i}: give it a title.")
        else:
            rec = frame_to_records(pd.DataFrame([row]))[0]
            rec["id"] = None
            out.added.append(rec)
            out.errors.extend(_row_problems(rec, f"New “{title}”"))
            if rec.get("provider_id") in archived:
                out.errors.append(f"New “{title}”: that learning source is archived. Pick another one.")
    out.deleted = [a for a in original if a["id"] not in seen]
    return out


def _show(field_name: str, v: Any) -> str:
    if v is None or v == "":
        return "—"
    if field_name == "priority":
        return PRIORITY_LABELS.get(int(v), str(v))
    if field_name in ("duration_minutes", "actual_minutes"):
        return f"{v / 60:g} h"
    if field_name == "comment":
        return "…" if len(str(v)) > 30 else str(v)
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def describe_change(original: dict, fields: dict, sources: dict[str, str] | None = None) -> str:
    """One line per edited item, e.g. "Status: planned → paid · Real h: — → 2 h".

    *sources* maps learning source ids to names.
    """
    def show(k: str, v: Any) -> str:
        return (sources or {}).get(v, _show(k, v)) if k == "provider_id" else _show(k, v)

    return " · ".join(f"{FIELD_LABELS.get(k, k)}: {show(k, original.get(k))} → {show(k, v)}"
                      for k, v in fields.items())


def grid_fingerprint(activities: list[dict]) -> str:
    """Changes whenever the rows behind the editor change; pending edits are positional and must not be re-applied."""
    payload = json.dumps([[a.get(k) for k in ["id", *COMPARED]] for a in activities], default=str, sort_keys=False)
    return hashlib.sha1(payload.encode()).hexdigest()[:10]
