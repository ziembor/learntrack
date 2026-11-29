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
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UUID7 = text("uuidv7()")
BASELINE_CPE_SQL = "ROUND((COALESCE(duration_minutes, 0) / 60.0) * 4, 0) / 4.0"


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUID7)


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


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
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    dev_login: Mapped[str | None] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(Text, server_default="")
    headline: Mapped[str] = mapped_column(Text, server_default="")
    bodies: Mapped[list[str]] = mapped_column(ARRAY(String(16)), server_default="{}")
    onboarded: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class LearningActivity(Base):
    __tablename__ = "learning_activities"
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
    pathway: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)  # free-text note (migration 0002)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    exam_date: Mapped[date | None] = mapped_column(Date)
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("learning_activities.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class Credential(Base):
    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("user_id", "cert_id"),)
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


class PassedExam(Base):
    __tablename__ = "passed_exams"
    __table_args__ = (UniqueConstraint("user_id", "exam_code"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user()
    exam_code: Mapped[str] = mapped_column(String(64))


class CpeCycle(Base):
    __tablename__ = "cpe_cycles"
    __table_args__ = (UniqueConstraint("user_id", "credential"),)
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
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cpe_entries.id", ondelete="CASCADE"))
    blob_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("evidence_blobs.id"))
    filename: Mapped[str] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256_hash: Mapped[str] = mapped_column(String(64))
    uploaded_at: Mapped[date] = mapped_column(Date)


class FxRate(Base):
    __tablename__ = "fx_rates"
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    per_eur: Mapped[Decimal] = mapped_column(Numeric(14, 6))
    source: Mapped[str] = mapped_column(Text)
