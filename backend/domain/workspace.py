"""Workspace-level logic over plain records (dicts), shared by the mock repository and the API.

Records use the same shape everywhere: ISO date strings, float money/credits, string ids.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import Any

from backend.domain import cpe_rules
from backend.domain.cpe_rules import CpeEntry, Cycle, CycleProgress, ValidationResult
from backend.domain.enums import OPEN_STATUSES, Status
from backend.domain.fx import normalize

Record = dict[str, Any]
PassedExams = Collection[str] | Mapping[str, date | None]  # codes, with the pass date when it is known

COMMITTED_STATUSES = frozenset({s.value for s in Status} - {Status.PLANNED, Status.PREPARE, Status.ABANDON})
CREDENTIAL_DIFF_FIELDS = ("name", "credential_number", "earned", "expires", "exams")


def to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def to_entry(rec: Mapping[str, Any]) -> CpeEntry:
    return CpeEntry(
        id=str(rec.get("id") or ""),
        title=rec.get("title", ""),
        category=rec.get("category", ""),
        group=rec.get("group", "A"),
        credits=Decimal(str(rec.get("credits") or 0)),
        activity_date=to_date(rec.get("activity_date")) or date.min,
        credential=rec.get("credential", ""),
        exam_code=rec.get("exam_code") or None,
        summary=rec.get("summary") or "",
    )


def to_cycle(rec: Mapping[str, Any]) -> Cycle:
    return Cycle(
        credential=rec["credential"],
        membership=rec["membership"],
        start=to_date(rec["start"]),
        end=to_date(rec["end"]),
        amf_amount=Decimal(str(rec.get("amf_amount", 0))),
        amf_currency=rec.get("amf_currency", "USD"),
        amf_paid=bool(rec.get("amf_paid")),
    )


def profile_for(body: str | None) -> cpe_rules.RuleProfile:
    return cpe_rules.PROFILES.get(body or "ISC2", cpe_rules.ISC2_PROFILE)


def body_for(cycles: Iterable[Mapping[str, Any]], credential: str) -> str:
    return next((c.get("body") or "ISC2" for c in cycles if c["credential"] == credential), "ISC2")


def validate_cpe(
    entry: Mapping[str, Any],
    cycles: Iterable[Mapping[str, Any]],
    entries: Iterable[Mapping[str, Any]],
    passed_exams: PassedExams,
) -> ValidationResult:
    credential = entry.get("credential", "")
    cycle = next((c for c in cycles if c["credential"] == credential), None)
    profile = profile_for(cycle.get("body") if cycle else None)
    tier = profile.tier(credential, cycle.get("membership") or "member") if cycle else None
    return cpe_rules.validate_entry(
        to_entry(entry),
        profile,
        existing=[to_entry(e) for e in entries],
        passed_exams=passed_exams,
        tier=tier,
    )


def validate_cpe_edit(
    entry_id: str,
    entry: Mapping[str, Any],
    cycles: Iterable[Mapping[str, Any]],
    entries: Iterable[Mapping[str, Any]],
    passed_exams: PassedExams,
) -> ValidationResult:
    """Re-check an edited claim: it is not its own duplicate, and keeping its exam code is not a retake.

    When the pass date is known, moving the claim to another date is checked like a new claim.
    """
    entries = list(entries)
    original = next((e for e in entries if str(e.get("id")) == str(entry_id)), None)
    if original is None:
        raise KeyError(entry_id)
    code = cpe_rules.exam_key(entry.get("exam_code"))
    passed = cpe_rules.passed_on_by_code(passed_exams)
    same_date = to_date(entry.get("activity_date")) == to_date(original.get("activity_date"))
    if code == cpe_rules.exam_key(original.get("exam_code")) and (same_date or passed.get(code) is None):
        passed.pop(code, None)
    return validate_cpe({**entry, "id": str(entry_id)}, cycles, entries, passed)


def cycle_summary(
    cycles: Iterable[Mapping[str, Any]], entries: Iterable[Mapping[str, Any]], today: date
) -> list[tuple[Record, CycleProgress, Decimal]]:
    domain_entries = [to_entry(e) for e in entries]
    out = []
    for rec in cycles:
        cycle = to_cycle(rec)
        profile = profile_for(rec.get("body"))
        progress = cpe_rules.cycle_progress(domain_entries, cycle, profile, today)
        out.append((dict(rec), progress, cpe_rules.rollover(domain_entries, cycle, profile)))
    return out


def progress_to_dict(p: CycleProgress) -> Record:
    d = asdict(p)
    return {k: (float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v) for k, v in d.items()}


def progress_from_dict(d: Mapping[str, Any]) -> CycleProgress:
    kwargs: Record = {}
    for k, v in d.items():
        if k == "grace_end":
            kwargs[k] = to_date(v)
        elif k in ("days_left", "state", "missed_years"):
            kwargs[k] = v
        else:
            kwargs[k] = Decimal(str(v))
    return CycleProgress(**kwargs)


def spend_rows(
    activities: Iterable[Mapping[str, Any]], base: str, rates: Mapping[str, Any], year: int | None = None
) -> list[Record]:
    rows = []
    for a in activities:
        amount = a.get("cost_amount") or 0
        if not amount:
            continue
        when = to_date(a.get("start_date")) or to_date(a.get("end_date"))
        if year and (when is None or when.year != year):
            continue
        ccy = a.get("cost_currency") or base
        rows.append(
            {
                "activity_id": str(a["id"]),
                "title": a["title"],
                "status": a["status"],
                "funding_source": a.get("funding_source") or "unassigned",
                "amount": float(amount),
                "currency": ccy,
                "amount_base": float(normalize(amount, ccy, base, rates)),
                "committed": a["status"] in COMMITTED_STATUSES,
                "open": a["status"] in OPEN_STATUSES,
                "year": when.year if when else None,
            }
        )
    return rows


def _match_credentials(
    credentials: list[Mapping[str, Any]], incoming: list[Mapping[str, Any]]
) -> dict[int, Mapping[str, Any]]:
    """Pair transcript certifications with stored credentials: by number, then id, then name. Each row once."""
    matched: dict[int, Mapping[str, Any]] = {}
    claimed: set[int] = set()
    for key in ("credential_number", "cert_id", "name"):
        for i, c in enumerate(incoming):
            wanted = str(c.get(key) or "").casefold()
            if i in matched or not wanted:
                continue
            for j, have in enumerate(credentials):
                if j not in claimed and str(have.get(key) or "").casefold() == wanted:
                    matched[i] = have
                    claimed.add(j)
                    break
    return matched


def _merged_value(field: str, have: Any, new: Any) -> Any:
    """What a field becomes on import: nothing is emptied, expiry never moves earlier, exams only accumulate."""
    if field == "exams":
        known = {e["code"] for e in have or []}
        return list(have or []) + [e for e in new or [] if e["code"] not in known]
    if not new:
        return have
    if field == "expires" and have and str(new) < str(have):
        return have
    return new


def transcript_preview(
    credentials: Iterable[Mapping[str, Any]], passed_exams: PassedExams, transcript: Mapping[str, Any]
) -> Record:
    """Diff a parsed MS Learn transcript (see ``mslearn_transcript``) against what the learner already has."""
    credentials = list(credentials)
    incoming = [c | {"kind": "certification"} for c in transcript["certifications"]]
    matched = _match_credentials(credentials, incoming)
    used_ids = {c["cert_id"] for c in credentials}
    new, updated, unchanged = [], [], []
    for i, c in enumerate(incoming):
        have = matched.get(i)
        if have is None:
            if c["cert_id"] in used_ids:  # cert_id is unique per learner
                c = c | {"cert_id": c["credential_number"][:64]}
            used_ids.add(c["cert_id"])
            new.append(c)
            continue
        changes = {}
        for k in CREDENTIAL_DIFF_FIELDS:
            old = have.get(k) or ([] if k == "exams" else None)
            value = _merged_value(k, old, c.get(k))
            if (value or None) != (old or None):
                changes[k] = [old, value]
        (updated if changes else unchanged).append(c | {"cert_id": have["cert_id"], "changes": changes})
    passed = cpe_rules.passed_on_by_code(passed_exams)
    attached = {e["code"] for c in incoming for e in c["exams"]}
    return {
        "new_credentials": new,
        "updated_credentials": updated,
        "unchanged_credentials": unchanged,
        "new_exams": [e for e in transcript["passed_exams"] if e["code"] not in passed],
        # recorded earlier without a date: the transcript supplies it
        "dated_exams": [e for e in transcript["passed_exams"] if e["code"] in passed and passed[e["code"]] is None],
        "unmatched_exams": [e for e in transcript["passed_exams"] if e["code"] not in attached],
    }


def credential_from_import(c: Mapping[str, Any]) -> Record:
    return {
        "cert_id": c["cert_id"],
        "name": c["name"],
        "issuer": "Microsoft",
        "kind": c["kind"],
        "credential_number": c.get("credential_number", ""),
        "earned": c.get("earned"),
        "expires": c.get("expires"),
        "source": "mslearn",
        "badge_url": "",
        "exams": list(c.get("exams") or []),
    }


def validation_to_dict(r: ValidationResult) -> Record:
    return {"credits": float(r.credits), "errors": r.errors, "warnings": r.warnings, "ok": r.ok}


def validation_from_dict(d: Mapping[str, Any]) -> ValidationResult:
    return ValidationResult(credits=Decimal(str(d["credits"])), errors=list(d["errors"]), warnings=list(d["warnings"]))
