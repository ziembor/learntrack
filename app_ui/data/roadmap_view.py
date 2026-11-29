"""Roadmap page helpers: card date labels, board ordering and timeline bars (pure, so they can be tested)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Mapping

from backend.domain.enums import OPEN_STATUSES, status_group
from backend.domain.workspace import to_date

Record = Mapping[str, Any]
MIN_BAR_DAYS = 4


@dataclass(frozen=True)
class WhenLabel:
    text: str
    tone: str  # normal | soon | late | muted


def _rel(days: int) -> str:
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days == -1:
        return "yesterday"
    if days > 0:
        return f"in {days} d" if days < 60 else f"in {round(days / 30.4)} mo"
    return f"{-days} d ago" if days > -60 else f"{round(-days / 30.4)} mo ago"


def when_label(a: Record, today: date) -> WhenLabel | None:
    """The one date that matters on a card, said relative to today."""
    status = a.get("status")
    exam, start, end = to_date(a.get("exam_date")), to_date(a.get("start_date")), to_date(a.get("end_date"))
    if status == "done":
        d = end or exam or start
        return WhenLabel(f"Finished {d:%d %b %Y}", "muted") if d else None
    if status not in OPEN_STATUSES:
        return None
    if status == "failed-rework" and (exam is None or exam < today):
        return WhenLabel("Retake not scheduled", "late")
    if status == "postponed":
        return WhenLabel("Postponed, no new date", "muted") if not start or start < today else \
            WhenLabel(f"Starts {start:%d %b %Y} · {_rel((start - today).days)}", "normal")
    if exam:
        days = (exam - today).days
        if days < 0:
            return WhenLabel(f"Exam was {exam:%d %b %Y}, update status", "late")
        return WhenLabel(f"Exam {exam:%d %b %Y} · {_rel(days)}", "soon" if days <= 30 else "normal")
    if end and end < today:
        return WhenLabel(f"Due {end:%d %b %Y}, update status", "late")
    if start and start > today:
        days = (start - today).days
        return WhenLabel(f"Starts {start:%d %b %Y} · {_rel(days)}", "soon" if days <= 14 else "normal")
    if end:
        days = (end - today).days
        return WhenLabel(f"Due {end:%d %b %Y} · {_rel(days)}", "soon" if days <= 14 else "normal")
    if start:
        return WhenLabel(f"Started {start:%d %b %Y}", "normal")
    return WhenLabel("No date yet", "muted")


def _h(minutes: Any) -> str:
    hours = (minutes or 0) / 60
    return f"{hours:.1f}".rstrip("0").rstrip(".") + " h"


def effort_text(a: Record) -> str | None:
    """Card effort line: real vs expected when both are known."""
    real, planned = a.get("actual_minutes"), a.get("duration_minutes")
    if real is not None and planned:
        return f"{_h(real)} of {_h(planned)}" if a.get("status") != "done" else f"{_h(real)} (est. {_h(planned)})"
    if real is not None:
        return f"{_h(real)} spent"
    if planned:
        return f"est. {_h(planned)}"
    return None


def board_key(a: Record) -> tuple:
    """Open columns: most important, then soonest. Done/Closed: most recent first."""
    group = status_group(a["status"])
    d = to_date(a.get("exam_date")) or to_date(a.get("end_date")) or to_date(a.get("start_date"))
    if group in ("Done", "Closed"):
        return (-(d.toordinal() if d else 0),)
    prio = a.get("priority")
    return (2 if prio is None else int(prio), d.toordinal() if d else 10**7)


@dataclass(frozen=True)
class Bar:
    id: str
    title: str
    group: str
    start: date
    end: date  # exclusive end for drawing; at least MIN_BAR_DAYS after start so one-day items stay visible
    exam: date | None
    last: date  # real last date (for labels)


def timeline_bars(activities: list[Record], today: date, include_done_since: date | None = None) -> list[Bar]:
    """Bars for open items (and done items finished since *include_done_since*) that have at least one date."""
    bars = []
    for a in activities:
        group = status_group(a["status"])
        if group == "Closed":
            continue
        start, end, exam = to_date(a.get("start_date")), to_date(a.get("end_date")), to_date(a.get("exam_date"))
        first = start or end or exam
        if first is None:
            continue
        last = max(d for d in (start, end, exam) if d)
        if group == "Done" and (include_done_since is None or last < include_done_since):
            continue
        bars.append(Bar(str(a["id"]), a["title"], group, first, max(last + timedelta(days=1), first + timedelta(days=MIN_BAR_DAYS)),
                        exam, last))
    return sorted(bars, key=lambda b: (b.start, b.end))
