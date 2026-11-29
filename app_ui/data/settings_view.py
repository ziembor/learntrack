"""Settings helpers shared with onboarding: new CPE cycles, maintenance-fee roll-forward, FX conversion."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping

from backend.domain.cpe_rules import ISC2_PROFILE, PROFILES, add_months
from backend.domain.fx import normalize

ISC2_CERTS = list(ISC2_PROFILE.certifications)
# Annual maintenance fee in USD (placeholder values; check the current ISC2 fee schedule).
ISC2_AMF = {"member": 135, "associate": 50}
# Default fee suggested when adding a cycle, in USD. Placeholders: the learner can change it,
# and ISACA/PMI fees differ for members and non-members. ISACA bills yearly, PMI once per cycle.
DEFAULT_FEE = {"ISC2": ISC2_AMF, "ISACA": {"member": 45}, "PMI": {"member": 60}}


def new_cycle(body: str, cert: str, membership: str, start: date,
              fee: float | None = None) -> tuple[dict, dict]:
    """The cycle record and the matching credential for a certification of any supported body."""
    profile = PROFILES[body]
    years = profile.cycle_years[profile.tier(cert, membership)]
    end = add_months(start, 12 * years) - timedelta(days=1)
    if fee is None:
        fee = DEFAULT_FEE.get(body, {}).get(membership, 0)
    # Yearly fees fall due a year after the start (ISACA: on 31 December); a per-cycle renewal fee at the end.
    if profile.fee_per_cycle:
        due = end
    elif profile.fee_due_year_end:
        due = date(start.year, 12, 31)
    else:
        due = add_months(start, 12)
    cycle = {"credential": cert, "body": body, "membership": membership, "start": start.isoformat(),
             "end": end.isoformat(), "amf_amount": fee, "amf_currency": "USD",
             "amf_due": due.isoformat(), "amf_paid": False}
    credential = {"cert_id": cert, "name": cert, "issuer": body, "kind": "certification", "credential_number": "",
                  "earned": start.isoformat(), "expires": end.isoformat(), "source": "manual", "badge_url": ""}
    return cycle, credential


def new_isc2_cycle(cert: str, membership: str, start: date) -> tuple[dict, dict]:
    """The cycle record and the matching credential for an ISC2 certification."""
    return new_cycle("ISC2", cert, membership, start)


def requirement_text(body: str, cert: str, membership: str = "member") -> str:
    """One line on what keeping this certification valid takes, e.g. for the add-cycle dialog."""
    p = PROFILES[body]
    tier = p.tier(cert, membership)
    total, a = p.required_total[tier], p.required_group_a[tier]
    parts = [f"{total:g} {p.unit} over {p.cycle_years[tier]} years"]
    if a and a < total:
        parts.append(f"at least {a:g} {p.group_labels['A']}, at most {total - a:g} {p.group_labels['B']}")
    if p.annual_minimum.get(tier):
        parts.append(f"at least {p.annual_minimum[tier]:g} every calendar year")
    return " · ".join(parts)


def next_amf_due(cycle: Mapping[str, Any]) -> str | None:
    """After paying: the next fee is due a year later, unless that falls after the cycle ends."""
    due = date.fromisoformat(str(cycle["amf_due"])[:10]) if cycle.get("amf_due") else None
    end = date.fromisoformat(str(cycle["end"])[:10])
    if due is None:
        return None
    nxt = add_months(due, 12)
    return nxt.isoformat() if nxt <= end else None


def convert(amount: float, ccy: str, base: str, rates: Mapping[str, Any]) -> Decimal:
    return normalize(amount, ccy, base, rates)
