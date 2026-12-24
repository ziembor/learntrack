"""What the sidebar shows at a glance on every page: attention counts and the next dated event."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

from app_ui.data.insights import AgendaEvent, agenda, attention_items

Record = dict[str, Any]


@dataclass(frozen=True)
class Glance:
    urgent: int  # critical attention items
    to_check: int  # warnings and info
    next_event: AgendaEvent | None


def glance(today: date, activities: Iterable[Record], credentials: Iterable[Record],
           cycles: list[tuple[Record, Any, Any]], entries: Iterable[Record], evidence_entry_ids: set[str],
           development: Iterable[Record] = ()) -> Glance:
    activities, credentials = list(activities), list(credentials)
    items = attention_items(today, activities, credentials, cycles, entries, evidence_entry_ids, development)
    urgent = sum(1 for i in items if i.severity == "critical")
    # Deadlines only: a start date is not something you can miss.
    events = [e for e in agenda(today, activities, credentials, [r for r, _, _ in cycles], horizon_days=365)
              if e.kind != "Starts"]
    return Glance(urgent=urgent, to_check=len(items) - urgent, next_event=events[0] if events else None)


def in_days(when: date, today: date) -> str:
    d = (when - today).days
    if d == 0:
        return "today"
    if d == 1:
        return "tomorrow"
    if d < 0:
        return f"{-d} days ago"
    return f"in {d} days" if d < 60 else f"on {when:%d %b %Y}"
