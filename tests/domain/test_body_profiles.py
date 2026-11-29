"""ISACA and PMI rule profiles (ADR-07): tiers, group splits, annual minimum, carry-over."""

from datetime import date
from decimal import Decimal as D

from backend.domain import workspace as ws
from backend.domain.cpe_rules import (
    ISACA_PROFILE as ISACA,
    ISC2_PROFILE as ISC2,
    PMI_PROFILE as PMI,
    PROFILES,
    CpeEntry,
    Cycle,
    cycle_progress,
    rollover,
    validate_entry,
)


def claim(credential, credits, on, group="A", category="course", title=None):
    return CpeEntry(title=title or f"{credential} {on} {credits}", category=category, credits=D(str(credits)),
                    activity_date=on, group=group, credential=credential)


def test_profiles_registered_and_complete():
    assert set(PROFILES) == {"ISC2", "ISACA", "PMI"}
    for p in PROFILES.values():
        tiers = {p.tier(c, m) for c in p.certifications for m in p.memberships}
        for t in tiers:
            assert t in p.required_total and t in p.required_group_a and t in p.cycle_years, (p.body, t)
            assert p.required_group_a[t] <= p.required_total[t]


def test_tiers_follow_certification_or_membership():
    assert ISC2.tier("CISSP", "associate") == "associate"
    assert ISACA.tier("cisa") == "core" and ISACA.tier("AAISM") == "advanced"
    assert ISACA.tier("NEW-CERT") == "core"
    assert PMI.tier("PMP") == "pdu60" and PMI.tier("PgMP") == "pdu60"
    assert PMI.tier("PMI-ACP") == "pdu30" and PMI.tier("PMI-PMOCP") == "pmocp" and PMI.tier("CAPM") == "capm"


def test_pmi_requirements_and_giving_back_cap():
    cycle = Cycle(credential="PMP", membership="member", start=date(2025, 1, 1), end=date(2027, 12, 31))
    entries = [claim("PMP", 30, date(2025, 6, 1)), claim("PMP", 30, date(2026, 6, 1), group="B")]
    p = cycle_progress(entries, cycle, PMI, today=date(2026, 11, 29))
    assert p.required_total == D(60) and p.required_group_a == D(35)
    assert p.counted_total == D(55)  # Giving Back counts only up to 25
    assert p.remaining_group_a == D(5)


def test_pmi_practitioner_cap_depends_on_certification():
    work = dict(category="work-project", group="B")
    assert validate_entry(claim("PMP", 8, date(2026, 1, 1), **work), PMI).ok
    assert not validate_entry(claim("PMI-ACP", 5, date(2026, 1, 1), **work), PMI).ok
    capm = validate_entry(claim("CAPM", 3, date(2026, 1, 1), **work), PMI)
    assert any("capped at 2 PDU" in e for e in capm.errors)


def test_no_single_activity_maximum_for_isaca_and_pmi():
    assert validate_entry(claim("CISA", 45, date(2026, 1, 1)), ISACA).ok
    assert validate_entry(claim("PMP", 45, date(2026, 1, 1)), PMI).ok
    assert not validate_entry(claim("CISSP", 45, date(2026, 1, 1)), ISC2).ok


def test_pmi_carry_over_only_final_year_and_capped():
    cycle = Cycle(credential="CAPM", membership="member", start=date(2024, 1, 1), end=date(2026, 12, 31))
    early = [claim("CAPM", 15, date(2024, 5, 1))]
    late = [claim("CAPM", 10, date(2026, 6, 1), group="B")]
    # 6 of the 10 Giving Back count (max 6), so the excess is 6, but CAPM carries at most 5.
    assert rollover(early + late, cycle, PMI) == D(5)
    # Excess earned before the final 12 months does not carry over.
    assert rollover([claim("CAPM", 25, date(2024, 5, 1))], cycle, PMI) == D(0)


def test_isaca_split_annual_minimum_and_no_carry_over():
    cycle = Cycle(credential="CISM", membership="member", start=date(2025, 1, 1), end=date(2027, 12, 31))
    entries = [claim("CISM", 15, date(2025, 3, 1)), claim("CISM", 40, date(2026, 3, 1), group="B")]
    p = cycle_progress(entries, cycle, ISACA, today=date(2026, 11, 29))
    assert p.counted_total == D(45)  # other development counts only up to 30
    assert p.annual_minimum == D(20) and p.year_earned == D(40)
    assert p.missed_years == 1  # 2025 had 15 of 20
    assert p.state == "behind"
    assert p.grace_end == cycle.end  # no grace period
    full = [claim("CISM", 130, date(2027, 10, 1))]
    assert rollover(full, cycle, ISACA) == D(0)


def test_workspace_validation_uses_cycle_tier():
    cycles = [{"credential": "CAPM", "body": "PMI", "membership": "member"}]
    entry = {"title": "Ran a project", "category": "work-project", "group": "B", "credits": 3,
             "activity_date": "2026-05-01", "credential": "CAPM"}
    result = ws.validate_cpe(entry, cycles, [], [])
    assert any("2 PDU" in e for e in result.errors)


def test_progress_dict_round_trip_keeps_new_fields():
    cycle = Cycle(credential="CISA", membership="member", start=date(2025, 1, 1), end=date(2027, 12, 31))
    p = cycle_progress([claim("CISA", 5, date(2025, 2, 1))], cycle, ISACA, today=date(2026, 3, 1))
    back = ws.progress_from_dict(ws.progress_to_dict(p))
    assert back == p and isinstance(back.missed_years, int)
