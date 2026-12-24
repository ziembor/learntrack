"""CPE compliance rules (FR-4) as pure functions over a configurable RuleProfile.

One profile per certifying body (ADR-07). Requirements are looked up by *tier*:
the membership type for ISC2 (member / associate), the certification itself for
ISACA and PMI (CISA and AAIA differ, PMP and CAPM differ).

ISACA_PROFILE follows ISACA's CPE Policy (2026 edition: 90 ECO-aligned of 120,
effective 1 Jan 2027). PMI_PROFILE follows the PMI CCR Handbook (April 2026).
Both map their two buckets onto groups A and B; see the profile comments.

Numbers in ISC2_PROFILE follow the requirements doc (0.25 increments, 10-CPE
work-project cap, 40-CPE single-activity max, 90-day grace, 6-month rollover,
3-year member / 1-year associate cycles). Values not stated in the doc (cycle
totals, Group A minimums, book/article caps) are placeholders: confirm them
against the current ISC2 CPE handbook before relying on them.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_FLOOR, Decimal

CATEGORIES: dict[str, str] = {
    "course": "Course / training",
    "webinar": "Webinar",
    "conference": "Conference / event",
    "exam": "Passed exam",
    "work-project": "Unique work-experience project",
    "book": "Book (self-study)",
    "magazine-article": "Magazine / journal article",
    "whitepaper": "Whitepaper",
    "volunteering": "Volunteering",
}


def _d(value: Decimal | float | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass(frozen=True)
class RuleProfile:
    body: str
    name: str
    increment: Decimal
    single_activity_max: Decimal | None  # None: no per-activity limit
    category_caps: Mapping[str, Decimal]
    summary_required: frozenset[str]
    summary_max_words: int
    cycle_years: Mapping[str, int]  # by tier
    required_total: Mapping[str, Decimal]  # by tier
    required_group_a: Mapping[str, Decimal]  # by tier; group B counts only up to total minus this
    grace_days: int  # after the cycle ends (PMI calls it suspension)
    rollover_window_months: int  # 0: nothing carries over
    retention_months_after_cycle: int
    unit: str = "CPE"
    group_labels: Mapping[str, str] = field(default_factory=lambda: {"A": "Group A", "B": "Group B"})
    group_help: str = "Group A: directly related to the certification domains. Group B: professional development."
    # Certification -> tier. Unknown certifications fall back to default_tier, then to the membership type.
    credential_tiers: Mapping[str, str] = field(default_factory=dict)
    default_tier: str | None = None
    tier_labels: Mapping[str, str] = field(default_factory=dict)
    tier_category_caps: Mapping[str, Mapping[str, Decimal]] = field(default_factory=dict)  # per-tier overrides
    annual_minimum: Mapping[str, Decimal] = field(default_factory=dict)  # by tier, per calendar year
    rollover_cap: Mapping[str, Decimal] = field(default_factory=dict)  # by tier; missing = no cap
    rollover_groups: frozenset[str] = frozenset({"A"})
    grace_label: str = "grace period"
    fee_label: str = "annual maintenance fee"
    fee_per_cycle: bool = False  # PMI renews once per cycle; ISC2 and ISACA bill every year
    fee_due_year_end: bool = False  # ISACA: the yearly fee is due by 31 December
    memberships: tuple[str, ...] = ("member",)  # values the cycle's membership field may take
    certifications: tuple[str, ...] = ()

    def tier(self, credential: str, membership: str = "member") -> str:
        code = (credential or "").strip().upper()
        return self.credential_tiers.get(code) or self.default_tier or membership

    def caps_for(self, tier: str | None) -> Mapping[str, Decimal]:
        return {**self.category_caps, **self.tier_category_caps.get(tier or "", {})}


ISC2_PROFILE = RuleProfile(
    body="ISC2",
    name="ISC2 CPE policy",
    increment=Decimal("0.25"),
    single_activity_max=Decimal("40"),
    category_caps={
        "work-project": Decimal("10"),
        "book": Decimal("5"),  # placeholder
        "magazine-article": Decimal("2"),  # placeholder
        "whitepaper": Decimal("1"),  # placeholder
    },
    summary_required=frozenset({"work-project"}),
    summary_max_words=250,
    cycle_years={"member": 3, "associate": 1},
    required_total={"member": Decimal("120"), "associate": Decimal("15")},  # placeholder
    required_group_a={"member": Decimal("90"), "associate": Decimal("15")},  # placeholder
    grace_days=90,
    rollover_window_months=6,
    retention_months_after_cycle=12,
    memberships=("member", "associate"),
    tier_labels={"member": "Member · 3-year cycle", "associate": "Associate · 1-year cycle"},
    certifications=("CISSP", "CCSP", "SSCP", "CC", "CSSLP", "CGRC", "ISSAP", "ISSEP", "ISSMP"),
)

# ISACA CPE Policy (2026 edition). Group A = hours aligned with the certification's exam content
# outline (ECO); group B = other professional development, which counts only up to 30 of the 120.
# Each calendar year (1 Jan - 31 Dec) has its own minimum. There is no grace period
# (non-compliance means revocation) and no carry-over. Most activity limits are *annual*
# (mentoring 10 h, committees and contributions 20 h), so a single claim can never exceed 20 h.
_ISACA_CORE = ("CISA", "CISM", "CRISC", "CGEIT", "CDPSE", "CCOA", "CCS")
_ISACA_ADVANCED = ("AAIA", "AAISM", "AAIR", "AAIG")
ISACA_PROFILE = RuleProfile(
    body="ISACA",
    name="ISACA CPE policy",
    increment=Decimal("0.25"),
    single_activity_max=None,
    category_caps={"volunteering": Decimal("20")},
    summary_required=frozenset(),
    summary_max_words=250,
    cycle_years={"core": 3, "advanced": 3},
    required_total={"core": Decimal("120"), "advanced": Decimal("30")},
    required_group_a={"core": Decimal("90"), "advanced": Decimal("30")},
    grace_days=0,
    rollover_window_months=0,
    retention_months_after_cycle=36,  # "retained for a minimum of three years"
    group_labels={"A": "ECO-aligned", "B": "Other development"},
    group_help=("ECO-aligned: maps to this certification's exam content outline (at least 90 of 120). "
                "Other development: leadership, soft skills, volunteering, mentoring (at most 30)."),
    credential_tiers={**{c: "core" for c in _ISACA_CORE}, **{c: "advanced" for c in _ISACA_ADVANCED}},
    default_tier="core",
    tier_labels={"core": "120 CPE over 3 years, at least 20 a year",
                 "advanced": "Advanced: 30 CPE over 3 years, at least 10 a year"},
    annual_minimum={"core": Decimal("20"), "advanced": Decimal("10")},
    grace_label="no grace period",
    fee_due_year_end=True,
    certifications=_ISACA_CORE + _ISACA_ADVANCED,
)

# PMI CCR Handbook (April 2026). Group A = Education PDUs (a minimum per certification),
# group B = Giving Back to the Profession (at most the total minus the Education minimum).
# "Working as a practitioner" is logged as a work-project and is capped per certification.
# Suspension lasts 12 months after the cycle ends. PDUs above the requirement that were earned in
# the cycle's final 12 months carry over, up to a per-certification cap. Keep evidence 18 months.
_PMI_TIERS = {
    **{c: "pdu60" for c in ("PMP", "PGMP", "PFMP", "PMI-PBA")},
    **{c: "pdu30" for c in ("PMI-ACP", "PMI-CP", "PMI-RMP", "PMI-SP", "PMI-CPMAI")},
    "PMI-PMOCP": "pmocp",
    "CAPM": "capm",
}
PMI_PROFILE = RuleProfile(
    body="PMI",
    name="PMI Continuing Certification Requirements",
    increment=Decimal("0.25"),
    single_activity_max=None,
    category_caps={"work-project": Decimal("8")},
    summary_required=frozenset(),
    summary_max_words=250,
    cycle_years={"pdu60": 3, "pdu30": 3, "pmocp": 3, "capm": 3},
    required_total={"pdu60": Decimal("60"), "pdu30": Decimal("30"), "pmocp": Decimal("30"), "capm": Decimal("15")},
    required_group_a={"pdu60": Decimal("35"), "pdu30": Decimal("18"), "pmocp": Decimal("20"), "capm": Decimal("9")},
    grace_days=365,
    rollover_window_months=12,
    retention_months_after_cycle=18,
    unit="PDU",
    group_labels={"A": "Education", "B": "Giving Back"},
    group_help=("Education: courses, webinars, reading (Ways of Working, Power Skills, Business Acumen). "
                "Giving Back: working as a practitioner, volunteering, creating content, presenting."),
    credential_tiers=_PMI_TIERS,
    default_tier="pdu60",
    tier_labels={"pdu60": "60 PDUs (35 Education)", "pdu30": "30 PDUs (18 Education)",
                 "pmocp": "30 PDUs (20 Education)", "capm": "15 PDUs (9 Education)"},
    # The handbook gives 4 for ACP/RMP/SP and 2 for CAPM; PMI-CP, PMI-CPMAI and PMI-PMOCP are assumed to match ACP.
    tier_category_caps={"pdu30": {"work-project": Decimal("4")}, "pmocp": {"work-project": Decimal("4")},
                        "capm": {"work-project": Decimal("2")}},
    rollover_cap={"pdu60": Decimal("20"), "pdu30": Decimal("10"), "pmocp": Decimal("10"), "capm": Decimal("5")},
    rollover_groups=frozenset({"A", "B"}),
    grace_label="suspension",
    fee_label="renewal fee",
    fee_per_cycle=True,
    certifications=("PMP", "PgMP", "PfMP", "PMI-PBA", "PMI-ACP", "PMI-CP", "PMI-RMP", "PMI-SP", "PMI-CPMAI",
                    "PMI-PMOCP", "CAPM"),
)

PROFILES: dict[str, RuleProfile] = {p.body: p for p in (ISC2_PROFILE, ISACA_PROFILE, PMI_PROFILE)}


@dataclass(frozen=True)
class CpeEntry:
    title: str
    category: str
    credits: Decimal
    activity_date: date
    group: str = "A"
    credential: str = ""
    exam_code: str | None = None
    summary: str = ""
    id: str = ""


@dataclass(frozen=True)
class Cycle:
    credential: str
    membership: str
    start: date
    end: date
    amf_amount: Decimal = Decimal("0")
    amf_currency: str = "USD"
    amf_paid: bool = False


@dataclass
class ValidationResult:
    credits: Decimal
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class CycleProgress:
    earned_total: Decimal
    counted_total: Decimal
    group_a: Decimal
    group_b: Decimal
    carried_in: Decimal
    required_total: Decimal
    required_group_a: Decimal
    remaining_total: Decimal
    remaining_group_a: Decimal
    expected_by_now: Decimal
    days_left: int
    grace_end: date
    state: str  # complete | on-track | behind | grace | lapsed
    annual_minimum: Decimal = Decimal(0)  # 0 when the body has no yearly minimum
    year_earned: Decimal = Decimal(0)  # credits logged in the current calendar year of the cycle
    missed_years: int = 0  # finished calendar years of the cycle below the annual minimum

    @property
    def pct(self) -> float:
        if self.required_total <= 0:
            return 1.0
        return float(min(self.counted_total / self.required_total, Decimal(1)))


MAX_CREDITS = Decimal("999.99")  # what cpe_entries.credits can hold


def round_increment(credits: Decimal | float | str, increment: Decimal) -> Decimal:
    """Round *down* to the profile's increment (never over-claim)."""
    value = _d(credits)
    steps = (value / increment).to_integral_value(rounding=ROUND_FLOOR)
    return (steps * increment).quantize(increment)


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def exam_key(code: str | None) -> str:
    return (code or "").strip().upper()


def passed_on_by_code(passed: Collection[str] | Mapping[str, date | None]) -> dict[str, date | None]:
    """Passed exams by normalised code; plain codes have no known date."""
    pairs = passed.items() if isinstance(passed, Mapping) else ((code, None) for code in passed)
    return {exam_key(code): passed_on for code, passed_on in pairs}


def validate_entry(
    entry: CpeEntry,
    profile: RuleProfile,
    existing: Iterable[CpeEntry] = (),
    passed_exams: Collection[str] | Mapping[str, date | None] = (),
    tier: str | None = None,
) -> ValidationResult:
    """Check one CPE claim. Returns adjusted credits plus blocking errors and warnings.

    ``passed_exams`` maps exam codes to the date passed. Plain codes, or None, mean the date is unknown.
    """
    raw = _d(entry.credits)
    credits = round_increment(raw, profile.increment) if raw > 0 else raw
    result = ValidationResult(credits=credits)

    if entry.category not in CATEGORIES:
        result.errors.append(f"Unknown CPE category '{entry.category}'.")
    if entry.group not in ("A", "B"):
        result.errors.append("Group must be A or B.")
    if raw <= 0:
        result.errors.append("Credits must be greater than zero.")
    elif credits == 0:
        result.errors.append(f"Credits below the minimum increment of {profile.increment}.")
    elif credits > MAX_CREDITS:
        result.errors.append(f"A claim can have at most {MAX_CREDITS} {profile.unit}.")
    elif credits != raw:
        result.warnings.append(f"Rounded down to {profile.increment} increments: {raw} → {credits}.")

    unit = profile.unit
    if profile.single_activity_max is not None and credits > profile.single_activity_max:
        result.errors.append(f"A single activity can claim at most {profile.single_activity_max} {unit}.")
    cap = profile.caps_for(tier or profile.tier(entry.credential)).get(entry.category)
    if cap is not None and credits > cap:
        label = CATEGORIES.get(entry.category, entry.category)
        result.errors.append(f"{label} entries are capped at {cap} {unit} each.")

    if entry.category in profile.summary_required and not entry.summary.strip():
        result.errors.append("A project summary is required for this category.")
    words = word_count(entry.summary)
    if words > profile.summary_max_words:
        result.errors.append(f"Summary is {words} words; the limit is {profile.summary_max_words}.")

    key = (_norm(entry.title), entry.activity_date, entry.category, entry.credential)
    code = exam_key(entry.exam_code) if entry.category == "exam" else ""
    for other in existing:
        if other.id and other.id == entry.id:
            continue
        if (_norm(other.title), other.activity_date, other.category, other.credential) == key:
            result.errors.append("Duplicate: this activity was already claimed on the same date.")
            break
        if (code and other.category == "exam" and other.credential == entry.credential
                and exam_key(other.exam_code) == code):
            result.errors.append(f"Exam {entry.exam_code} was already claimed for {entry.credential} "
                                 f"on {other.activity_date}; an exam earns CPE once.")
            break

    if entry.category == "exam":
        passed = passed_on_by_code(passed_exams)
        if not code:
            result.errors.append("Enter the exam code for a passed-exam claim.")
        elif code in passed:
            passed_on = passed[code]
            if passed_on is None:
                result.errors.append(f"Exam {entry.exam_code} was already passed; retakes do not earn CPE.")
            elif passed_on < entry.activity_date:
                result.errors.append(f"Exam {entry.exam_code} was already passed on {passed_on}; retakes do not earn "
                                     "CPE. To claim that first pass, use its date.")

    return result


def add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def entries_in_cycle(entries: Iterable[CpeEntry], cycle: Cycle) -> list[CpeEntry]:
    return [
        e for e in entries if e.credential == cycle.credential and cycle.start <= e.activity_date <= cycle.end
    ]


def _counted(group_a: Decimal, group_b: Decimal, req_total: Decimal, req_a: Decimal) -> Decimal:
    # Group B only counts toward the part of the total that is not reserved for Group A.
    return group_a + min(group_b, max(req_total - req_a, Decimal(0)))


def cycle_progress(
    entries: Iterable[CpeEntry],
    cycle: Cycle,
    profile: RuleProfile,
    today: date,
    carried_in: tuple[Decimal, Decimal] = (Decimal(0), Decimal(0)),
) -> CycleProgress:
    """``carried_in``: group A and B credits rolled over from the previous cycle."""
    mine = entries_in_cycle(entries, cycle)
    tier = profile.tier(cycle.credential, cycle.membership)
    group_a = sum((_d(e.credits) for e in mine if e.group == "A"), Decimal(0)) + carried_in[0]
    group_b = sum((_d(e.credits) for e in mine if e.group == "B"), Decimal(0)) + carried_in[1]
    req_total = profile.required_total[tier]
    req_a = profile.required_group_a[tier]
    counted = _counted(group_a, group_b, req_total, req_a)

    annual_min = profile.annual_minimum.get(tier, Decimal(0))
    by_year: dict[int, Decimal] = {}
    for e in mine:
        by_year[e.activity_date.year] = by_year.get(e.activity_date.year, Decimal(0)) + _d(e.credits)
    year_earned = by_year.get(today.year, Decimal(0))
    missed_years = 0
    if annual_min:
        last_finished = min(today.year - 1, cycle.end.year)
        missed_years = sum(1 for y in range(cycle.start.year, last_finished + 1)
                           if by_year.get(y, Decimal(0)) < annual_min)

    total_days = max((cycle.end - cycle.start).days, 1)
    elapsed = min(max((today - cycle.start).days, 0), total_days)
    expected = (req_total * elapsed / total_days).quantize(Decimal("0.01"))
    grace_end = cycle.end + timedelta(days=profile.grace_days)

    complete = counted >= req_total and group_a >= req_a
    if complete:
        state = "complete"
    elif today > grace_end:
        state = "lapsed"
    elif today > cycle.end:
        state = "grace"
    elif counted >= expected and not missed_years:
        state = "on-track"
    else:
        state = "behind"

    return CycleProgress(
        earned_total=group_a + group_b,
        counted_total=counted,
        group_a=group_a,
        group_b=group_b,
        carried_in=sum(carried_in, Decimal(0)),
        required_total=req_total,
        required_group_a=req_a,
        remaining_total=max(req_total - counted, Decimal(0)),
        remaining_group_a=max(req_a - group_a, Decimal(0)),
        expected_by_now=expected,
        days_left=(cycle.end - today).days,
        grace_end=grace_end,
        state=state,
        annual_minimum=annual_min,
        year_earned=year_earned,
        missed_years=missed_years,
    )


def rollover(entries: Iterable[CpeEntry], cycle: Cycle, profile: RuleProfile) -> Decimal:
    """Credits that carry into the next cycle, both groups together (see ``rollover_by_group``)."""
    return sum(rollover_by_group(entries, cycle, profile), Decimal(0))


def rollover_by_group(
    entries: Iterable[CpeEntry],
    cycle: Cycle,
    profile: RuleProfile,
    carried_in: tuple[Decimal, Decimal] = (Decimal(0), Decimal(0)),
) -> tuple[Decimal, Decimal]:
    """Group A and B credits that carry into the next cycle; group A goes first.

    Only the excess over the cycle requirement counts, only up to the credits (in the
    profile's rollover groups) earned in the last ``rollover_window_months`` of the
    cycle, and never more than the tier's rollover cap. Credits carried in help to meet
    this cycle's requirement but are never carried a second time.
    """
    nothing = (Decimal(0), Decimal(0))
    if profile.rollover_window_months <= 0:
        return nothing
    mine = entries_in_cycle(entries, cycle)
    tier = profile.tier(cycle.credential, cycle.membership)
    window_start = add_months(cycle.end, -profile.rollover_window_months)
    group_a = sum((_d(e.credits) for e in mine if e.group == "A"), Decimal(0)) + carried_in[0]
    group_b = sum((_d(e.credits) for e in mine if e.group == "B"), Decimal(0)) + carried_in[1]
    req_total = profile.required_total[tier]
    req_a = profile.required_group_a[tier]
    excess = _counted(group_a, group_b, req_total, req_a) - req_total
    if excess <= 0:
        return nothing
    late = {g: sum((_d(e.credits) for e in mine if e.group == g and g in profile.rollover_groups
                    and e.activity_date > window_start), Decimal(0)) for g in ("A", "B")}
    total = min(excess, late["A"] + late["B"], profile.rollover_cap.get(tier, excess))
    from_a = min(total, late["A"])
    return from_a, total - from_a


def retention_until(cycle: Cycle, profile: RuleProfile) -> date:
    """Evidence must be kept until this date (12 months past cycle expiry)."""
    return add_months(cycle.end, profile.retention_months_after_cycle)
