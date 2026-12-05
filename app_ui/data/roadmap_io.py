"""Roadmap import and export as CSV or Excel (kept out of the page so it can be tested).

Export writes the roadmap with readable headers, learning sources by name and priorities as labels. The last
column, Id, lets an import update the same activity instead of adding a copy. Import never deletes: an activity
missing from the file stays as it is. A file with any problem imports nothing.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import pandas as pd
from openpyxl.styles import Font

from app_ui.data.grid import _row_problems, _same, activities_to_frame
from backend.domain.enums import (
    PRIORITY_LABELS,
    ActivityType,
    Currency,
    DeliveryMethod,
    FundingSource,
    KnowledgeArea,
    Level,
    Status,
)

MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024
DEFAULT_PRIORITY = 2

# (header in the file, field in the activity record). The order is the column order of the export.
COLUMNS: list[tuple[str, str]] = [
    ("Code", "code"), ("Title", "title"), ("Type", "activity_type"), ("Status", "status"),
    ("Priority", "priority"), ("Delivery", "delivery_method"), ("Level", "level"), ("Area", "knowledge_area"),
    ("Start", "start_date"), ("End", "end_date"), ("Exam", "exam_date"),
    ("Expected h", "hours"), ("Real h", "real_hours"), ("Cost", "cost_amount"), ("Currency", "cost_currency"),
    ("Funded by", "funding_source"), ("Source", "source"), ("Pathway", "pathway"), ("Comment", "comment"),
    ("Id", "id"),
]
HEADER_TO_FIELD = {h.lower(): f for h, f in COLUMNS}
FIELD_TO_HEADER = {f: h for h, f in COLUMNS}
DATE_FIELDS = ("start_date", "end_date", "exam_date")
# Choice fields: the value must be one of these (the same values the form and the grid use).
CHOICES: dict[str, set[str]] = {
    "activity_type": {e.value for e in ActivityType},
    "status": {e.value for e in Status},
    "delivery_method": {e.value for e in DeliveryMethod},
    "level": {e.value for e in Level},
    "knowledge_area": {e.value for e in KnowledgeArea},
    "funding_source": {e.value for e in FundingSource},
    "cost_currency": {e.value for e in Currency},
}
TEXT_FIELDS = ("code", "pathway", "comment")
NUMBER_FIELDS = ("hours", "real_hours", "cost_amount")
LABEL_TO_PRIORITY = {v: k for k, v in PRIORITY_LABELS.items()}


# ---- export ---------------------------------------------------------------------------
def export_frame(activities: list[dict], providers: list[dict]) -> pd.DataFrame:
    """The roadmap as a table with the export headers. Learning sources are written by name."""
    names = {p["id"]: p["name"] for p in providers}
    df = activities_to_frame(activities)  # priorities are already labels; hours are already in hours
    df["source"] = df["provider_id"].map(lambda i: names.get(i) if i else None)
    return pd.DataFrame({header: df[field_name].tolist() for header, field_name in COLUMNS})


def _csv_cell(v: Any) -> Any:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return v


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with a byte-order mark, semicolons: Excel opens accents and columns correctly."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(df.columns)
    for row in df.itertuples(index=False):
        writer.writerow([_csv_cell(v) for v in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Roadmap", index=False)
        ws = writer.sheets["Roadmap"]
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
        for col_idx, header in enumerate(df.columns, start=1):
            cells = ws.iter_cols(min_col=col_idx, max_col=col_idx, min_row=1, max_row=min(ws.max_row, 200))
            width = max(len(str(c.value or "")) for col in cells for c in col)
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = min(max(10, width + 2), 60)
            if HEADER_TO_FIELD.get(header.lower()) in DATE_FIELDS:
                for row in range(2, ws.max_row + 1):
                    ws.cell(row=row, column=col_idx).number_format = "yyyy-mm-dd"
        for cell in ws[1]:
            cell.font = Font(bold=True)
    return buf.getvalue()


# ---- reading an upload ----------------------------------------------------------------
class UploadError(ValueError):
    """The file cannot be read at all: wrong type, too big, corrupt."""


def read_upload(name: str, data: bytes) -> pd.DataFrame:
    if len(data) > MAX_BYTES:
        raise UploadError(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    lower = name.lower()
    try:
        if lower.endswith(".xlsx"):
            df = pd.read_excel(io.BytesIO(data), sheet_name=0, dtype=object)
        elif lower.endswith(".csv"):
            text = data.decode("utf-8-sig")
            first = text.split("\n", 1)[0]
            sep = ";" if first.count(";") >= first.count(",") else ","
            df = pd.read_csv(io.StringIO(text), sep=sep, dtype=object, keep_default_na=False)
        else:
            raise UploadError("Use a .csv or .xlsx file.")
    except UploadError:
        raise
    except Exception as exc:  # a corrupt file is reported, it does not crash the page
        raise UploadError(f"The file could not be read: {exc}") from exc
    if len(df) > MAX_ROWS:
        raise UploadError(f"The file has more than {MAX_ROWS} rows.")
    return df


def _clean(v: Any) -> Any:
    """None for empty cells (None, NaN, blank text); stripped text; everything else unchanged."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _to_date(v: Any) -> date | None:
    v = _clean(v)
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])  # ValueError for anything else; reported per row


def _to_number(v: Any) -> float | None:
    v = _clean(v)
    if v is None:
        return None
    return float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)


# ---- planning the import ----------------------------------------------------------------
@dataclass
class ImportPlan:
    new: list[dict] = field(default_factory=list)                   # activity records to add
    updates: list[tuple[dict, dict]] = field(default_factory=list)  # (existing activity, changed fields)
    unchanged: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        parts = [f"{len(self.new)} new" if self.new else "",
                 f"{len(self.updates)} changed" if self.updates else "",
                 f"{self.unchanged} unchanged" if self.unchanged else ""]
        return " · ".join(p for p in parts if p) or "Nothing to import"


def _record(raw: dict[str, Any], label: str, original: dict | None, base_currency: str,
            sources: dict[str, list[str]], source_names: set[str], errors: list[str]) -> dict | None:
    """One row as a record, or None with the reasons added to *errors*."""
    rec: dict[str, Any] = {"title": str(raw["title"]).strip()}
    for f_name in TEXT_FIELDS:
        v = _clean(raw.get(f_name))
        rec[f_name] = None if v is None else str(v)
    rec["code"] = rec["code"] or rec["title"][:16].upper()  # the form's default
    bad = False

    for f_name, allowed in CHOICES.items():
        v = _clean(raw.get(f_name))
        if v is None:
            # New rows get the same defaults as the form; a blank cell on a changed row clears the field.
            rec[f_name] = (base_currency if f_name == "cost_currency" else
                           {"activity_type": "course", "status": "planned"}.get(f_name)) if original is None else None
        elif str(v) in allowed:
            rec[f_name] = str(v)
        else:
            errors.append(f"{label}: “{v}” is not a valid {FIELD_TO_HEADER[f_name]}. "
                          f"Use one of: {', '.join(sorted(allowed))}.")
            bad = True

    pr = _clean(raw.get("priority"))
    if pr is None:
        rec["priority"] = DEFAULT_PRIORITY if original is None else original.get("priority", DEFAULT_PRIORITY)
    elif str(pr) in LABEL_TO_PRIORITY:
        rec["priority"] = LABEL_TO_PRIORITY[str(pr)]
    else:
        errors.append(f"{label}: “{pr}” is not a valid Priority. Use one of: {', '.join(PRIORITY_LABELS.values())}.")
        bad = True

    for f_name in DATE_FIELDS:
        try:
            d = _to_date(raw.get(f_name))
            rec[f_name] = d.isoformat() if d else None
        except ValueError:
            errors.append(f"{label}: “{raw.get(f_name)}” is not a date ({FIELD_TO_HEADER[f_name]}). Use YYYY-MM-DD.")
            bad = True

    for f_name in NUMBER_FIELDS:
        try:
            x = _to_number(raw.get(f_name))
        except ValueError:
            errors.append(f"{label}: “{raw.get(f_name)}” is not a number ({FIELD_TO_HEADER[f_name]}).")
            bad = True
            continue
        if x is not None and x < 0:
            errors.append(f"{label}: {FIELD_TO_HEADER[f_name]} cannot be negative.")
            bad = True
        rec[f_name] = x

    src = _clean(raw.get("source"))
    rec["provider_id"] = None
    if src is not None:
        key = str(src).lower()
        ids = sources.get(key, [])
        if len(ids) == 1:
            rec["provider_id"] = ids[0]
        elif len(ids) > 1:
            errors.append(f"{label}: more than one learning source is called “{src}”. Rename one of them.")
            bad = True
        elif key in source_names:
            errors.append(f"{label}: learning source “{src}” is archived. Pick another one.")
            bad = True
        else:
            errors.append(f"{label}: no learning source called “{src}”. Add it under Settings first.")
            bad = True
    if bad:
        return None

    # Same rules as the grid: dates in order, a cost needs a currency, a type and a status are required.
    problems = _row_problems({**rec, "duration_minutes": None, "actual_minutes": None}, label)
    if problems:
        errors.extend(problems)
        return None
    return rec


def plan_import(df: pd.DataFrame, activities: list[dict], providers: list[dict], base_currency: str) -> ImportPlan:
    """Check every row against the roadmap and the learning sources. Nothing is written here."""
    plan = ImportPlan()
    columns = [str(c).strip() for c in df.columns]
    unknown = [c for c, cl in zip(df.columns, columns) if cl.lower() not in HEADER_TO_FIELD]
    if unknown:
        plan.errors.append(f"Unknown columns (rename or remove them): {', '.join(map(str, unknown))}.")
        return plan
    present = {HEADER_TO_FIELD[c.lower()] for c in columns}
    if "title" not in present:
        plan.errors.append("The file needs a Title column.")
        return plan

    by_id = {a["id"]: a for a in activities}
    sources: dict[str, list[str]] = {}  # name -> ids the user may pick now
    for p in providers:
        if not p.get("archived"):
            sources.setdefault(p["name"].strip().lower(), []).append(p["id"])
    archived_names = {p["name"].strip().lower() for p in providers if p.get("archived")}
    seen: set[str] = set()

    for n, row in enumerate(df.to_dict("records"), start=2):  # line 1 is the header
        raw = {HEADER_TO_FIELD[str(c).strip().lower()]: v for c, v in row.items()}
        rid = _clean(raw.get("id"))
        if rid is not None and isinstance(rid, float):
            rid = str(int(rid))
        if rid is None and all(_clean(v) is None for v in raw.values()):
            continue  # an empty line
        label = f"Row {n}" + (f" “{_clean(raw.get('title'))}”" if _clean(raw.get("title")) else "")
        if _clean(raw.get("title")) is None:
            plan.errors.append(f"{label}: give the activity a title.")
            continue

        original = None
        if rid is not None:
            rid = str(rid)
            if rid in seen:
                plan.errors.append(f"{label}: this Id appears twice in the file.")
                continue
            seen.add(rid)
            original = by_id.get(rid)
            if original is None:
                plan.errors.append(f"{label}: no activity with this Id on your roadmap. "
                                   "Clear the Id to add it as a new activity.")
                continue

        rec = _record(raw, label, original, base_currency, sources, archived_names, plan.errors)
        if rec is None:
            continue
        duration = int(round((rec.pop("hours") or 0) * 60))
        actual = None if rec.get("real_hours") is None else int(round(rec["real_hours"] * 60))
        rec.pop("real_hours", None)
        rec["duration_minutes"] = duration
        rec["actual_minutes"] = actual
        rec["cost_amount"] = float(rec.get("cost_amount") or 0)
        rec["pathway"] = rec.get("pathway") or ""

        if original is None:
            rec["id"] = None
            plan.new.append(rec)
            continue
        diff = {k: v for k, v in rec.items() if not _same(original.get(k), v)}
        if diff:
            plan.updates.append((original, diff))
        else:
            plan.unchanged += 1
    return plan
