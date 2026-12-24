from datetime import date
from decimal import Decimal as D

import pytest

from backend.domain.cpe_rules import (
    ISC2_PROFILE as P,
    PMI_PROFILE,
    CpeEntry,
    Cycle,
    add_months,
    cycle_progress,
    retention_until,
    rollover,
    rollover_by_group,
    round_increment,
    validate_entry,
)

CYCLE = Cycle(credential="CISSP", membership="member", start=date(2025, 1, 1), end=date(2027, 12, 31))


def entry(**kw) -> CpeEntry:
    base = dict(title="Webinar X", category="webinar", credits=D("1"), activity_date=date(2026, 3, 1), credential="CISSP")
    base.update(kw)
    return CpeEntry(**base)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", "1.00"), ("1.3", "1.25"), ("0.49", "0.25"), ("0.24", "0.00"), ("2.75", "2.75"), ("40", "40.00")],
)
def test_round_increment(raw, expected):
    assert round_increment(D(raw), P.increment) == D(expected)


@pytest.mark.parametrize(
    ("kw", "error_fragment"),
    [
        (dict(credits=D("0")), "greater than zero"),
        (dict(credits=D("0.1")), "minimum increment"),
        (dict(credits=D("41")), "at most 40"),
        (dict(category="work-project", credits=D("12"), summary="did a thing"), "capped at 10"),
        (dict(category="work-project", credits=D("5"), summary=""), "summary is required"),
        (dict(summary="word " * 251), "251 words"),
        (dict(category="nope"), "Unknown CPE category"),
        (dict(group="C"), "Group must be"),
        (dict(category="exam", exam_code=None), "exam code"),
    ],
)
def test_validate_errors(kw, error_fragment):
    result = validate_entry(entry(**kw), P)
    assert not result.ok
    assert any(error_fragment in e for e in result.errors), result.errors


def test_validate_rounding_warning_but_ok():
    result = validate_entry(entry(credits=D("1.6")), P)
    assert result.ok
    assert result.credits == D("1.50")
    assert result.warnings


def test_work_project_at_cap_with_summary_ok():
    assert validate_entry(entry(category="work-project", credits=D("10"), summary="Built a SIEM"), P).ok


def test_duplicate_blocked_ignores_case_and_whitespace():
    existing = [entry(id="a", title="  webinar   x ")]
    assert not validate_entry(entry(id="b"), P, existing).ok
    # editing the same entry is not a duplicate of itself
    assert validate_entry(entry(id="a"), P, existing).ok
    # different date is fine
    assert validate_entry(entry(id="c", activity_date=date(2026, 3, 2)), P, existing).ok


def test_exam_retake_blocked():
    e = entry(category="exam", exam_code="az-500", credits=D("10"))
    assert not validate_entry(e, P, passed_exams=["AZ-500"]).ok
    assert validate_entry(e, P, passed_exams=["SC-100"]).ok


def test_first_claim_for_a_passed_exam_is_not_a_retake():
    passed = {"SC-200": date(2026, 3, 1)}
    claim = dict(category="exam", exam_code="sc-200", credits=D("5"))
    assert validate_entry(entry(**claim, activity_date=date(2026, 3, 1)), P, passed_exams=passed).ok
    retake = validate_entry(entry(**claim, activity_date=date(2026, 9, 1)), P, passed_exams=passed)
    assert any("already passed on 2026-03-01" in e for e in retake.errors)
    # without a date the first pass cannot be told from a retake
    assert not validate_entry(entry(**claim), P, passed_exams={"SC-200": None}).ok


def test_exam_claimed_once_per_credential():
    first = entry(id="a", title="SC-200", category="exam", exam_code="SC-200", credits=D("5"))
    again = dict(id="b", title="SC-200 again", category="exam", exam_code="sc-200 ", credits=D("5"),
                 activity_date=date(2026, 4, 1))
    assert any("already claimed" in e for e in validate_entry(entry(**again), P, [first]).errors)
    assert validate_entry(entry(**again, credential="CCSP"), P, [first]).ok  # one exam may count for two bodies
    assert validate_entry(first, P, [first]).ok  # editing it


def test_cycle_progress_states():
    entries = [entry(credits=D("30"), group="A"), entry(title="B", credits=D("50"), group="B")]
    p = cycle_progress(entries, CYCLE, P, today=date(2026, 6, 30))
    # Group B counts only up to 120 - 90 = 30
    assert p.group_b == D("50")
    assert p.counted_total == D("60")
    assert p.remaining_group_a == D("60")
    assert p.state in {"on-track", "behind"}
    assert cycle_progress([], CYCLE, P, today=date(2028, 1, 15)).state == "grace"
    assert cycle_progress([], CYCLE, P, today=date(2028, 6, 1)).state == "lapsed"


def test_cycle_progress_ignores_other_credentials_and_dates():
    entries = [entry(credential="CCSP", credits=D("40")), entry(activity_date=date(2024, 12, 31), credits=D("40"))]
    assert cycle_progress(entries, CYCLE, P, today=date(2026, 1, 1)).counted_total == 0


def test_complete_when_requirements_met():
    entries = [entry(title=f"A{i}", credits=D("30")) for i in range(4)]
    assert cycle_progress(entries, CYCLE, P, today=date(2026, 1, 1)).state == "complete"


def test_rollover_limited_to_last_six_months():
    early = [entry(title=f"E{i}", credits=D("30"), activity_date=date(2025, 3, 1)) for i in range(4)]  # 120
    late = [entry(title="L1", credits=D("8"), activity_date=date(2027, 10, 1))]
    assert rollover(early + late, CYCLE, P) == D("8")
    # excess earned early does not roll over
    assert rollover(early + [entry(title="E9", credits=D("8"), activity_date=date(2025, 5, 1))], CYCLE, P) == 0
    # no excess, nothing rolls over
    assert rollover(late, CYCLE, P) == 0


def test_dates():
    assert add_months(date(2026, 8, 31), -6) == date(2026, 2, 28)
    assert retention_until(CYCLE, P) == date(2028, 12, 31)


def test_rollover_of_a_cycle_that_received_some():
    late = entry(credits=D("30"), activity_date=date(2027, 12, 1))
    early = entry(title="B", credits=D("70"), activity_date=date(2025, 2, 1))
    assert rollover([late, early], CYCLE, P) == 0  # 100 of 120
    # 25 carried in meets the requirement; only what was earned late here moves on, and only the excess.
    assert rollover_by_group([late, early], CYCLE, P, (D("25"), D("0"))) == (D("5"), D("0"))
    assert rollover_by_group([early], CYCLE, P, (D("80"), D("0"))) == (D("0"), D("0"))


def test_pmi_rollover_keeps_its_group():
    pmp = Cycle(credential="PMP", membership="member", start=date(2025, 1, 1), end=date(2027, 12, 31))
    mine = [entry(credential="PMP", title="A", group="A", credits=D("55"), activity_date=date(2025, 3, 1)),
            entry(credential="PMP", title="A2", group="A", credits=D("5"), activity_date=date(2027, 6, 1)),
            entry(credential="PMP", title="B", group="B", credits=D("10"), activity_date=date(2027, 6, 1))]
    a, b = rollover_by_group(mine, pmp, PMI_PROFILE)
    assert (a, b) == (D("5"), D("5"))  # 10 above the 60 required: late group A first, the rest stays group B
    assert cycle_progress([], pmp, PMI_PROFILE, date(2025, 6, 1), (a, b)).group_b == D("5")
