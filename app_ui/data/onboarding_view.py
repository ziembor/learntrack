"""First-run wizard: answers collected step by step, turned into workspace records in one place (testable)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app_ui.data.settings_view import new_isc2_cycle

STEPS = ["About you", "Certifications", "First goal", "Review"]
GOAL_TYPES = {"exam": "Pass an exam", "course": "Take a course", "book": "Read a book",
              "conference": "Attend a conference", "webinar": "Watch a webinar"}


@dataclass
class Answers:
    name: str = ""
    headline: str = ""
    base: str = "EUR"
    isc2: list[dict[str, Any]] = field(default_factory=list)  # {"cert", "membership", "start": date}
    transcript: str = ""  # pasted Microsoft Learn transcript; empty means no import
    goal: dict[str, Any] | None = None  # {"type", "title", "code", "target": date|None, "hours": float}


def isc2_problems(rows: list[dict[str, Any]], today: date) -> list[str]:
    """Cycle dates that cannot be right: starting in the future, or a cycle that has already ended."""
    out = []
    for r in rows:
        if r["start"] > today:
            out.append(f"{r['cert']}: the cycle start {r['start']:%d %b %Y} is in the future.")
            continue
        cycle, _ = new_isc2_cycle(r["cert"], r["membership"], r["start"])
        if date.fromisoformat(cycle["end"]) < today:
            out.append(f"{r['cert']}: that cycle ended on {date.fromisoformat(cycle['end']):%d %b %Y}. "
                       "Enter the start of your current cycle.")
    return out


def goal_activity(goal: dict[str, Any], currency: str) -> dict[str, Any]:
    target: date | None = goal.get("target")
    title = goal["title"].strip()
    return {
        "code": (goal.get("code") or "").strip() or title[:16].upper(), "title": title,
        "activity_type": goal["type"], "delivery_method": None, "level": None, "knowledge_area": None,
        "status": "planned", "priority": 1, "start_date": None,
        "end_date": target.isoformat() if target else None,
        "exam_date": target.isoformat() if target and goal["type"] == "exam" else None,
        "duration_minutes": int(round(float(goal.get("hours") or 0) * 60)), "actual_minutes": None,
        "cost_amount": 0, "cost_currency": currency, "funding_source": "personal", "pathway": "",
        "comment": "Added during setup.",
    }


def build_workspace(a: Answers) -> dict[str, Any]:
    """Everything the wizard creates, except the MS Learn import (that runs through the repository)."""
    cycles, credentials = [], []
    for r in a.isc2:
        cycle, cred = new_isc2_cycle(r["cert"], r["membership"], r["start"])
        cycles.append(cycle)
        credentials.append(cred)
    return {
        "profile": {"display_name": a.name.strip(), "headline": a.headline.strip(), "base_currency": a.base,
                    "bodies": ["ISC2"] if a.isc2 else [], "onboarded": True},
        "cycles": cycles,
        "credentials": credentials,
        "activities": [goal_activity(a.goal, a.base)] if a.goal and a.goal.get("title", "").strip() else [],
    }
