from __future__ import annotations

import pytest

from backend.domain import workspace as ws
from backend.domain.mslearn_transcript import MAX_CHARS, TranscriptError, parse_transcript
from tests.mslearn_sample import AZ500, EXAMS, LEGACY, SAMPLE, SC200, transcript


def by_number(parsed):
    return {c["credential_number"]: c for c in parsed["certifications"]}


def test_reads_both_tables_and_pairs_exams_by_date():
    parsed = parse_transcript(SAMPLE)
    certs = by_number(parsed)
    assert len(certs) == 3 and [e["code"] for e in parsed["passed_exams"]] == ["SC-200", "AZ-500", "414", "058"]
    az = certs["AAA111-000001"]
    assert (az["cert_id"], az["earned"], az["expires"]) == ("AZ-500", "2025-12-20", "2027-12-20")
    assert [e["code"] for e in az["exams"]] == ["AZ-500"]
    # an older numeric exam does not name the certification
    legacy = certs["AAA111-000003"]
    assert legacy["cert_id"] == "AAA111-000003" and legacy["expires"] is None and legacy["exams"][0]["code"] == "414"


def test_columns_separated_by_spaces_are_accepted():
    assert len(parse_transcript(SAMPLE.replace("\t", "    "))["certifications"]) == 3


def test_certification_without_a_same_day_exam_has_none():
    parsed = parse_transcript(transcript([AZ500], EXAMS[:1]))
    assert parsed["certifications"][0]["exams"] == []
    assert parsed["certifications"][0]["cert_id"] == "AAA111-000001"


def test_shared_exam_gives_distinct_ids():
    other = ("Microsoft Certified: Invented Expert", "AAA111-000009", AZ500[2], "N/A")
    ids = [c["cert_id"] for c in parse_transcript(transcript([AZ500, other], EXAMS))["certifications"]]
    assert ids == ["AAA111-000001", "AAA111-000009"]


@pytest.mark.parametrize(("text", "message"), [
    ("just some text", "was not found"),
    (SAMPLE.split("Passed exams\nExam title")[0], "Passed exams"),
    (SAMPLE.replace("Show less", "Show more"), "collapsed"),
    (SAMPLE.replace("Oct 30, 2026", "30.10.2026"), "Cannot read this row"),
    (SAMPLE.replace("Oct 30, 2026", "Paz 30, 2026"), "Unknown date"),
    ("x" * (MAX_CHARS + 1), "too much"),
])
def test_unreadable_text_is_refused(text, message):
    with pytest.raises(TranscriptError, match=message):
        parse_transcript(text)


def test_preview_matches_by_number_then_id_then_name():
    parsed = parse_transcript(transcript([AZ500, SC200, LEGACY], EXAMS))
    existing = [
        {"cert_id": "MY-AZ", "name": AZ500[0].upper(), "credential_number": "", "earned": None,
         "expires": "2028-01-01"},
        {"cert_id": "SC-200", "name": "SC-200", "credential_number": "OLD", "earned": None, "expires": None},
    ]
    preview = ws.transcript_preview(existing, ["sc-200"], parsed)
    assert [c["credential_number"] for c in preview["new_credentials"]] == ["AAA111-000003"]
    changes = {c["cert_id"]: c["changes"] for c in preview["updated_credentials"]}
    assert set(changes) == {"MY-AZ", "SC-200"}
    assert "expires" not in changes["MY-AZ"]  # never moved earlier
    assert changes["SC-200"]["expires"] == [None, "2027-10-31"]
    assert [e["code"] for e in preview["new_exams"]] == ["AZ-500", "414", "058"]
    assert [e["code"] for e in preview["unmatched_exams"]] == ["058"]


def test_preview_never_empties_a_value():
    parsed = parse_transcript(transcript([LEGACY], EXAMS))
    have = {"cert_id": "AAA111-000003", "name": LEGACY[0], "credential_number": "AAA111-000003",
            "earned": "2016-12-06", "expires": "2030-01-01", "exams": parsed["certifications"][0]["exams"]}
    preview = ws.transcript_preview([have], [], parsed)
    assert preview["updated_credentials"] == [] and len(preview["unchanged_credentials"]) == 1
