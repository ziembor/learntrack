"""Credentials page helpers: renewal state, linked roadmap renewals, suggested renewal items (pure, testable)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from backend.domain.enums import OPEN_STATUSES
from backend.domain.workspace import to_date

Record = Mapping[str, Any]

# Microsoft role-based certifications can be renewed online in the 180 days before they expire.
RENEWAL_WINDOW_DAYS = {"Microsoft": 180}
DEFAULT_WINDOW_DAYS = 180

STATES = ("expired", "renew-now", "renew-soon", "active", "no-expiry")
STATE_LABEL = {
    "expired": "Expired", "renew-now": "Renew now", "renew-soon": "Renew soon", "active": "Active",
    "no-expiry": "Does not expire",
}


def credential_state(c: Record, today: date) -> str:
    exp = to_date(c.get("expires"))
    if exp is None:
        return "no-expiry"
    days = (exp - today).days
    if days < 0:
        return "expired"
    if days <= 30:
        return "renew-now"
    if days <= 90:
        return "renew-soon"
    return "active"


def validity_used(c: Record, today: date) -> float | None:
    """Share of the validity period already used (0..1), or None without both dates."""
    earned, exp = to_date(c.get("earned")), to_date(c.get("expires"))
    if not earned or not exp or exp <= earned:
        return None
    return min(max((today - earned).days / (exp - earned).days, 0.0), 1.0)


def renewal_window_opens(c: Record) -> date | None:
    exp = to_date(c.get("expires"))
    if exp is None:
        return None
    return exp - timedelta(days=RENEWAL_WINDOW_DAYS.get(c.get("issuer", ""), DEFAULT_WINDOW_DAYS))


def planned_renewal(c: Record, activities: Iterable[Record]) -> Record | None:
    """An open roadmap item that renews this credential (renewal assessment or a retake), soonest first."""
    cert = str(c.get("cert_id") or "").upper()
    if not cert:
        return None
    found = []
    for a in activities:
        if a.get("status") not in OPEN_STATUSES:
            continue
        code = str(a.get("code") or "").upper()
        title = str(a.get("title") or "").upper()
        kind = a.get("activity_type")
        if code == f"{cert}-R" or (kind == "refresh" and (code.startswith(cert) or cert in title)) \
                or (kind == "exam" and code == cert):
            found.append(a)
    found.sort(key=lambda a: to_date(a.get("start_date")) or to_date(a.get("end_date")) or date.max)
    return found[0] if found else None


def suggested_renewal(c: Record, today: date, activities: Iterable[Record] = ()) -> Record:
    """A roadmap item that renews *c* inside its renewal window, ready for upsert_activity."""
    exp = to_date(c["expires"])
    opens = renewal_window_opens(c) or today
    start = max(today, opens)
    due = max(start, exp - timedelta(days=1)) if exp else start + timedelta(days=30)
    cert = c["cert_id"]
    # Reuse what we know from the activity that earned it (knowledge area, level).
    origin = next((a for a in activities if str(a.get("code") or "").upper() == cert.upper()), {})
    microsoft = c.get("issuer") == "Microsoft"
    days_left = (exp - today).days if exp else 999
    return {
        "code": f"{cert}-R",
        "title": f"{cert} {'annual renewal assessment' if microsoft else 'recertification'}",
        "activity_type": "refresh",
        "delivery_method": "Online Self-Paced",
        "level": origin.get("level", "Intermediate"),
        "knowledge_area": origin.get("knowledge_area", "Security"),
        "status": "planned",
        "priority": 0 if days_left <= 30 else 1,
        "start_date": start.isoformat(),
        "end_date": due.isoformat(),
        "exam_date": None,
        "duration_minutes": 90 if microsoft else 0,
        "cost_amount": 0,
        "cost_currency": "USD",
        "funding_source": "personal",
        "pathway": origin.get("pathway", ""),
        "comment": f"Renews {cert} before it expires on {exp:%d %b %Y}." if exp else None,
    }
