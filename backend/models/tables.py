"""SQLAlchemy 2.0 models. DDL is owned by Alembic (backend/migrations); keep both in sync.

Every tenant-scoped table carries tenant_id (RLS policies arrive with OIDC in phase 3).
Primary keys default to PostgreSQL 18+/19 native uuidv7().
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UUID7 = text("uuidv7()")
BASELINE_CPE_SQL = "ROUND((COALESCE(duration_minutes, 0) / 60.0) * 4, 0) / 4.0"


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUID7)


def _tenant() -> Mapped[uuid.UUID]:
    # No single-column index here: the migrations create (tenant_id, id) indexes where they are wanted, declared per table.
    return mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _user() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = _pk()
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16), server_default="personal")
    base_currency: Mapped[str] = mapped_column(CHAR(3), server_default="PLN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_tenant", "tenant_id", "id"),
        UniqueConstraint("oidc_issuer", "oidc_subject", name="users_oidc_identity_key"),
    )
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    dev_login: Mapped[str | None] = mapped_column(String(64), unique=True)
    # OIDC identity (ADR-16): (issuer, subject) is the key; email is informational only.
    oidc_issuer: Mapped[str | None] = mapped_column(Text)
    oidc_subject: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    # True only when the provider's last ID token said email_verified. Gates every email-based grant (ADR-18).
    email_verified: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # Phase 5 (ADR-18): tenant role, global platform-admin flag, cost center.
    role: Mapped[str] = mapped_column(String(16), server_default="learner")
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, server_default="false")
    cost_center_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cost_centers.id", ondelete="SET NULL"))
    display_name: Mapped[str] = mapped_column(Text, server_default="")
    headline: Mapped[str] = mapped_column(Text, server_default="")
    bodies: Mapped[list[str]] = mapped_column(ARRAY(String(16)), server_default="{}")
    onboarded: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class LearningProvider(Base):
    """A "learning source" (ADR-20). Platform rows have no tenant, so every query must filter by scope."""

    __tablename__ = "learning_providers"
    # NULLS NOT DISTINCT: the platform list (no tenant, no user) is unique too (migration 0006).
    __table_args__ = (
        Index("learning_providers_code_key", "tenant_id", "user_id", "code", unique=True,
              postgresql_nulls_not_distinct=True),
        Index("learning_providers_name_key", "tenant_id", "user_id", text("lower(name)"), unique=True,
              postgresql_nulls_not_distinct=True),
        Index("learning_providers_user_idx", "user_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    scope: Mapped[str] = mapped_column(String(16))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class LearningActivity(Base):
    __tablename__ = "learning_activities"
    __table_args__ = (
        Index("ix_activities_tenant", "tenant_id", "id"),
        Index("learning_activities_provider_idx", "provider_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    code: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    activity_type: Mapped[str] = mapped_column(String(32))
    delivery_method: Mapped[str | None] = mapped_column(String(64))
    level: Mapped[str | None] = mapped_column(String(32))
    knowledge_area: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), server_default="planned")
    priority: Mapped[int] = mapped_column(SmallInteger, server_default="2")
    duration_minutes: Mapped[int | None] = mapped_column(Integer)  # expected effort
    actual_minutes: Mapped[int | None] = mapped_column(Integer)  # real effort (migration 0002)
    # Zero-storage VIRTUAL generated column (PG 18+ default for generated columns).
    baseline_cpe: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), Computed(BASELINE_CPE_SQL, persisted=False)
    )
    cost_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_currency: Mapped[str | None] = mapped_column(CHAR(3))
    funding_source: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_providers.id"))
    pathway: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)  # free-text note (migration 0002)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    exam_date: Mapped[date | None] = mapped_column(Date)
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("learning_activities.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class DevelopmentItem(Base):
    """A skill or practice on the learner's development plan (ADR-26). Private unless `shared`."""

    __tablename__ = "development_items"
    __table_args__ = (UniqueConstraint("user_id", "starter_code", name="development_items_starter_key"),
                      Index("ix_development_items_tenant", "tenant_id", "id"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(Text)
    knowledge_area: Mapped[str | None] = mapped_column(String(32))
    perspective: Mapped[str] = mapped_column(String(16))
    current_level: Mapped[int | None] = mapped_column(SmallInteger)  # NULL: not assessed yet
    target_level: Mapped[int | None] = mapped_column(SmallInteger)
    frequency: Mapped[str] = mapped_column(Text, server_default="")
    practice_state: Mapped[str | None] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text, server_default="")
    shared: Mapped[bool] = mapped_column(Boolean, server_default="false")
    starter_code: Mapped[str | None] = mapped_column(String(64))
    reviewed_on: Mapped[date] = mapped_column(Date)
    achieved_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class DevelopmentItemActivity(Base):
    """A roadmap activity that helps with an item. `rated`: it was done when the learner last rated the item."""

    __tablename__ = "development_item_activities"
    __table_args__ = (Index("development_item_activities_activity_idx", "activity_id"),)
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("development_items.id", ondelete="CASCADE"), primary_key=True)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_activities.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    rated: Mapped[bool] = mapped_column(Boolean, server_default="false")


class Credential(Base):
    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("user_id", "cert_id"), Index("ix_credentials_tenant", "tenant_id", "id"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    cert_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    credential_number: Mapped[str] = mapped_column(String(128), server_default="")
    earned: Mapped[date | None] = mapped_column(Date)
    expires: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), server_default="manual")
    badge_url: Mapped[str] = mapped_column(Text, server_default="")
    # Exams shown on the card, from the transcript import: [{"code", "title", "passed"}].
    exams: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))


class PassedExam(Base):
    __tablename__ = "passed_exams"
    __table_args__ = (UniqueConstraint("user_id", "exam_code"), Index("ix_passed_exams_tenant", "tenant_id", "id"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    exam_code: Mapped[str] = mapped_column(String(64))
    passed_on: Mapped[date | None]  # unknown for exams recorded without a date


class CpeCycle(Base):
    __tablename__ = "cpe_cycles"
    __table_args__ = (UniqueConstraint("user_id", "credential", "start_date"),
                      Index("ix_cpe_cycles_tenant", "tenant_id", "id"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    credential: Mapped[str] = mapped_column(String(64))
    body: Mapped[str] = mapped_column(String(16), server_default="ISC2")
    membership: Mapped[str] = mapped_column(String(16))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    amf_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")
    amf_currency: Mapped[str] = mapped_column(CHAR(3), server_default="USD")
    amf_due: Mapped[date | None] = mapped_column(Date)
    amf_paid: Mapped[bool] = mapped_column(Boolean, server_default="false")


class CpeEntry(Base):
    __tablename__ = "cpe_entries"
    __table_args__ = (Index("ix_cpe_entries_tenant", "tenant_id", "id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    credential: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32))
    cpe_group: Mapped[str] = mapped_column(CHAR(1))
    credits: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    activity_date: Mapped[date] = mapped_column(Date)
    exam_code: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(Text, server_default="")
    activity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_activities.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class EvidenceBlob(Base):
    __tablename__ = "evidence_blobs"
    __table_args__ = (UniqueConstraint("tenant_id", "sha256_hash"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    sha256_hash: Mapped[str] = mapped_column(CHAR(64))
    payload: Mapped[bytes] = mapped_column(LargeBinary)


class EvidenceFile(Base):
    __tablename__ = "evidence_files"
    __table_args__ = (Index("ix_evidence_files_tenant", "tenant_id", "id"), Index("ix_evidence_files_entry", "entry_id"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cpe_entries.id", ondelete="CASCADE"))
    blob_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("evidence_blobs.id"))
    filename: Mapped[str] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256_hash: Mapped[str] = mapped_column(String(64))
    uploaded_at: Mapped[date] = mapped_column(Date)


class CostCenter(Base):
    __tablename__ = "cost_centers"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(Text)
    annual_budget: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    currency: Mapped[str] = mapped_column(CHAR(3))


class TenantDomain(Base):
    __tablename__ = "tenant_domains"
    __table_args__ = (
        UniqueConstraint("tenant_id", "domain", "issuer"),
        # Only one organisation can hold an approved domain; a pending claim never blocks another one.
        Index("tenant_domains_approved_idx", "domain", "issuer", unique=True,
              postgresql_where=text("approved_at IS NOT NULL")),
    )
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    domain: Mapped[str] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL: joins nobody yet


class TenantInvite(Base):
    __tablename__ = "tenant_invites"
    __table_args__ = (UniqueConstraint("tenant_id", "email"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    email: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # ADR-28


class AuditEvent(Base):
    """Append-only (a trigger rejects UPDATE/DELETE). No foreign keys: the trail outlives its subjects."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("audit_events_tenant_idx", "tenant_id", text("created_at DESC")),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_label: Mapped[str] = mapped_column(Text, server_default="")
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32), server_default="")
    target_id: Mapped[str | None] = mapped_column(Text)
    before_state: Mapped[dict | None] = mapped_column(JSONB)
    after_state: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class AuthPendingLogin(Base):
    """An OIDC sign-in that went to the IdP and has not come back yet (UNLOGGED, ~10 minutes)."""

    __tablename__ = "auth_pending_logins"
    __table_args__ = {"prefixes": ["UNLOGGED"]}
    state_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    nonce: Mapped[str] = mapped_column(Text)
    code_verifier: Mapped[str] = mapped_column(Text)
    return_to: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class AuthSession(Base):
    """A signed-in browser. Only sha256(session id) is stored; IdP tokens are AES-256-GCM ciphertext."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("auth_sessions_user_idx", "user_id"),
        Index("auth_sessions_expires_idx", "expires_at"),
        {"prefixes": ["UNLOGGED"]},
    )
    id: Mapped[uuid.UUID] = _pk()
    sid_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[uuid.UUID] = _user()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    tokens: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BackgroundJob(Base):
    """A unit of background work (ADR-17). Claimed with FOR UPDATE SKIP LOCKED; see backend/jobs/queue.py."""

    __tablename__ = "background_jobs"
    __table_args__ = (
        Index("background_jobs_due_idx", "run_at", postgresql_where=text("status IN ('queued', 'failed')")),
        Index("background_jobs_lease_idx", "locked_until", postgresql_where=text("status = 'running'")),
        Index("background_jobs_user_idx", "user_id", text("created_at DESC")),
    )
    id: Mapped[uuid.UUID] = _pk()
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, server_default="5")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict | None] = mapped_column(JSONB)
    dedupe_key: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "ref_id", "threshold", "due_date", name="notifications_once",
                         postgresql_nulls_not_distinct=True),
        Index("notifications_user_idx", "user_id", text("created_at DESC")),
    )
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    kind: Mapped[str] = mapped_column(String(32))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    threshold: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FxRate(Base):
    __tablename__ = "fx_rates"
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    per_eur: Mapped[Decimal] = mapped_column(Numeric(14, 6))
    source: Mapped[str] = mapped_column(Text)
