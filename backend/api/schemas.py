"""Request bodies. Responses are the plain record dicts shared with the UI."""

from __future__ import annotations

from datetime import date
from typing import Any, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.domain.development import MAX_FREQUENCY, MAX_NOTE, MAX_TITLE
from backend.domain.mslearn_transcript import MAX_CHARS

ActivityTypeT = Literal["exam", "refresh", "course", "esi-course", "blended-course", "workshop", "webinar",
                        "conference", "book", "assessment"]
StatusT = Literal["planned", "prepare", "paid", "it-happens-now", "done", "postponed", "failed-rework",
                  "failed-abandon", "abandon"]
DeliveryT = Literal["Online Self-Paced", "Adaptive Online Self-Paced", "Online Instructor-Led", "In-Person"]
LevelT = Literal["Foundational", "Intermediate", "Advanced"]
AreaT = Literal["Strategy", "Compliance", "Operations", "AI", "Security"]
CurrencyT = Literal["PLN", "EUR", "USD"]
FundingT = Literal["employer-budget", "subscription", "personal", "trainer-discount"]
MAX_INT = 2**31 - 1  # PostgreSQL INTEGER
BodyT = Literal["ISC2", "ISACA", "PMI"]  # keep in step with cpe_rules.PROFILES


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    # Optional in a partial update, so typed `| None`, but the column is NOT NULL: leaving out is fine, null is not.
    not_null: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="before")
    @classmethod
    def _reject_nul(cls, data: Any) -> Any:
        """PostgreSQL cannot store a NUL character."""
        def has_nul(v: Any) -> bool:
            if isinstance(v, str):
                return "\0" in v
            return any(map(has_nul, v.values() if isinstance(v, dict) else v)) if isinstance(v, (dict, list)) else False
        if has_nul(data):
            raise ValueError("The text contains a character that cannot be saved.")
        return data

    @model_validator(mode="after")
    def _reject_null(self) -> Self:
        empty = [f for f in self.not_null if f in self.model_fields_set and getattr(self, f) is None]
        if empty:
            raise ValueError(f"{', '.join(empty)} cannot be null")
        return self


class ProfilePatch(_In):
    not_null = ("display_name", "headline", "base_currency", "bodies", "onboarded")
    display_name: str | None = Field(None, max_length=200)
    headline: str | None = Field(None, max_length=200)
    base_currency: CurrencyT | None = None
    bodies: list[BodyT] | None = None
    onboarded: bool | None = None


class ActivityIn(_In):
    """Create (no id) or partial update (id set: only sent fields change)."""

    not_null = ("code", "title", "activity_type", "status", "priority")
    id: str | None = None
    code: str | None = Field(None, max_length=64)
    title: str | None = Field(None, min_length=1, max_length=500)
    activity_type: ActivityTypeT | None = None
    delivery_method: DeliveryT | None = None
    level: LevelT | None = None
    knowledge_area: AreaT | None = None
    status: StatusT | None = None
    priority: int | None = Field(None, ge=0, le=5)
    duration_minutes: int | None = Field(None, ge=0, le=MAX_INT)
    actual_minutes: int | None = Field(None, ge=0, le=MAX_INT)  # real effort logged by the learner
    cost_amount: float | None = Field(None, ge=0, lt=1e10)
    cost_currency: CurrencyT | None = None
    funding_source: FundingT | None = None
    provider_id: str | None = Field(None, max_length=64)  # learning source; null clears it
    pathway: str | None = Field(None, max_length=500)
    comment: str | None = Field(None, max_length=4000)
    start_date: date | None = None
    end_date: date | None = None
    exam_date: date | None = None


class DevelopmentItemIn(_In):
    """Create (no id) or partial update. Which fields belong to a skill or a practice: backend.domain.development."""

    not_null = ("kind", "title", "perspective", "target_level", "frequency", "practice_state", "note", "shared",
                "activity_ids", "achieved", "reviewed")
    kind: Literal["skill", "practice"] | None = None
    title: str | None = Field(None, min_length=1, max_length=MAX_TITLE)
    knowledge_area: AreaT | None = None
    perspective: Literal["yesterday", "today", "year", "future"] | None = None
    current_level: int | None = Field(None, ge=0, le=4)  # null: not assessed
    target_level: int | None = Field(None, ge=1, le=4)
    frequency: str | None = Field(None, max_length=MAX_FREQUENCY)
    practice_state: Literal["not-started", "sometimes", "regularly"] | None = None
    note: str | None = Field(None, max_length=MAX_NOTE)
    shared: bool | None = None
    starter_code: str | None = Field(None, max_length=64)
    activity_ids: list[str] | None = Field(None, max_length=100)
    achieved: bool | None = None  # false reopens
    reviewed: bool | None = None  # "still right": nothing else changes


class ProviderIn(_In):
    """A learning source (ADR-20). Length and link rules are checked by backend.domain.providers.clean_provider."""

    name: str
    url: str


class ProviderPatch(_In):
    name: str | None = None
    url: str | None = None
    archived: bool | None = None  # False restores an archived entry


class CredentialIn(_In):
    cert_id: str = Field(max_length=64)
    name: str = Field(max_length=500)
    issuer: str = Field(max_length=64)
    kind: Literal["certification", "applied-skill"] = "certification"
    credential_number: str = Field("", max_length=128)
    earned: date | None = None
    expires: date | None = None
    source: str = Field("manual", max_length=32)
    badge_url: str = Field("", max_length=2000)


class CredentialPatch(_In):
    not_null = ("cert_id", "name", "issuer", "kind", "credential_number", "badge_url")
    cert_id: str | None = Field(None, max_length=64)
    name: str | None = Field(None, max_length=500)
    issuer: str | None = Field(None, max_length=64)
    kind: Literal["certification", "applied-skill"] | None = None
    credential_number: str | None = Field(None, max_length=128)
    earned: date | None = None
    expires: date | None = None
    badge_url: str | None = Field(None, max_length=2000)


class TranscriptIn(_In):
    text: str = Field(min_length=1, max_length=MAX_CHARS)


class CycleIn(_In):
    credential: str = Field(max_length=64)
    body: BodyT = "ISC2"
    membership: Literal["member", "associate"]
    start: date
    end: date
    amf_amount: float = Field(0, ge=0, lt=1e8)
    amf_currency: CurrencyT = "USD"
    amf_due: date | None = None
    amf_paid: bool = False


class CyclePatch(_In):
    not_null = ("amf_paid",)
    amf_paid: bool | None = None
    amf_due: date | None = None


class CpeEntryIn(_In):
    title: str = Field("", max_length=500)
    category: str = Field(max_length=64)
    group: Literal["A", "B"] = "A"
    credits: float
    activity_date: date
    credential: str = Field(max_length=64)
    exam_code: str | None = Field(None, max_length=64)
    summary: str = Field("", max_length=5000)
    activity_id: str | None = None


class NotificationsRead(_In):
    """Mark these notifications read; `ids: null` marks all of them."""

    ids: list[str] | None = Field(None, max_length=1000)
