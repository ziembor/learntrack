"""Workspace-level logic over plain records (dicts), shared by the mock repository and the API.

Records use the same shape everywhere: ISO date strings, float money/credits, string ids.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import Any

from backend.domain import cpe_rules
from backend.domain.cpe_rules import CpeEntry, Cycle, CycleProgress, ValidationResult
from backend.domain.enums import OPEN_STATUSES, Status
from backend.domain.fx import normalize

Record = dict[str, Any]

COMMITTED_STATUSES = frozenset({s.value for s in Status} - {Status.PLANNED, Status.PREPARE, Status.ABANDON})
CREDENTIAL_DIFF_FIELDS = ("name", "credential_number", "earned", "expires")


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
    passed_exams: Iterable[str],
) -> ValidationResult:
    credential = entry.get("credential", "")
    cycle = next((c for c in cycles if c["credential"] == credential), None)
    profile = profile_for(cycle.get("body") if cycle else None)
    tier = profile.tier(credential, cycle.get("membership") or "member") if cycle else None
    return cpe_rules.validate_entry(
        to_entry(entry),
        profile,
        existing=[to_entry(e) for e in entries],
        passed_exam_codes=list(passed_exams),
        tier=tier,
    )


def validate_cpe_edit(
    entry_id: str,
    entry: Mapping[str, Any],
    cycles: Iterable[Mapping[str, Any]],
    entries: Iterable[Mapping[str, Any]],
    passed_exams: Iterable[str],
) -> ValidationResult:
    """Re-check an edited claim: it is not its own duplicate, and keeping its exam code is not a retake."""
    entries = list(entries)
    original = next((e for e in entries if str(e.get("id")) == str(entry_id)), None)
    if original is None:
        raise KeyError(entry_id)
    code = (entry.get("exam_code") or "").strip().upper()
    passed = list(passed_exams)
    if code and code == (original.get("exam_code") or "").strip().upper():
        passed = [p for p in passed if p.strip().upper() != code]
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


def transcript_preview(
    credentials: Iterable[Mapping[str, Any]], activities: Iterable[Mapping[str, Any]], transcript: Mapping[str, Any]
) -> Record:
    """Diff a (sample) MS Learn transcript against what the learner already has."""
    by_id = {c["cert_id"]: c for c in credentials}
    incoming = [c | {"kind": "certification"} for c in transcript["certifications"]] + [
        c | {"kind": "applied-skill", "expires": None} for c in transcript["applied_skills"]
    ]
    new, updated, unchanged = [], [], []
    for c in incoming:
        have = by_id.get(c["cert_id"])
        if have is None:
            new.append(c)
            continue
        changes = {k: [have.get(k), c.get(k)] for k in CREDENTIAL_DIFF_FIELDS if have.get(k) != c.get(k)}
        (updated if changes else unchanged).append(c | {"changes": changes})
    known_codes = {a["code"] for a in activities}
    new_activities = [m | {"kind": "module"} for m in transcript["modules"] if m["code"] not in known_codes] + [
        lp | {"kind": "learning-path"} for lp in transcript["learning_paths"] if lp["code"] not in known_codes
    ]
    return {
        "source": transcript["source"],
        "fetched_at": transcript["fetched_at"],
        "new_credentials": new,
        "updated_credentials": updated,
        "unchanged_credentials": unchanged,
        "new_activities": new_activities,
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
    }


IMPORT_PROVIDER_CODE = "mslearn"  # platform entry set on imported activities (ADR-20)


def activity_from_import(m: Mapping[str, Any]) -> Record:
    return {
        "code": m["code"],
        "title": m["title"],
        "activity_type": "course",
        "delivery_method": "Online Self-Paced",
        "level": "Intermediate",
        "knowledge_area": "Security",
        "status": "done",
        "priority": 3,
        "start_date": m["completed"],
        "end_date": m["completed"],
        "exam_date": None,
        "duration_minutes": m["duration_minutes"],
        "cost_amount": 0,
        "cost_currency": "USD",
        "funding_source": "subscription",
        "pathway": "MS Learn import",
    }


def validation_to_dict(r: ValidationResult) -> Record:
    return {"credits": float(r.credits), "errors": r.errors, "warnings": r.warnings, "ok": r.ok}


def validation_from_dict(d: Mapping[str, Any]) -> ValidationResult:
    return ValidationResult(credits=Decimal(str(d["credits"])), errors=list(d["errors"]), warnings=list(d["warnings"]))
