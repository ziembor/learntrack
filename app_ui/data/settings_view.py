"""Settings helpers shared with onboarding: new ISC2 cycles, maintenance-fee roll-forward, FX conversion."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping

from backend.domain.cpe_rules import ISC2_PROFILE, add_months
from backend.domain.fx import normalize

ISC2_CERTS = ["CISSP", "CCSP", "SSCP", "CC", "CSSLP", "CGRC", "ISSAP", "ISSEP", "ISSMP"]
# Annual maintenance fee in USD (placeholder values; check the current ISC2 fee schedule).
ISC2_AMF = {"member": 135, "associate": 50}


def new_isc2_cycle(cert: str, membership: str, start: date) -> tuple[dict, dict]:
    """The cycle record and the matching credential for an ISC2 certification."""
    years = ISC2_PROFILE.cycle_years[membership]
    end = add_months(start, 12 * years) - timedelta(days=1)
    cycle = {"credential": cert, "body": "ISC2", "membership": membership, "start": start.isoformat(),
             "end": end.isoformat(), "amf_amount": ISC2_AMF[membership], "amf_currency": "USD",
             "amf_due": add_months(start, 12).isoformat(), "amf_paid": False}
    credential = {"cert_id": cert, "name": cert, "issuer": "ISC2", "kind": "certification", "credential_number": "",
                  "earned": start.isoformat(), "expires": end.isoformat(), "source": "manual", "badge_url": ""}
    return cycle, credential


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
