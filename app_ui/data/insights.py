"""Dashboard insights: what needs attention and what is coming up.

Pure functions over repository records, so they behave the same in mock and API mode and can be unit-tested.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from backend.domain.development import needs_review, to_rerate
from backend.domain.enums import OPEN_STATUSES
from backend.domain.workspace import profile_for, to_date

Record = Mapping[str, Any]

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
# Pages are addressed by their script path relative to app_ui/main.py.
PAGE_ROADMAP = "pages/02_roadmap.py"
PAGE_CREDENTIALS = "pages/03_credentials.py"
PAGE_CPE = "pages/04_cpe_vault.py"
PAGE_SETTINGS = "pages/05_admin.py"
PAGE_DEVELOPMENT = "pages/09_development.py"


@dataclass(frozen=True)
class Attention:
    severity: str  # critical | warning | info
    text: str  # markdown
    page: str
    action: str
    days: int = 0  # for ordering inside a severity: soonest first


@dataclass(frozen=True)
class AgendaEvent:
    when: date
    kind: str  # Exam | Expires | Starts | Due | AMF due | Cycle ends
    title: str
    page: str


def _open(a: Record) -> bool:
    return a.get("status") in OPEN_STATUSES


def attention_items(
    today: date,
    activities: Iterable[Record],
    credentials: Iterable[Record],
    cycles: Iterable[tuple[Record, Any, Any]],
    entries: Iterable[Record],
    evidence_entry_ids: set[str],
    development: Iterable[Record] = (),
) -> list[Attention]:
    items: list[Attention] = []
    activities = list(activities)

    for c in credentials:
        d = to_date(c.get("expires"))
        if d is None or d < today:
            continue
        days = (d - today).days
        if days <= 90:
            items.append(Attention(
                "critical" if days <= 30 else "warning",
                f"**{c['cert_id']}** expires in {days} days ({d:%d %b %Y}).",
                PAGE_CREDENTIALS, "Plan renewal", days,
            ))

    for rec, prog, _ in cycles:
        rules = profile_for(rec.get("body"))
        unit = rules.unit
        if prog.missed_years and prog.state not in ("complete", "grace", "lapsed"):
            items.append(Attention(
                "critical",
                f"**{rec['credential']}**: {prog.missed_years} year{'s' if prog.missed_years != 1 else ''} of this "
                f"cycle below the {prog.annual_minimum:g} {unit} annual minimum.",
                PAGE_CPE, f"Log {unit}", 0,
            ))
        elif prog.state == "behind":
            gap = prog.expected_by_now - prog.counted_total
            items.append(Attention(
                "warning",
                f"**{rec['credential']}** {unit} is {gap:g} credits behind an even pace.",
                PAGE_CPE, f"Log {unit}", prog.days_left,
            ))
        elif prog.state in ("grace", "lapsed"):
            after = (f"{rules.grace_label} until {prog.grace_end:%d %b %Y}" if rules.grace_days
                     else "there is no grace period")
            items.append(Attention(
                "critical",
                f"**{rec['credential']}** cycle ended {to_date(rec['end']):%d %b %Y} with {prog.remaining_total:g} {unit} "
                f"missing; {after}.",
                PAGE_CPE, f"Log {unit}", 0,
            ))
        if prog.annual_minimum and prog.state != "complete" and prog.year_earned < prog.annual_minimum:
            year_end = date(today.year, 12, 31)
            days = (year_end - today).days
            if 0 <= days <= 90:
                items.append(Attention(
                    "warning",
                    f"**{rec['credential']}**: {prog.year_earned:g} of {prog.annual_minimum:g} {unit} logged for "
                    f"{today.year}; the yearly minimum is due by 31 Dec.",
                    PAGE_CPE, f"Log {unit}", days,
                ))
        due = to_date(rec.get("amf_due"))
        if not rec.get("amf_paid") and due:
            days = (due - today).days
            if days <= 90:
                items.append(Attention(
                    "critical" if days <= 30 else "warning",
                    f"{rules.fee_label.capitalize()} for **{rec['credential']}** "
                    + (f"was due {due:%d %b %Y}." if days < 0 else f"due in {days} days ({due:%d %b %Y})."),
                    PAGE_SETTINGS, "Mark as paid", days,
                ))

    for a in activities:
        if a.get("status") == "failed-rework":
            exam = to_date(a.get("exam_date"))
            if exam is None or exam < today:
                items.append(Attention(
                    "warning", f"**{a.get('code') or a['title']}** needs a retake date.",
                    PAGE_ROADMAP, "Reschedule", 0,
                ))
            continue
        if not _open(a) or a.get("status") == "postponed":
            continue
        end = to_date(a.get("exam_date")) or to_date(a.get("end_date"))
        if end and end < today:
            items.append(Attention(
                "warning",
                f"**{a.get('code') or a['title']}** was due {end:%d %b %Y} but is still *{a['status']}*.",
                PAGE_ROADMAP, "Update status", (end - today).days,
            ))
        exam = to_date(a.get("exam_date"))
        if exam and today <= exam <= today + timedelta(days=30):
            days = (exam - today).days
            items.append(Attention(
                "info", f"Exam **{a.get('code') or a['title']}** in {days} days ({exam:%d %b}).",
                PAGE_ROADMAP, "Open roadmap", days,
            ))

    by_id = {a["id"]: a for a in activities if a.get("id")}
    to_review = sum(1 for i in development if needs_review(i, today) or to_rerate(i, by_id))
    if to_review:
        items.append(Attention(
            "info", f"{to_review} development item{'s' if to_review != 1 else ''} to review.",
            PAGE_DEVELOPMENT, "Review", 997,
        ))

    unlogged = [a for a in activities if a.get("status") == "done" and a.get("actual_minutes") is None
                and counts_for_year(a, today)]
    if unlogged:
        items.append(Attention(
            "info",
            f"{len(unlogged)} item{'s' if len(unlogged) != 1 else ''} finished this year without real effort logged.",
            PAGE_ROADMAP, "Log effort", 998,
        ))

    missing = [e for e in entries if e["id"] not in evidence_entry_ids]
    if missing:
        items.append(Attention(
            "info",
            f"{len(missing)} CPE claim{'s' if len(missing) != 1 else ''} without evidence. Audits need proof.",
            PAGE_CPE, "Add evidence", 999,
        ))

    return sorted(items, key=lambda i: (SEVERITY_ORDER[i.severity], i.days))


def agenda(
    today: date,
    activities: Iterable[Record],
    credentials: Iterable[Record],
    cycles: Iterable[Record],
    horizon_days: int = 90,
) -> list[AgendaEvent]:
    last = today + timedelta(days=horizon_days)
    events: list[AgendaEvent] = []

    def add(when: Any, kind: str, title: str, page: str) -> None:
        d = to_date(when)
        if d and today <= d <= last:
            events.append(AgendaEvent(d, kind, title, page))

    for a in activities:
        if not _open(a) or a.get("status") == "postponed":
            continue
        name = a["title"]
        add(a.get("start_date"), "Starts", name, PAGE_ROADMAP)
        if a.get("exam_date"):
            add(a["exam_date"], "Exam", name, PAGE_ROADMAP)
        elif a.get("end_date") != a.get("start_date"):
            add(a.get("end_date"), "Due", name, PAGE_ROADMAP)
    for c in credentials:
        add(c.get("expires"), "Expires", c["cert_id"], PAGE_CREDENTIALS)
    for r in cycles:
        if not r.get("amf_paid"):
            add(r.get("amf_due"), "AMF due", f"{r['credential']} {profile_for(r.get('body')).fee_label}",
                PAGE_SETTINGS)
        add(r.get("end"), "Cycle ends", f"{r['credential']} {profile_for(r.get('body')).unit} cycle", PAGE_CPE)

    order = {"Expires": 0, "Cycle ends": 1, "Exam": 2, "AMF due": 3, "Due": 4, "Starts": 5}
    return sorted(events, key=lambda e: (e.when, order.get(e.kind, 9)))


def learning_year(today: date, activities: Iterable[Record]) -> dict[str, int]:
    """Counts for the 'Learning this year' tile."""
    done = in_progress = 0
    for a in activities:
        if a.get("status") == "done":
            d = to_date(a.get("end_date")) or to_date(a.get("exam_date")) or to_date(a.get("start_date"))
            if d and d.year == today.year:
                done += 1
        elif a.get("status") == "it-happens-now":
            in_progress += 1
    return {"done": done, "in_progress": in_progress}


def _effort_date(a: Record) -> date | None:
    return to_date(a.get("end_date")) or to_date(a.get("exam_date")) or to_date(a.get("start_date"))


def counts_for_year(a: Record, today: date) -> bool:
    """Effort belongs to this year if the item is running now or finished/dated this year."""
    if a.get("status") == "it-happens-now":
        return True
    d = _effort_date(a)
    return bool(d and d.year == today.year and d <= today)


@dataclass(frozen=True)
class EffortSummary:
    real_hours: float  # logged this year (finished and running items)
    by_area: dict[str, float]  # knowledge area -> real hours this year
    done_real: float  # finished this year, with both values logged ...
    done_planned: float  # ... and their estimates
    missing: int  # finished this year without real effort logged

    @property
    def ratio(self) -> float | None:
        """Real / expected for finished items; above 1 means things take longer than planned."""
        return self.done_real / self.done_planned if self.done_planned else None


def effort_summary(today: date, activities: Iterable[Record]) -> EffortSummary:
    real = done_real = done_planned = 0.0
    by_area: dict[str, float] = {}
    missing = 0
    for a in activities:
        if not counts_for_year(a, today):
            continue
        if a.get("actual_minutes") is None:
            missing += a.get("status") == "done"
            continue
        hours = a["actual_minutes"] / 60
        real += hours
        area = a.get("knowledge_area") or "Other"
        by_area[area] = by_area.get(area, 0.0) + hours
        if a.get("status") == "done" and a.get("duration_minutes"):
            done_real += hours
            done_planned += a["duration_minutes"] / 60
    return EffortSummary(round(real, 2), {k: round(v, 2) for k, v in by_area.items()},
                         round(done_real, 2), round(done_planned, 2), missing)
