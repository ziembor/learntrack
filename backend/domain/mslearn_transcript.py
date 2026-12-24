"""Read a Microsoft Learn transcript pasted as text (select all and copy on the transcript page).

Only two tables are used: "Active certifications" and "Passed exams". A certification gets the exams that were
passed on the day it was earned; the transcript itself does not link them. Everything else on the page is ignored.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

MAX_CHARS = 200_000

CERT_HEADING, CERT_COLUMNS = "active certifications", "certification title"
EXAM_HEADING, EXAM_COLUMNS = "passed exams", "exam title"
# A line equal to one of these ends the table above it.
OTHER_HEADINGS = frozenset({
    CERT_HEADING, EXAM_HEADING, "applied skills", "historical certifications", "past certifications",
    "exams", "training", "learning paths", "modules", "show less",
})
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

_DATE = r"[A-Za-z]{3,9}\.? \d{1,2}, \d{4}"
CERT_ROW = re.compile(rf"^(.+?)\s+(\S+)\s+({_DATE})\s+({_DATE}|N/A)$")
EXAM_ROW = re.compile(rf"^(.+?)\s+(\S+)\s+({_DATE})$")
ROLE_BASED_CODE = re.compile(r"^[A-Z]{2}-\d{3}$")  # AZ-104, MS-700; not the older numbers such as 345


class TranscriptError(ValueError):
    """The pasted text cannot be read. The message is shown to the learner."""


def _date(text: str) -> str:
    month, day, year = text.replace(",", "").replace(".", "").split()
    try:
        return date(int(year), MONTHS.index(month[:3].lower()) + 1, int(day)).isoformat()
    except ValueError:
        raise TranscriptError(f"Unknown date “{text}”. Set the transcript page to English and copy it again.") from None


def _table(lines: list[str], heading: str, columns: str, row: re.Pattern[str], title: str) -> list[re.Match[str]]:
    # The heading can also appear in page navigation, so it counts only when the column header follows it.
    start = next((i + 2 for i, line in enumerate(lines[:-1])
                  if line.casefold() == heading and lines[i + 1].casefold().startswith(columns)), None)
    if start is None:
        raise TranscriptError(f"The “{title}” table was not found. Open your transcript on Microsoft Learn in "
                              "English, select the whole page (Ctrl+A), copy it and paste it here.")
    rows = []
    for line in lines[start:]:
        folded = line.casefold()
        if folded.startswith("show more"):
            raise TranscriptError(f"“{title}” is collapsed. Choose “Show more” on the transcript page, then copy it "
                                  "again.")
        if folded in OTHER_HEADINGS:
            break
        match = row.match(line)
        if match is None:
            if "\t" in line:  # a table row we do not understand: stop rather than import part of the table
                raise TranscriptError(f"Cannot read this row of “{title}”: {line[:120]}")
            break
        rows.append(match)
    return rows


def _certification_id(number: str, exams: list[dict[str, str]], all_certs_by_code: dict[str, int]) -> str:
    """The exam code when it identifies this certification alone (so renewal planning matches it), else the number."""
    if len(exams) == 1 and ROLE_BASED_CODE.match(exams[0]["code"]) and all_certs_by_code[exams[0]["code"]] == 1:
        return exams[0]["code"]
    return number[:64]


def parse_transcript(text: str) -> dict[str, Any]:
    """``{"certifications": [...], "passed_exams": [...]}`` with ISO dates; each certification lists its exams."""
    if len(text) > MAX_CHARS:
        raise TranscriptError("That is too much text for a transcript.")
    lines = [line for line in (raw.replace("\xa0", " ").strip() for raw in text.splitlines()) if line]
    cert_rows = _table(lines, CERT_HEADING, CERT_COLUMNS, CERT_ROW, "Active certifications")
    exam_rows = _table(lines, EXAM_HEADING, EXAM_COLUMNS, EXAM_ROW, "Passed exams")

    exams: dict[str, dict[str, str]] = {}
    pass_dates: dict[str, set[str]] = {}
    for m in exam_rows:
        name, code, passed = m.group(1).strip(), m.group(2).upper()[:64], _date(m.group(3))
        exam = exams.setdefault(code, {"code": code, "title": name, "passed": passed})
        exam["passed"] = min(exam["passed"], passed)  # an exam listed twice was first passed on the earlier date
        pass_dates.setdefault(code, set()).add(passed)

    certs: dict[str, dict[str, Any]] = {}
    for m in cert_rows:
        name, number, earned, expires = m.groups()
        certs.setdefault(number, {
            "name": name.strip(),
            "credential_number": number[:128],
            "earned": _date(earned),
            "expires": None if expires == "N/A" else _date(expires),
        })

    for c in certs.values():
        c["exams"] = [e for e in exams.values() if c["earned"] in pass_dates[e["code"]]]
    by_code: dict[str, int] = {}
    for c in certs.values():
        for e in c["exams"]:
            by_code[e["code"]] = by_code.get(e["code"], 0) + 1
    for number, c in certs.items():
        c["cert_id"] = _certification_id(number, c["exams"], by_code)

    return {"certifications": list(certs.values()), "passed_exams": list(exams.values())}
