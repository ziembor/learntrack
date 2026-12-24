from __future__ import annotations

import csv
import io
import zipfile

from app_ui.data.cpe_view import audit_pack, unclaimed_activities
from app_ui.data.mock_repo import MockRepository
from tests.conftest import TODAY


def test_unclaimed_activities():
    acts = [{"id": "a1", "title": "Webinar X", "status": "done"},
            {"id": "a2", "title": "Book Y", "status": "done"},
            {"id": "a3", "title": "Course Z", "status": "done"},
            {"id": "a4", "title": "Planned", "status": "planned"}]
    entries = [{"title": "something else", "activity_id": "a1"}, {"title": "  book y ", "activity_id": None}]
    assert [a["id"] for a in unclaimed_activities(acts, entries)] == ["a3"]


def test_audit_pack_contents():
    repo = MockRepository({}, "alex", TODAY)
    entries = repo.list_cpe_entries()
    project = next(e for e in entries if e["title"] == "Zero-trust network segmentation rollout")
    repo.attach_evidence(project["id"], "design/../plan.pdf", "application/pdf", b"%PDF-1.4 plan")
    pack = audit_pack("CISSP", entries, repo.list_evidence(), repo.get_evidence_payload)

    z = zipfile.ZipFile(io.BytesIO(pack))
    names = z.namelist()
    assert "claims.csv" in names and "README.txt" in names
    stored = [n for n in names if n.startswith("evidence/")]
    assert len(stored) == 1 and stored[0].endswith("/design_.._plan.pdf") and ".." not in stored[0].split("/")
    assert z.read(stored[0]) == b"%PDF-1.4 plan"

    rows = list(csv.DictReader(io.StringIO(z.read("claims.csv").decode())))
    assert len(rows) == len([e for e in entries if e["credential"] == "CISSP"])
    readme = z.read("README.txt").decode()
    assert "Claims without any evidence" in readme and "not stored" in readme  # demo files have no content


def _pack(claim, files):
    payloads = {f"f{i}": data for i, (_name, data) in enumerate(files)}
    evidence = [{"id": f"f{i}", "entry_id": "e1", "filename": name} for i, (name, _data) in enumerate(files)]
    entry = {"id": "e1", "title": "Webinar", "category": "webinar", "group": "A", "credits": 1.0,
             "activity_date": "2026-05-01", "credential": "CISSP", "exam_code": None, "summary": ""} | claim
    return zipfile.ZipFile(io.BytesIO(audit_pack("CISSP", [entry], evidence, payloads.get)))


def test_audit_pack_keeps_files_with_the_same_name():
    long = "x" * 80
    z = _pack({}, [("scan.pdf", b"1"), ("Scan.pdf", b"2"), ("scan_2.pdf", b"3"), (f"{long}1.pdf", b"4"),
                   (f"{long}2.pdf", b"5"), ("ś.pdf", b"6")])
    names = [n for n in z.namelist() if n.startswith("evidence/")]
    assert len({n.lower() for n in names}) == 6 and all(n.endswith(".pdf") for n in names)
    assert sorted(z.read(n) for n in names) == [b"1", b"2", b"3", b"4", b"5", b"6"]
    listed = next(csv.DictReader(io.StringIO(z.read("claims.csv").decode())))["evidence_files"]
    assert listed.split("; ") == names


def test_audit_pack_csv_has_no_formulas():
    z = _pack({"title": "=1+1", "summary": "@SUM(A1)", "exam_code": "+48"}, [])
    row = next(csv.DictReader(io.StringIO(z.read("claims.csv").decode())))
    assert (row["title"], row["summary"], row["exam_code"]) == ("'=1+1", "'@SUM(A1)", "'+48")
    assert row["credits"] == "1.0"


def test_claim_changes():
    from app_ui.data.cpe_view import claim_changes
    original = {"title": "Webinar", "category": "webinar", "group": "A", "credits": 1.0,
                "activity_date": "2026-05-01", "credential": "CISSP", "exam_code": None, "summary": ""}
    assert claim_changes(original, dict(original) | {"title": "  Webinar ", "summary": None}) == []
    changed = claim_changes(original, original | {"credits": 1.5, "group": "B", "summary": "Notes"})
    assert changed == ["Group: A → B", "Credits: 1 → 1.5", "Summary added"]


def test_validate_cpe_edit_keeps_own_exam_code():
    from backend.domain.workspace import validate_cpe_edit
    cycles = [{"credential": "CISSP", "body": "ISC2"}]
    claim = {"id": "e1", "title": "SC-200 exam", "category": "exam", "group": "A", "credits": 5,
             "activity_date": "2026-03-01", "credential": "CISSP", "exam_code": "SC-200", "summary": ""}
    # The exam is in passed_exams because this very claim recorded it: editing other fields stays valid ...
    assert validate_cpe_edit("e1", claim | {"credits": 6}, cycles, [claim], ["SC-200"]).ok
    # ... but switching to another exam that was already passed is still a retake.
    bad = validate_cpe_edit("e1", claim | {"exam_code": "AZ-500"}, cycles, [claim], ["SC-200", "AZ-500"])
    assert any("already passed" in e for e in bad.errors)
    # With a known pass date, moving the claim after it is a retake; correcting it to that date is not.
    from datetime import date
    passed = {"SC-200": date(2026, 2, 1)}
    assert validate_cpe_edit("e1", claim | {"credits": 6}, cycles, [claim], passed).ok
    assert validate_cpe_edit("e1", claim | {"activity_date": "2026-02-01"}, cycles, [claim], passed).ok
    assert not validate_cpe_edit("e1", claim | {"activity_date": "2026-04-01"}, cycles, [claim], passed).ok
