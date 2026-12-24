"""Team rules for corporate tenants (ADR-18): roles, skill matrix, budgets. Pure functions, no I/O."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from backend.domain import workspace as ws
from backend.domain.enums import KnowledgeArea
from backend.domain.fx import normalize

Record = dict[str, Any]

ROLES = ("learner", "manager", "tenant_admin")
ROLE_LABELS = {"learner": "Learner", "manager": "Manager / Auditor", "tenant_admin": "Tenant Admin"}
_RANK = {r: i for i, r in enumerate(ROLES)}


def is_email(text: str) -> bool:
    """Good enough to catch a typing mistake; only the sign-in provider can say that an address is real."""
    return len(text) <= 320 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", text) is not None


class LastAdminError(ValueError):
    """A corporate tenant must keep at least one Tenant Admin."""


def has_role(role: str, minimum: str) -> bool:
    """Roles include the ones below them: tenant_admin ⊇ manager ⊇ learner."""
    return _RANK.get(role, -1) >= _RANK[minimum]


def effective_role(role: str, tenant_kind: str) -> str:
    """The owner of a personal workspace administers it; there is no team to manage."""
    return "tenant_admin" if tenant_kind == "personal" else role


def check_last_admin(members: Iterable[Mapping[str, Any]], member_id: str, new_role: str) -> None:
    admins = [m for m in members if m["role"] == "tenant_admin"]
    if new_role != "tenant_admin" and len(admins) == 1 and str(admins[0]["id"]) == str(member_id):
        raise LastAdminError("Keep at least one Tenant Admin: promote someone else first.")


# ---- skill matrix -------------------------------------------------------------------------------
def done_hours(activity: Mapping[str, Any]) -> float:
    """Real hours if logged, otherwise expected hours; only finished (status done) work counts."""
    if activity.get("status") != "done":
        return 0.0
    minutes = activity.get("actual_minutes")
    if minutes is None:
        minutes = activity.get("duration_minutes") or 0
    return round(float(minutes) / 60.0, 2)


def active_credentials(credentials: Iterable[Mapping[str, Any]], today: date) -> list[str]:
    out = []
    for c in credentials:
        expires = ws.to_date(c.get("expires")) if c.get("expires") else None
        if expires is None or expires >= today:
            out.append(c["cert_id"])
    return sorted(out)


def skill_matrix(members: Iterable[Mapping[str, Any]], today: date) -> Record:
    """members: [{"member": {...}, "activities": [...], "credentials": [...]}].

    Returns {"areas": [...], "rows": [{"member", "hours": {area: h}, "total", "credentials"}]},
    with a column only for areas somebody has hours in, in the order of the KnowledgeArea enum.
    """
    rows, used = [], set()
    for m in members:
        hours: dict[str, float] = {}
        for a in m["activities"]:
            h = done_hours(a)
            area = a.get("knowledge_area")
            if h and area:
                hours[area] = round(hours.get(area, 0.0) + h, 2)
        used |= set(hours)
        rows.append({"member": dict(m["member"]), "hours": hours, "total": round(sum(hours.values()), 2),
                     "credentials": active_credentials(m["credentials"], today)})
    order = [k.value for k in KnowledgeArea]
    areas = [a for a in order if a in used] + sorted(used - set(order))
    rows.sort(key=lambda r: (-r["total"], r["member"].get("display_name", "")))
    return {"areas": areas, "rows": rows}


# ---- budgets ----------------------------------------------------------------------------------------
def budget_summary(cost_centers: Iterable[Mapping[str, Any]], members: Iterable[Mapping[str, Any]],
                   base: str, rates: Mapping[str, Any], year: int) -> list[Record]:
    """Employer-funded spend per cost center for `year`, in the tenant's base currency, against its budget.

    members: [{"member": {"cost_center_id": ...}, "activities": [...]}]. Members without a cost center
    are reported under an "Unassigned" row (budget 0).
    """
    spent: dict[str | None, Decimal] = {}
    people: dict[str | None, int] = {}
    for m in members:
        cc = m["member"].get("cost_center_id")
        people[cc] = people.get(cc, 0) + 1
        rows = ws.spend_rows(m["activities"], base, rates, year)
        employer = sum((Decimal(str(r["amount_base"])) for r in rows if r.get("funding_source") == "employer-budget"),
                       Decimal(0))
        spent[cc] = spent.get(cc, Decimal(0)) + employer
    out = []
    for cc in cost_centers:
        budget = normalize(cc["annual_budget"], cc["currency"], base, rates)
        used = spent.get(str(cc["id"]), Decimal(0))
        out.append(_budget_row(cc["id"], cc["code"], cc["name"], budget, used, people.get(str(cc["id"]), 0), base))
    if spent.get(None) or people.get(None):
        out.append(_budget_row(None, "—", "Unassigned", Decimal(0), spent.get(None, Decimal(0)),
                               people.get(None, 0), base))
    return out


def _budget_row(cc_id: Any, code: str, name: str, budget: Decimal, used: Decimal, people: int, base: str) -> Record:
    pct = float(used / budget) if budget else (1.0 if used else 0.0)
    state = "over" if used > budget else "near" if pct >= 0.85 else "ok"
    return {"cost_center_id": None if cc_id is None else str(cc_id), "code": code, "name": name,
            "budget": float(round(budget, 2)), "spent": float(round(used, 2)),
            "remaining": float(round(budget - used, 2)), "pct": round(pct, 4), "state": state,
            "members": people, "currency": base}


DOMAIN_TAKEN = "This domain is already mapped for that sign-in provider."


def member_cycles(cycles: list[dict]) -> dict:
    """What a member record says about CPE cycles: the certifications, and each cycle, newest first."""
    periods = sorted(({k: c[k] for k in ("credential", "start", "end")} for c in cycles),
                     key=lambda c: str(c["start"]), reverse=True)
    return {"cycles": sorted({c["credential"] for c in cycles}),
            "cycle_periods": sorted(periods, key=lambda c: c["credential"])}
