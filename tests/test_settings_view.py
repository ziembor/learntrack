from __future__ import annotations

from datetime import date
from decimal import Decimal

from app_ui.data.settings_view import convert, new_isc2_cycle, next_amf_due


def test_new_member_cycle():
    cycle, cred = new_isc2_cycle("CCSP", "member", date(2026, 1, 1))
    assert cycle["end"] == "2028-12-31" and cycle["amf_due"] == "2027-01-01" and cycle["amf_amount"] == 135
    assert cred["cert_id"] == "CCSP" and cred["expires"] == cycle["end"] and cred["issuer"] == "ISC2"


def test_new_associate_cycle():
    cycle, _ = new_isc2_cycle("CC", "associate", date(2026, 3, 15))
    assert cycle["end"] == "2027-03-14" and cycle["amf_amount"] == 50


def test_next_amf_due_rolls_forward_inside_cycle():
    cycle = {"amf_due": "2027-04-01", "end": "2028-03-31"}
    assert next_amf_due(cycle) is None  # 2028-04-01 is after the cycle ends
    assert next_amf_due({"amf_due": "2026-04-01", "end": "2028-03-31"}) == "2027-04-01"
    assert next_amf_due({"amf_due": None, "end": "2028-03-31"}) is None


def test_convert():
    rates = {"EUR": 1, "PLN": "4.24", "USD": 1.06}
    assert convert(100, "USD", "PLN", rates) == Decimal("400.00")
    assert convert(50, "EUR", "EUR", rates) == Decimal("50.00")
