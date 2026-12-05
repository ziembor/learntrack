import io
import json
from pathlib import Path

import pandas as pd
import pytest

from backend.domain.enums import PRIORITY_LABELS
from app_ui.data.roadmap_io import (
    UploadError,
    export_frame,
    plan_import,
    read_upload,
    to_csv_bytes,
    to_xlsx_bytes,
)

ALEX = json.loads(Path("fixtures/personas/alex.json").read_text(encoding="utf-8"))["activities"]
PROVIDERS = [
    {"id": "p-ms", "name": "Microsoft Learn", "url": "https://learn.microsoft.com", "archived": False},
    {"id": "p-old", "name": "Old meetup", "url": "https://meetups.example", "archived": True},
]


def _activities() -> list[dict]:
    """Alex's roadmap with real learning-source ids, so exports carry names."""
    acts = [dict(a, provider_id=None) for a in ALEX]
    acts[0]["provider_id"] = "p-ms"
    return acts


def _csv_df(activities: list[dict]) -> pd.DataFrame:
    return read_upload("roadmap.csv", to_csv_bytes(export_frame(activities, PROVIDERS)))


def _xlsx_df(activities: list[dict]) -> pd.DataFrame:
    return read_upload("roadmap.xlsx", to_xlsx_bytes(export_frame(activities, PROVIDERS)))


def _plan(df: pd.DataFrame, activities: list[dict] | None = None):
    return plan_import(df, _activities() if activities is None else activities, PROVIDERS, "PLN")


@pytest.mark.parametrize("reader", [_csv_df, _xlsx_df])
def test_export_then_import_changes_nothing(reader):
    plan = _plan(reader(_activities()))
    assert plan.ok, plan.errors
    assert plan.new == [] and plan.updates == []
    assert plan.unchanged == len(ALEX)


def test_csv_is_semicolon_separated_with_bom():
    data = to_csv_bytes(export_frame(_activities(), PROVIDERS))
    assert data.startswith("﻿".encode("utf-8"))
    header = data.decode("utf-8-sig").splitlines()[0]
    assert header.startswith("Code;Title;Type;Status;Priority")
    assert header.endswith(";Id")


def test_export_writes_source_name_and_priority_label():
    df = export_frame(_activities(), PROVIDERS)
    assert df.loc[0, "Source"] == "Microsoft Learn"
    assert set(df["Priority"]) <= set(PRIORITY_LABELS.values())
    assert df.loc[0, "Id"] == ALEX[0]["id"]


def test_changed_status_is_an_update_with_only_that_field():
    df = _csv_df(_activities())
    df.loc[0, "Status"] = "it-happens-now"
    plan = _plan(df)
    assert plan.ok, plan.errors
    assert plan.new == []
    assert len(plan.updates) == 1
    original, diff = plan.updates[0]
    assert original["id"] == ALEX[0]["id"]
    assert diff == {"status": "it-happens-now"}


def test_row_without_id_is_a_new_activity_with_form_defaults():
    df = _csv_df(_activities())
    new = {h: "" for h in df.columns} | {"Title": "Kubernetes basics", "Type": "webinar", "Expected h": "1,5",
                                          "Source": "Microsoft Learn", "Cost": "0"}
    df = pd.concat([df, pd.DataFrame([new])], ignore_index=True)
    plan = _plan(df)
    assert plan.ok, plan.errors
    assert len(plan.new) == 1
    rec = plan.new[0]
    assert rec["title"] == "Kubernetes basics"
    assert rec["activity_type"] == "webinar"
    assert rec["status"] == "planned"          # blank: the form's default
    assert rec["cost_currency"] == "PLN"       # blank: base currency
    assert rec["priority"] == 2
    assert rec["duration_minutes"] == 90
    assert rec["provider_id"] == "p-ms"
    assert rec["id"] is None


def test_import_never_deletes_activities_missing_from_the_file():
    df = _csv_df(_activities()).iloc[:1]
    plan = _plan(df)
    assert plan.ok, plan.errors
    assert plan.new == [] and plan.updates == []
    assert plan.unchanged == 1  # the others stay on the roadmap, untouched


def test_unknown_id_is_added_as_a_new_activity():
    df = _csv_df(_activities())
    df.loc[1, "Id"] = "not-an-id"
    plan = _plan(df)
    assert plan.ok, plan.errors
    assert plan.updates == []
    assert len(plan.new) == 1
    assert plan.new[0]["title"] == ALEX[1]["title"]
    assert plan.new[0]["id"] is None


def test_same_unknown_id_twice_is_still_refused():
    df = _csv_df(_activities()).iloc[:2].copy()
    df.loc[0, "Id"] = "not-an-id"
    df.loc[1, "Id"] = "not-an-id"
    plan = _plan(df)
    assert any("appears twice" in e for e in plan.errors)


def test_invalid_choice_names_the_value_and_the_column():
    df = _csv_df(_activities())
    df.loc[0, "Type"] = "lecture"
    plan = _plan(df)
    assert not plan.ok
    assert any("“lecture” is not a valid Type" in e for e in plan.errors)


def test_archived_and_unknown_sources_are_refused():
    df = _csv_df(_activities())
    df.loc[0, "Source"] = "Old meetup"
    df.loc[1, "Source"] = "Nobody's blog"
    plan = _plan(df)
    assert any("“Old meetup” is archived" in e for e in plan.errors)
    assert any("no learning source called “Nobody's blog”" in e for e in plan.errors)


def test_bad_date_and_negative_cost_are_reported_per_row():
    df = _csv_df(_activities())
    df.loc[0, "Start"] = "31/02/2026"
    df.loc[1, "Cost"] = "-5"
    plan = _plan(df)
    assert any("is not a date" in e for e in plan.errors)
    assert any("Cost cannot be negative" in e for e in plan.errors)


def test_end_before_start_is_refused_as_in_the_grid():
    df = _csv_df(_activities())
    df.loc[0, "Start"] = "2030-01-10"
    df.loc[0, "End"] = "2030-01-01"
    plan = _plan(df)
    assert any("before the start date" in e for e in plan.errors)


def test_priority_label_change_is_an_update():
    df = _csv_df(_activities())
    df.loc[0, "Priority"] = "5 – Parked"
    plan = _plan(df)
    assert plan.ok, plan.errors
    assert plan.updates[0][1] == {"priority": 5}


def test_missing_title_column_is_a_file_error():
    df = _csv_df(_activities()).drop(columns=["Title"])
    plan = _plan(df)
    assert plan.errors == ["The file needs a Title column."]


def test_unknown_column_is_refused_so_nothing_is_silently_dropped():
    df = _csv_df(_activities())
    df["Favourite colour"] = "blue"
    plan = _plan(df)
    assert not plan.ok
    assert "Favourite colour" in plan.errors[0]


def test_csv_with_commas_is_read_too():
    text = "Title,Type,Status\nSC-200 exam,exam,planned\n"
    df = read_upload("plain.csv", text.encode("utf-8"))
    plan = _plan(df, activities=[])
    assert plan.ok, plan.errors
    assert plan.new[0]["title"] == "SC-200 exam"


def test_unsupported_and_corrupt_files_are_upload_errors():
    with pytest.raises(UploadError, match="csv or .xlsx"):
        read_upload("roadmap.pdf", b"%PDF")
    with pytest.raises(UploadError, match="could not be read"):
        read_upload("roadmap.xlsx", b"not a zip file")


def test_oversized_file_is_refused():
    with pytest.raises(UploadError, match="larger than"):
        read_upload("roadmap.csv", b"x" * (2 * 1024 * 1024 + 1))


def test_xlsx_dates_are_real_dates_in_excel():
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(to_xlsx_bytes(export_frame(_activities(), PROVIDERS))))
    ws = wb["Roadmap"]
    headers = [c.value for c in ws[1]]
    start_col = headers.index("Start") + 1
    assert ws.cell(row=2, column=start_col).number_format == "yyyy-mm-dd"
    assert ws.cell(row=2, column=start_col).value is not None
