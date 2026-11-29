from __future__ import annotations

from datetime import date

from app_ui.data.credentials_view import (
    credential_state,
    planned_renewal,
    renewal_window_opens,
    suggested_renewal,
    validity_used,
)
from app_ui.data.mock_repo import MockRepository
from tests.conftest import TODAY

T = date(2026, 11, 29)


def cred(**kw):
    return {"id": "c", "cert_id": "AZ-104", "name": "Azure Admin", "issuer": "Microsoft", "kind": "certification",
            "earned": "2024-02-10", "expires": "2027-02-10"} | kw


def test_states():
    assert credential_state(cred(expires=None), T) == "no-expiry"
    assert credential_state(cred(expires="2026-11-01"), T) == "expired"
    assert credential_state(cred(expires="2026-12-20"), T) == "renew-now"
    assert credential_state(cred(expires="2027-02-10"), T) == "renew-soon"
    assert credential_state(cred(expires="2028-03-31"), T) == "active"


def test_validity_and_window():
    assert validity_used(cred(earned="2026-01-01", expires="2027-01-01"), date(2026, 7, 2)) == 182 / 365
    assert validity_used(cred(earned=None), T) is None
    assert renewal_window_opens(cred()) == date(2026, 8, 14)


def test_planned_renewal_matches_demo_data():
    acts = MockRepository({}, "alex", TODAY).list_activities()
    assert planned_renewal(cred(cert_id="AZ-500"), acts)["code"] == "AZ-500-R"
    assert planned_renewal(cred(cert_id="AZ-104"), acts) is None  # its renewal item is already done
    assert planned_renewal(cred(cert_id="CISSP"), acts) is None


def test_suggested_renewal():
    item = suggested_renewal(cred(), T, [{"code": "AZ-104", "knowledge_area": "Operations", "level": "Intermediate"}])
    assert item["code"] == "AZ-104-R" and item["activity_type"] == "refresh"
    assert item["start_date"] == "2026-11-29"  # window already open, so start today
    assert item["end_date"] == "2027-02-09" and item["knowledge_area"] == "Operations" and item["priority"] == 1
    later = suggested_renewal(cred(expires="2028-06-01"), T)
    assert later["start_date"] == "2027-12-04"  # waits for the 180-day window
    assert planned_renewal(cred(), [later | {"id": "x"}])["code"] == "AZ-104-R"
