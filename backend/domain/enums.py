"""Controlled vocabularies from FR-2 (activities, states, priorities, classification)."""

from __future__ import annotations

from enum import IntEnum, StrEnum


class ActivityType(StrEnum):
    EXAM = "exam"
    REFRESH = "refresh"
    COURSE = "course"
    ESI_COURSE = "esi-course"
    BLENDED_COURSE = "blended-course"
    WORKSHOP = "workshop"
    WEBINAR = "webinar"
    CONFERENCE = "conference"
    BOOK = "book"
    ASSESSMENT = "assessment"


class Status(StrEnum):
    PLANNED = "planned"
    PREPARE = "prepare"
    PAID = "paid"
    IT_HAPPENS_NOW = "it-happens-now"
    DONE = "done"
    POSTPONED = "postponed"
    FAILED_REWORK = "failed-rework"
    FAILED_ABANDON = "failed-abandon"
    ABANDON = "abandon"


class Priority(IntEnum):
    URGENT = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3
    SOMEDAY = 4
    PARKED = 5  # spec: "5-Abandon"; shown as "Parked" so it is not confused with Status.ABANDON


PRIORITY_LABELS: dict[int, str] = {
    0: "0 – Urgent",
    1: "1 – High",
    2: "2 – Normal",
    3: "3 – Low",
    4: "4 – Someday",
    5: "5 – Parked",
}


class DeliveryMethod(StrEnum):
    ONLINE_SELF_PACED = "Online Self-Paced"
    ADAPTIVE_ONLINE_SELF_PACED = "Adaptive Online Self-Paced"
    ONLINE_INSTRUCTOR_LED = "Online Instructor-Led"
    IN_PERSON = "In-Person"


class Level(StrEnum):
    FOUNDATIONAL = "Foundational"
    INTERMEDIATE = "Intermediate"
    ADVANCED = "Advanced"


class KnowledgeArea(StrEnum):
    STRATEGY = "Strategy"
    COMPLIANCE = "Compliance"
    OPERATIONS = "Operations"
    AI = "AI"
    SECURITY = "Security"


class FundingSource(StrEnum):
    EMPLOYER = "employer-budget"
    SUBSCRIPTION = "subscription"
    PERSONAL = "personal"
    TRAINER_DISCOUNT = "trainer-discount"


class Currency(StrEnum):
    PLN = "PLN"
    EUR = "EUR"
    USD = "USD"


# Board columns: each groups one or more statuses so the board stays readable.
STATUS_GROUPS: dict[str, tuple[Status, ...]] = {
    "Planned": (Status.PLANNED, Status.PREPARE),
    "Booked": (Status.PAID,),
    "In progress": (Status.IT_HAPPENS_NOW,),
    "On hold": (Status.POSTPONED, Status.FAILED_REWORK),
    "Done": (Status.DONE,),
    "Closed": (Status.FAILED_ABANDON, Status.ABANDON),
}

OPEN_STATUSES: frozenset[Status] = frozenset(
    {Status.PLANNED, Status.PREPARE, Status.PAID, Status.IT_HAPPENS_NOW, Status.POSTPONED, Status.FAILED_REWORK}
)


def status_group(status: str) -> str:
    for group, members in STATUS_GROUPS.items():
        if status in members:
            return group
    raise ValueError(f"unknown status: {status!r}")
