"""Personal development items: skills and practices in four perspectives (ADR-26). Pure functions, no I/O.

A record is a dict: id, the FIELDS below, `activity_ids` (roadmap activities that help) and `rated_ids` (the
finished ones the learner has already taken into account when rating the item).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from enum import StrEnum
from typing import Any

from backend.domain.development_catalog import STARTERS
from backend.domain.enums import KnowledgeArea, Status
from backend.domain.workspace import to_date

Record = dict[str, Any]


class Kind(StrEnum):
    SKILL = "skill"
    PRACTICE = "practice"


class Perspective(StrEnum):
    YESTERDAY = "yesterday"
    TODAY = "today"
    YEAR = "year"
    FUTURE = "future"


class PracticeState(StrEnum):
    NOT_STARTED = "not-started"
    SOMETIMES = "sometimes"
    REGULARLY = "regularly"


PERSPECTIVE_LABELS = {"yesterday": "Yesterday", "today": "Today", "year": "Coming year", "future": "Future"}
PERSPECTIVE_HELP = {
    "yesterday": "I should already know or do this, but there are gaps.",
    "today": "My current work needs this.",
    "year": "I will need this within about 12 months.",
    "future": "Later: a direction to watch.",
}
LEVEL_LABELS = {0: "None", 1: "Aware", 2: "With help", 3: "On my own", 4: "Can teach"}
STATE_LABELS = {"not-started": "Not started", "sometimes": "Sometimes", "regularly": "Regularly"}
REVIEW_DAYS = {"year": 90, "future": 180}  # Yesterday and Today are in daily view, so they get no reminder
MAX_TITLE, MAX_FREQUENCY, MAX_NOTE = 200, 100, 4000

FIELDS = ("kind", "title", "knowledge_area", "perspective", "current_level", "target_level", "frequency",
          "practice_state", "note", "shared", "starter_code", "reviewed_on", "achieved_on")
# What a Manager / Auditor sees of a shared item. The note is private, and so is everything not listed here.
SHARED_FIELDS = ("kind", "title", "knowledge_area", "perspective", "current_level", "target_level", "frequency",
                 "practice_state", "achieved_on")
_NOT_A_REVIEW = {"id", "shared", "activity_ids"}  # changing only these says nothing about the item's rating

DUPLICATE_STARTER = "This suggestion is already on your list."
NOT_IN_PERSONAL = "Sharing is for organisation workspaces."


def _one_of(value: Any, allowed: Iterable[str], what: str) -> str:
    if value not in {str(a) for a in allowed}:
        raise ValueError(f"Unknown {what}: {value!r}.")
    return str(value)


def _level(value: Any, lowest: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lowest <= value <= 4:
        raise ValueError(f"The {what} must be from {lowest} to 4.")
    return value


def is_review(data: Mapping[str, Any]) -> bool:
    """Does this save say something about where the item stands? Sharing or linking alone does not."""
    return bool(set(data) - _NOT_A_REVIEW)


def apply_changes(data: Mapping[str, Any], current: Mapping[str, Any] | None, today: date,
                  corporate: bool) -> Record:
    """The item's FIELDS after a save. `data` holds only what changes; `achieved` and `reviewed` are commands."""
    old = current or {}
    kind = _one_of(data.get("kind", old.get("kind")), Kind, "kind")
    if current and kind != old["kind"]:
        raise ValueError("A skill cannot become a practice, or the other way round. Add a new item instead.")

    def value(name: str, default: Any = None) -> Any:
        return data[name] if name in data else old.get(name, default)

    title = (value("title") or "").strip()
    if not 1 <= len(title) <= MAX_TITLE:
        raise ValueError(f"A title is required, up to {MAX_TITLE} characters.")
    frequency, note = (value("frequency") or "").strip(), (value("note") or "").strip()
    if len(frequency) > MAX_FREQUENCY or len(note) > MAX_NOTE:
        raise ValueError("The text is too long.")
    area = value("knowledge_area") or None
    starter = old.get("starter_code") if current else data.get("starter_code") or None
    if starter and starter not in STARTERS:
        raise ValueError("Unknown suggestion.")
    out: Record = {
        "kind": kind, "title": title,
        "knowledge_area": area and _one_of(area, KnowledgeArea, "knowledge area"),
        "perspective": _one_of(value("perspective"), Perspective, "perspective"),
        "current_level": None, "target_level": None, "frequency": "", "practice_state": None,
        "note": note, "shared": bool(value("shared", False)), "starter_code": starter,
        "reviewed_on": today if is_review(data) or not current else to_date(old.get("reviewed_on")),
        "achieved_on": to_date(old.get("achieved_on")),
    }
    if out["shared"] and not corporate:
        raise ValueError(NOT_IN_PERSONAL)
    if kind == Kind.SKILL:
        level = value("current_level")
        out["current_level"] = None if level is None else _level(level, 0, "current level")
        out["target_level"] = _level(value("target_level", 3), 1, "target level")
    else:
        out["frequency"] = frequency
        out["practice_state"] = _one_of(value("practice_state", "not-started"), PracticeState, "state")

    if data.get("achieved"):
        if not is_met(out):
            raise ValueError("Reach the target first, then mark it as achieved.")
        out["achieved_on"] = out["achieved_on"] or today
    elif "achieved" in data or not is_met(out):  # reopened, or changed so that the target is no longer reached
        out["achieved_on"] = None
    return out


def from_fixture(raw: Mapping[str, Any], today: date, corporate: bool) -> Record:
    """Demo data keeps its own dates; everything else follows the same rules as a save."""
    out = apply_changes({k: v for k, v in raw.items() if k in FIELDS}, None, today, corporate)
    return out | {k: to_date(raw[k]) for k in ("reviewed_on", "achieved_on") if raw.get(k)}


def gap(item: Mapping[str, Any]) -> int | None:
    """Levels still to go. None: a practice, or a skill that has not been assessed yet."""
    if item["kind"] != Kind.SKILL or item.get("current_level") is None:
        return None
    return max(0, item["target_level"] - item["current_level"])


def is_met(item: Mapping[str, Any]) -> bool:
    if item["kind"] == Kind.PRACTICE:
        return item.get("practice_state") == PracticeState.REGULARLY
    return gap(item) == 0


def needs_review(item: Mapping[str, Any], today: date) -> bool:
    limit, reviewed = REVIEW_DAYS.get(item["perspective"]), to_date(item.get("reviewed_on"))
    return bool(limit and reviewed and not item.get("achieved_on") and (today - reviewed).days >= limit)


def finished_links(item: Mapping[str, Any], activities: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Ids of the linked activities that are done."""
    return [i for i in item.get("activity_ids", ()) if activities.get(i, {}).get("status") == Status.DONE]


def to_rerate(item: Mapping[str, Any], activities: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Linked activities finished since the last rating: a reason to look at the level again."""
    if item.get("achieved_on"):
        return []
    return [i for i in finished_links(item, activities) if i not in set(item.get("rated_ids", ()))]


def sort_key(item: Mapping[str, Any]) -> tuple:
    """Not assessed first (it needs a decision), then the furthest from the target."""
    if item["kind"] == Kind.SKILL:
        distance = 9 if gap(item) is None else gap(item)
    else:
        distance = {"not-started": 2, "sometimes": 1}.get(item["practice_state"], 0)
    return (-distance, item["title"].lower())


def shared_view(item: Mapping[str, Any]) -> Record:
    """The only shape in which an item leaves its owner's workspace."""
    if not item.get("shared"):
        raise ValueError("This item is private.")
    return {f: item.get(f) for f in SHARED_FIELDS}


def team_view(members: Iterable[Mapping[str, Any]]) -> list[Record]:
    """members: [{"member": {...}, "items": [...]}]. People who share nothing are left out, not listed as such."""
    out = []
    for m in members:
        items = sorted((shared_view(i) for i in m["items"] if i.get("shared")), key=sort_key)
        if items:
            out.append({"member": {k: m["member"].get(k) for k in ("id", "display_name", "cost_center")},
                        "items": items})
    return out
