"""Request bodies. Responses are the plain record dicts shared with the UI."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
BodyT = Literal["ISC2", "ISACA", "PMI"]  # keep in step with cpe_rules.PROFILES


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ProfilePatch(_In):
    display_name: str | None = Field(None, max_length=200)
    headline: str | None = Field(None, max_length=200)
    base_currency: CurrencyT | None = None
    bodies: list[BodyT] | None = None
    onboarded: bool | None = None


class ActivityIn(_In):
    """Create (no id) or partial update (id set: only sent fields change)."""

    id: str | None = None
    code: str | None = Field(None, max_length=64)
    title: str | None = Field(None, min_length=1, max_length=500)
    activity_type: ActivityTypeT | None = None
    delivery_method: DeliveryT | None = None
    level: LevelT | None = None
    knowledge_area: AreaT | None = None
    status: StatusT | None = None
    priority: int | None = Field(None, ge=0, le=5)
    duration_minutes: int | None = Field(None, ge=0)
    actual_minutes: int | None = Field(None, ge=0)  # real effort logged by the learner
    cost_amount: float | None = Field(None, ge=0)
    cost_currency: CurrencyT | None = None
    funding_source: FundingT | None = None
    provider_id: str | None = Field(None, max_length=64)  # learning source; null clears it
    pathway: str | None = None
    comment: str | None = Field(None, max_length=4000)
    start_date: date | None = None
    end_date: date | None = None
    exam_date: date | None = None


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
    name: str
    issuer: str = Field(max_length=64)
    kind: Literal["certification", "applied-skill"] = "certification"
    credential_number: str = ""
    earned: date | None = None
    expires: date | None = None
    source: str = "manual"
    badge_url: str = ""


class CredentialPatch(_In):
    cert_id: str | None = Field(None, max_length=64)
    name: str | None = None
    issuer: str | None = Field(None, max_length=64)
    kind: Literal["certification", "applied-skill"] | None = None
    credential_number: str | None = None
    earned: date | None = None
    expires: date | None = None
    badge_url: str | None = None


class TranscriptIn(_In):
    text: str = Field(min_length=1, max_length=MAX_CHARS)


class CycleIn(_In):
    credential: str = Field(max_length=64)
    body: BodyT = "ISC2"
    membership: Literal["member", "associate"]
    start: date
    end: date
    amf_amount: float = Field(0, ge=0)
    amf_currency: CurrencyT = "USD"
    amf_due: date | None = None
    amf_paid: bool = False


class CyclePatch(_In):
    amf_paid: bool | None = None
    amf_due: date | None = None


class CpeEntryIn(_In):
    title: str = Field("", max_length=500)
    category: str
    group: Literal["A", "B"] = "A"
    credits: float
    activity_date: date
    credential: str
    exam_code: str | None = None
    summary: str = Field("", max_length=5000)
    activity_id: str | None = None


class NotificationsRead(BaseModel):
    """Mark these notifications read; `ids: null` marks all of them."""

    ids: list[str] | None = None
