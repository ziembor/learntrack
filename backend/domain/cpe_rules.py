"""CPE compliance rules (FR-4) as pure functions over a configurable RuleProfile.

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
    single_activity_max: Decimal
    category_caps: Mapping[str, Decimal]
    summary_required: frozenset[str]
    summary_max_words: int
    cycle_years: Mapping[str, int]
    required_total: Mapping[str, Decimal]
    required_group_a: Mapping[str, Decimal]
    grace_days: int
    rollover_window_months: int
    retention_months_after_cycle: int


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
)

PROFILES: dict[str, RuleProfile] = {ISC2_PROFILE.body: ISC2_PROFILE}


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

    @property
    def pct(self) -> float:
        if self.required_total <= 0:
            return 1.0
        return float(min(self.counted_total / self.required_total, Decimal(1)))


def round_increment(credits: Decimal | float | str, increment: Decimal) -> Decimal:
    """Round *down* to the profile's increment (never over-claim)."""
    value = _d(credits)
    steps = (value / increment).to_integral_value(rounding=ROUND_FLOOR)
    return (steps * increment).quantize(increment)


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def validate_entry(
    entry: CpeEntry,
    profile: RuleProfile,
    existing: Iterable[CpeEntry] = (),
    passed_exam_codes: Collection[str] = (),
) -> ValidationResult:
    """Check one CPE claim. Returns adjusted credits plus blocking errors and warnings."""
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
    elif credits != raw:
        result.warnings.append(f"Rounded down to {profile.increment} increments: {raw} → {credits}.")

    if credits > profile.single_activity_max:
        result.errors.append(f"A single activity can claim at most {profile.single_activity_max} CPE.")
    cap = profile.category_caps.get(entry.category)
    if cap is not None and credits > cap:
        label = CATEGORIES.get(entry.category, entry.category)
        result.errors.append(f"{label} entries are capped at {cap} CPE each.")

    if entry.category in profile.summary_required and not entry.summary.strip():
        result.errors.append("A project summary is required for this category.")
    words = word_count(entry.summary)
    if words > profile.summary_max_words:
        result.errors.append(f"Summary is {words} words; the limit is {profile.summary_max_words}.")

    key = (_norm(entry.title), entry.activity_date, entry.category, entry.credential)
    for other in existing:
        if other.id and other.id == entry.id:
            continue
        if (_norm(other.title), other.activity_date, other.category, other.credential) == key:
            result.errors.append("Duplicate: this activity was already claimed on the same date.")
            break

    if entry.category == "exam":
        if not entry.exam_code:
            result.errors.append("Enter the exam code for a passed-exam claim.")
        elif entry.exam_code.strip().upper() in {c.strip().upper() for c in passed_exam_codes}:
            result.errors.append(f"Exam {entry.exam_code} was already passed; retakes do not earn CPE.")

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
    carried_in: Decimal = Decimal(0),
) -> CycleProgress:
    mine = entries_in_cycle(entries, cycle)
    group_a = sum((_d(e.credits) for e in mine if e.group == "A"), Decimal(0)) + carried_in
    group_b = sum((_d(e.credits) for e in mine if e.group == "B"), Decimal(0))
    req_total = profile.required_total[cycle.membership]
    req_a = profile.required_group_a[cycle.membership]
    counted = _counted(group_a, group_b, req_total, req_a)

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
    elif counted >= expected:
        state = "on-track"
    else:
        state = "behind"

    return CycleProgress(
        earned_total=group_a + group_b,
        counted_total=counted,
        group_a=group_a,
        group_b=group_b,
        carried_in=carried_in,
        required_total=req_total,
        required_group_a=req_a,
        remaining_total=max(req_total - counted, Decimal(0)),
        remaining_group_a=max(req_a - group_a, Decimal(0)),
        expected_by_now=expected,
        days_left=(cycle.end - today).days,
        grace_end=grace_end,
        state=state,
    )


def rollover(entries: Iterable[CpeEntry], cycle: Cycle, profile: RuleProfile) -> Decimal:
    """Group A credits that carry into the next cycle.

    Only the excess over the cycle requirement counts, and only up to the Group A
    credits earned in the last ``rollover_window_months`` of the cycle.
    """
    mine = entries_in_cycle(entries, cycle)
    window_start = add_months(cycle.end, -profile.rollover_window_months)
    group_a = sum((_d(e.credits) for e in mine if e.group == "A"), Decimal(0))
    group_b = sum((_d(e.credits) for e in mine if e.group == "B"), Decimal(0))
    req_total = profile.required_total[cycle.membership]
    req_a = profile.required_group_a[cycle.membership]
    excess = _counted(group_a, group_b, req_total, req_a) - req_total
    if excess <= 0:
        return Decimal(0)
    late_a = sum((_d(e.credits) for e in mine if e.group == "A" and e.activity_date > window_start), Decimal(0))
    return min(excess, late_a)


def retention_until(cycle: Cycle, profile: RuleProfile) -> date:
    """Evidence must be kept until this date (12 months past cycle expiry)."""
    return add_months(cycle.end, profile.retention_months_after_cycle)
