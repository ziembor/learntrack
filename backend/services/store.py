"""Database-backed workspace operations for one signed-in user.

Method names and record shapes mirror ``app_ui.data.repository.Repository`` so the
HTTP layer stays thin and the UI sees the same data in mock and API mode.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend import fixtures
from backend.domain import development as dev
from backend.domain import team
from backend.domain import workspace as ws
from backend.domain.cpe_rules import ValidationResult
from backend.domain.mslearn_transcript import parse_transcript
from backend.domain.providers import clean_provider, code_for
from backend.jobs import queue
from backend.models import (
    BackgroundJob,
    CpeCycle,
    CpeEntry,
    Credential,
    DevelopmentItem,
    DevelopmentItemActivity,
    EvidenceBlob,
    EvidenceFile,
    FxRate,
    LearningActivity,
    LearningProvider,
    Notification,
    PassedExam,
    Tenant,
    User,
)

Record = dict[str, Any]

ACTIVITY_FIELDS = (
    "code", "title", "activity_type", "delivery_method", "level", "knowledge_area", "status", "priority",
    "duration_minutes", "actual_minutes", "cost_amount", "cost_currency", "funding_source", "pathway", "comment",
    "start_date", "end_date", "exam_date", "provider_id",
)
CREDENTIAL_FIELDS = ("cert_id", "name", "issuer", "kind", "credential_number", "earned", "expires", "source", "badge_url", "exams")
DATE_FIELDS = {"start_date", "end_date", "exam_date", "earned", "expires"}


class NotFound(KeyError):
    pass


def _iso(v: Any) -> Any:
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, uuid.UUID):
        return str(v)
    return v


def _uuid(value: Any) -> uuid.UUID:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise NotFound(value) from exc


def activity_dict(a: LearningActivity) -> Record:
    rec = {"id": str(a.id)} | {f: _iso(getattr(a, f)) for f in ACTIVITY_FIELDS}
    rec["baseline_cpe"] = _iso(a.baseline_cpe)
    return rec


def development_dict(d: DevelopmentItem) -> Record:
    """Without the linked activities: list_development adds them."""
    return {"id": str(d.id)} | {f: _iso(getattr(d, f)) for f in dev.FIELDS}


def provider_dict(p: LearningProvider) -> Record:
    return {"id": str(p.id), "scope": p.scope, "code": p.code, "name": p.name, "url": p.url, "archived": p.archived}


def provider_list(scope: str, tenant_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None):
    """One list: its scope and owners. Platform rows have no owners, so NULL is matched explicitly."""
    p = LearningProvider
    return select(p).where(
        p.scope == scope,
        p.tenant_id == tenant_id if tenant_id is not None else p.tenant_id.is_(None),
        p.user_id == user_id if user_id is not None else p.user_id.is_(None),
    )


async def save_provider(session: AsyncSession, query, scope: str, tenant_id: uuid.UUID | None,
                        user_id: uuid.UUID | None, rec: Record, duplicate: str) -> tuple[LearningProvider, Record | None]:
    """Create (no id) or change one entry of a list. Returns the row and its state before the change, if any."""
    rows = list(await session.scalars(query))
    row = None
    if rec.get("id"):
        row = next((r for r in rows if r.id == _uuid(rec["id"])), None)
        if row is None:
            raise NotFound(rec["id"])
    name, url = clean_provider(rec.get("name", row and row.name), rec.get("url", row and row.url))
    if any(r is not row and r.name.lower() == name.lower() for r in rows):
        raise ValueError(duplicate)
    before = None
    if row is None:
        row = LearningProvider(scope=scope, tenant_id=tenant_id, user_id=user_id, name=name, url=url,
                               code=rec.get("code") or code_for(name, {r.code for r in rows}))
        session.add(row)
    else:
        before = {"name": row.name, "url": row.url, "archived": row.archived}
        row.name, row.url = name, url
        if "archived" in rec:
            row.archived = bool(rec["archived"])
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:  # the database also refuses a duplicate name, in case two requests race
        raise ValueError(duplicate) from exc
    await session.refresh(row)  # loads server defaults (archived) before the row is read outside the session
    return row, before


async def remove_provider(session: AsyncSession, query, provider_id: Any) -> str:
    """ADR-20: an entry that any activity uses is archived (it stays on those activities); an unused one is deleted."""
    row = await session.scalar(query.where(LearningProvider.id == _uuid(provider_id)))
    if row is None:
        raise NotFound(provider_id)
    in_use = await session.scalar(select(func.count()).select_from(LearningActivity)
                                  .where(LearningActivity.provider_id == row.id))
    if in_use:
        row.archived = True
        await session.flush()
        return "archived"
    await session.delete(row)
    await session.flush()
    return "deleted"


def credential_dict(c: Credential) -> Record:
    return {"id": str(c.id)} | {f: _iso(getattr(c, f)) for f in CREDENTIAL_FIELDS}


def cycle_dict(c: CpeCycle) -> Record:
    return {
        "credential": c.credential, "body": c.body, "membership": c.membership,
        "start": c.start_date.isoformat(), "end": c.end_date.isoformat(),
        "amf_amount": float(c.amf_amount), "amf_currency": c.amf_currency,
        "amf_due": _iso(c.amf_due), "amf_paid": c.amf_paid,
    }


def entry_dict(e: CpeEntry) -> Record:
    return {
        "id": str(e.id), "title": e.title, "category": e.category, "group": e.cpe_group,
        "credits": float(e.credits), "activity_date": e.activity_date.isoformat(), "credential": e.credential,
        "exam_code": e.exam_code, "summary": e.summary, "activity_id": _iso(e.activity_id),
    }


def evidence_dict(f: EvidenceFile) -> Record:
    return {
        "id": str(f.id), "entry_id": str(f.entry_id), "filename": f.filename, "mime": f.mime,
        "size": f.size_bytes, "sha256": f.sha256_hash, "uploaded_at": f.uploaded_at.isoformat(),
        "has_payload": f.blob_id is not None,
    }


MIME = re.compile(r"[A-Za-z0-9][\w.+-]{0,62}/[A-Za-z0-9][\w.+-]{0,62}")
MAX_FILENAME = 255


def clean_file(filename: str, mime: str) -> tuple[str, str]:
    """A storable name and type for an uploaded file. Both come from the browser, so neither is trusted."""
    name = "".join(ch for ch in filename if ch.isprintable()).strip() or "evidence"
    if len(name) > MAX_FILENAME:
        stem, dot, ext = name.rpartition(".")
        ext = f".{ext}" if dot and len(ext) <= 10 else ""
        name = (stem or name)[:MAX_FILENAME - len(ext)] + ext
    return name, mime if MIME.fullmatch(mime) else "application/octet-stream"


def _coerce(field: str, value: Any) -> Any:
    if field in DATE_FIELDS:
        return ws.to_date(value)
    if field == "cost_amount" and value is not None:
        return Decimal(str(value))
    return value


class WorkspaceStore:
    def __init__(self, session: AsyncSession, user: User, tenant: Tenant, today: date,
                 platform_admin: bool = False) -> None:
        self.s = session
        self.user = user
        self.tenant = tenant
        self.today = today
        self.platform_admin = platform_admin or user.is_platform_admin

    @property
    def role(self) -> str:
        """The caller's effective role (ADR-18): owners of personal workspaces administer them."""
        return team.effective_role(self.user.role, self.tenant.kind)

    def _scope(self, model):
        return select(model).where(model.tenant_id == self.tenant.id, model.user_id == self.user.id)

    # ---- profile ------------------------------------------------------------
    def profile(self) -> Record:
        return {
            "id": self.user.dev_login or str(self.user.id),
            "display_name": self.user.display_name,
            "headline": self.user.headline,
            "base_currency": self.tenant.base_currency,
            "bodies": list(self.user.bodies or []),
            "onboarded": self.user.onboarded,
            "email": self.user.email,
            "role": self.role,
            "tenant_kind": self.tenant.kind,
            "tenant_name": self.tenant.name,
            "is_platform_admin": self.platform_admin,
        }

    async def update_profile(self, fields: Record) -> Record:
        for key in ("display_name", "headline", "bodies", "onboarded"):
            if key in fields:
                setattr(self.user, key, fields[key])
        if "base_currency" in fields and fields["base_currency"] != self.tenant.base_currency:
            if self.tenant.kind == "corporate":
                # A team setting: only a Tenant Admin changes it, from the Admin page (audited).
                raise PermissionError("Your organisation's base currency is set by its Tenant Admin.")
            self.tenant.base_currency = fields["base_currency"]
        await self.s.flush()
        return self.profile()

    # ---- learning providers (ADR-20) ------------------------------------------
    def _visible_providers(self):
        """Platform entries, this tenant's, and this user's own. RLS is off: every provider read goes through here."""
        p = LearningProvider
        return select(p).where(or_(
            p.scope == "platform",
            and_(p.scope == "tenant", p.tenant_id == self.tenant.id),
            and_(p.scope == "user", p.tenant_id == self.tenant.id, p.user_id == self.user.id),
        ))

    async def list_providers(self) -> list[Record]:
        """Includes archived entries, so old activities can still show their name."""
        rows = await self.s.scalars(self._visible_providers().order_by(func.lower(LearningProvider.name),
                                                                       LearningProvider.id))
        return [provider_dict(p) for p in rows]

    async def _check_provider(self, provider_id: Any, current: uuid.UUID | None) -> uuid.UUID | None:
        """The id to store. Invisible or unknown: NotFound. Archived: only an activity that already has it."""
        if provider_id in (None, ""):
            return None
        row = await self.s.scalar(self._visible_providers().where(LearningProvider.id == _uuid(provider_id)))
        if row is None:
            raise NotFound(provider_id)
        if row.archived and row.id != current:
            raise ValueError("This learning source is archived. Pick another one.")
        return row.id

    async def _platform_provider_id(self, code: str) -> uuid.UUID | None:
        """For imports. Codes repeat across lists, so this looks in the platform list only."""
        p = LearningProvider
        return await self.s.scalar(select(p.id).where(p.scope == "platform", p.code == code, p.archived.is_(False)))

    async def provider_id_for_code(self, code: str) -> uuid.UUID | None:
        """For fixtures and the seed. The learner's own entry wins over the organisation's, then the platform's."""
        rank = {"user": 0, "tenant": 1, "platform": 2}
        rows = await self.s.scalars(self._visible_providers().where(
            LearningProvider.code == code, LearningProvider.archived.is_(False)))
        best = min(rows, key=lambda r: rank[r.scope], default=None)
        return None if best is None else best.id

    async def list_own_providers(self) -> list[Record]:
        rows = await self.s.scalars(provider_list("user", self.tenant.id, self.user.id)
                                    .order_by(func.lower(LearningProvider.name)))
        return [provider_dict(p) for p in rows]

    async def save_own_provider(self, rec: Record) -> Record:
        row, _before = await save_provider(self.s, provider_list("user", self.tenant.id, self.user.id),
                                           "user", self.tenant.id, self.user.id, rec,
                                           "You already have a learning source with this name.")
        await self.s.flush()
        return provider_dict(row)

    async def remove_own_provider(self, provider_id: Any) -> str:
        return await remove_provider(self.s, provider_list("user", self.tenant.id, self.user.id), provider_id)

    # ---- roadmap ------------------------------------------------------------
    async def list_activities(self) -> list[Record]:
        rows = await self.s.scalars(self._scope(LearningActivity).order_by(LearningActivity.id))
        return [activity_dict(a) for a in rows]

    async def _activity(self, activity_id: Any) -> LearningActivity:
        row = await self.s.scalar(self._scope(LearningActivity).where(LearningActivity.id == _uuid(activity_id)))
        if row is None:
            raise NotFound(activity_id)
        return row

    async def upsert_activity(self, data: Record) -> Record:
        values = {f: _coerce(f, data[f]) for f in ACTIVITY_FIELDS if f in data}
        row = await self._activity(data["id"]) if data.get("id") else None
        if "provider_id" in values:
            values["provider_id"] = await self._check_provider(values["provider_id"], row and row.provider_id)
        if row is not None:
            for k, v in values.items():
                setattr(row, k, v)
        else:
            row = LearningActivity(tenant_id=self.tenant.id, user_id=self.user.id, **values)
            self.s.add(row)
        await self.s.flush()
        await self.s.refresh(row)
        return activity_dict(row)

    async def delete_activity(self, activity_id: Any) -> None:
        row = await self._activity(activity_id)
        await self.s.delete(row)
        await self.s.flush()

    # ---- development (ADR-26) -------------------------------------------------
    async def list_development(self) -> list[Record]:
        rows = await self.s.scalars(self._scope(DevelopmentItem).order_by(DevelopmentItem.id))
        items = {d.id: development_dict(d) | {"activity_ids": [], "rated_ids": []} for d in rows}
        links = await self.s.scalars(
            select(DevelopmentItemActivity).where(DevelopmentItemActivity.item_id.in_(list(items)))
            .order_by(DevelopmentItemActivity.activity_id))
        for link in links:
            items[link.item_id]["activity_ids"].append(str(link.activity_id))
            if link.rated:
                items[link.item_id]["rated_ids"].append(str(link.activity_id))
        return list(items.values())

    async def _development_item(self, item_id: Any) -> DevelopmentItem:
        row = await self.s.scalar(self._scope(DevelopmentItem).where(DevelopmentItem.id == _uuid(item_id)))
        if row is None:
            raise NotFound(item_id)
        return row

    async def upsert_development(self, data: Record, fixture: bool = False) -> Record:
        """Create (no id) or partial update. `fixture`: demo data that brings its own dates."""
        row = await self._development_item(data["id"]) if data.get("id") else None
        corporate = self.tenant.kind == "corporate"
        values = (dev.from_fixture(data, self.today, corporate) if fixture else
                  dev.apply_changes(data, row and development_dict(row), self.today, corporate))
        if row is None:
            row = DevelopmentItem(tenant_id=self.tenant.id, user_id=self.user.id, **values)
            self.s.add(row)
        else:
            for k, v in values.items():
                setattr(row, k, v)
        await self._flush_unique(dev.DUPLICATE_STARTER)
        links = {link.activity_id: link for link in await self.s.scalars(
            select(DevelopmentItemActivity).where(DevelopmentItemActivity.item_id == row.id))}
        if "activity_ids" in data:
            # Only the caller's own activities: _activity raises NotFound for anything else.
            wanted = {(await self._activity(i)).id for i in data["activity_ids"] or ()}
            for i in set(links) - wanted:
                await self.s.delete(links.pop(i))
            for i in wanted - set(links):
                links[i] = DevelopmentItemActivity(item_id=row.id, activity_id=i, tenant_id=self.tenant.id, rated=False)
                self.s.add(links[i])
        if fixture or dev.is_review(data):
            rated = ({_uuid(i) for i in data.get("rated_ids", ())} if fixture else set(await self.s.scalars(
                self._scope(LearningActivity).with_only_columns(LearningActivity.id)
                .where(LearningActivity.status == "done"))))
            for i, link in links.items():
                link.rated = i in rated
        await self.s.flush()
        return next(d for d in await self.list_development() if d["id"] == str(row.id))

    async def delete_development(self, item_id: Any) -> None:
        await self.s.delete(await self._development_item(item_id))
        await self.s.flush()

    # ---- credentials ------------------------------------------------------
    async def list_credentials(self) -> list[Record]:
        rows = await self.s.scalars(self._scope(Credential).order_by(Credential.id))
        return [credential_dict(c) for c in rows]

    async def _flush_unique(self, message: str) -> None:
        """Flush; a duplicate becomes a message for the user. The error ends the request, which rolls back."""
        try:
            await self.s.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":  # unique_violation
                raise
            raise ValueError(message) from exc

    async def add_credential(self, data: Record) -> Record:
        values = {f: _coerce(f, data.get(f)) for f in CREDENTIAL_FIELDS if data.get(f) is not None}
        row = Credential(tenant_id=self.tenant.id, user_id=self.user.id, **values)
        self.s.add(row)
        await self._flush_unique(ws.DUPLICATE_CREDENTIAL)
        return credential_dict(row)

    async def _credential(self, credential_id: Any) -> Credential:
        row = await self.s.scalar(self._scope(Credential).where(Credential.id == _uuid(credential_id)))
        if row is None:
            raise NotFound(credential_id)
        return row

    async def update_credential(self, credential_id: Any, fields: Record) -> Record:
        row = await self._credential(credential_id)
        for f in CREDENTIAL_FIELDS:
            if f in fields:
                setattr(row, f, _coerce(f, fields[f]))
        await self._flush_unique(ws.DUPLICATE_CREDENTIAL)
        return credential_dict(row)

    async def delete_credential(self, credential_id: Any) -> None:
        await self.s.delete(await self._credential(credential_id))
        await self.s.flush()

    async def passed_exams(self) -> list[str]:
        return list(await self.passed_exam_dates())

    async def passed_exam_dates(self) -> dict[str, date | None]:
        rows = await self.s.execute(
            select(PassedExam.exam_code, PassedExam.passed_on).where(PassedExam.user_id == self.user.id))
        return {code: passed_on for code, passed_on in rows}

    async def preview_transcript_import(self, text: str) -> Record:
        return ws.transcript_preview(
            await self.list_credentials(), await self.passed_exam_dates(), parse_transcript(text)
        )

    async def apply_import(self, text: str) -> Record:
        # Recompute server-side; never trust a client-supplied diff.
        preview = await self.preview_transcript_import(text)
        for c in preview["new_credentials"]:
            await self.add_credential(ws.credential_from_import(c))
        for c in preview["updated_credentials"]:
            row = await self.s.scalar(self._scope(Credential).where(Credential.cert_id == c["cert_id"]))
            for k, (_old, new) in c["changes"].items():
                setattr(row, k, _coerce(k, new))
        for e in preview["new_exams"]:
            self.s.add(PassedExam(tenant_id=self.tenant.id, user_id=self.user.id, exam_code=e["code"],
                                  passed_on=ws.to_date(e["passed"])))
        for e in preview["dated_exams"]:
            await self.s.execute(
                update(PassedExam)
                .where(PassedExam.user_id == self.user.id, func.upper(PassedExam.exam_code) == e["code"])
                .values(passed_on=ws.to_date(e["passed"])))
        await self.s.flush()
        return {
            "added": len(preview["new_credentials"]),
            "updated": len(preview["updated_credentials"]),
            "exams": len(preview["new_exams"]),
        }

    # ---- CPE ----------------------------------------------------------------
    async def list_cycles(self) -> list[Record]:
        rows = await self.s.scalars(self._scope(CpeCycle).order_by(CpeCycle.start_date))
        return [cycle_dict(c) for c in rows]

    async def add_cycle(self, data: Record) -> Record:
        ws.check_new_cycle(data, await self.list_cycles())
        row = CpeCycle(
            tenant_id=self.tenant.id, user_id=self.user.id, credential=data["credential"],
            body=data.get("body") or "ISC2", membership=data["membership"],
            start_date=ws.to_date(data["start"]), end_date=ws.to_date(data["end"]),
            amf_amount=Decimal(str(data.get("amf_amount") or 0)), amf_currency=data.get("amf_currency") or "USD",
            amf_due=ws.to_date(data.get("amf_due")), amf_paid=bool(data.get("amf_paid")),
        )
        self.s.add(row)
        await self._flush_unique(ws.DUPLICATE_CYCLE)
        return cycle_dict(row)

    async def update_cycle(self, credential: str, fields: Record, start: date | None = None) -> Record:
        cycle = ws.pick_cycle(await self.list_cycles(), credential, start, self.today)
        if cycle is None:
            raise NotFound(credential)
        row = await self.s.scalar(self._scope(CpeCycle).where(
            CpeCycle.credential == credential, CpeCycle.start_date == ws.to_date(cycle["start"])))
        if "amf_paid" in fields:
            row.amf_paid = bool(fields["amf_paid"])
        if "amf_due" in fields:
            row.amf_due = ws.to_date(fields["amf_due"])
        await self.s.flush()
        return cycle_dict(row)

    async def list_cpe_entries(self) -> list[Record]:
        rows = await self.s.scalars(self._scope(CpeEntry).order_by(CpeEntry.activity_date, CpeEntry.id))
        return [entry_dict(e) for e in rows]

    async def validate_cpe(self, entry: Record) -> ValidationResult:
        return ws.validate_cpe(entry, await self.list_cycles(), await self.list_cpe_entries(),
                               await self.passed_exam_dates())

    async def add_cpe_entry(self, entry: Record) -> Record:
        result = await self.validate_cpe(entry)
        if not result.ok:
            raise ValueError(result.errors)
        activity_id = None
        if entry.get("activity_id"):
            activity_id = (await self._activity(entry["activity_id"])).id
        row = CpeEntry(
            tenant_id=self.tenant.id, user_id=self.user.id, credential=entry["credential"],
            title=entry["title"].strip(), category=entry["category"], cpe_group=entry.get("group", "A"),
            credits=result.credits, activity_date=ws.to_date(entry["activity_date"]),
            exam_code=entry.get("exam_code") or None, summary=entry.get("summary") or "", activity_id=activity_id,
        )
        self.s.add(row)
        await self.s.flush()
        return entry_dict(row)

    async def validate_cpe_edit(self, entry_id: Any, entry: Record) -> ValidationResult:
        await self._entry(entry_id)  # NotFound outside this user's scope
        return ws.validate_cpe_edit(str(entry_id), entry, await self.list_cycles(), await self.list_cpe_entries(),
                                    await self.passed_exam_dates())

    async def update_cpe_entry(self, entry_id: Any, entry: Record) -> Record:
        result = await self.validate_cpe_edit(entry_id, entry)
        if not result.ok:
            raise ValueError(result.errors)
        row = await self._entry(entry_id)
        row.credential, row.title, row.category = entry["credential"], entry["title"].strip(), entry["category"]
        row.cpe_group, row.credits = entry.get("group", "A"), result.credits
        row.activity_date = ws.to_date(entry["activity_date"])
        row.exam_code, row.summary = entry.get("exam_code") or None, entry.get("summary") or ""
        if "activity_id" in entry:
            row.activity_id = (await self._activity(entry["activity_id"])).id if entry["activity_id"] else None
        await self.s.flush()
        return entry_dict(row)

    async def delete_cpe_entry(self, entry_id: Any) -> None:
        row = await self._entry(entry_id)
        blob_ids = set(await self.s.scalars(select(EvidenceFile.blob_id).where(EvidenceFile.entry_id == row.id)))
        await self.s.delete(row)  # evidence_files rows go with it (ON DELETE CASCADE)
        await self.s.flush()
        await self._drop_unused_blobs(blob_ids)

    async def delete_evidence(self, evidence_id: Any) -> None:
        f = await self.s.scalar(
            select(EvidenceFile)
            .join(CpeEntry, CpeEntry.id == EvidenceFile.entry_id)
            .where(EvidenceFile.id == _uuid(evidence_id), EvidenceFile.tenant_id == self.tenant.id,
                   CpeEntry.user_id == self.user.id)
        )
        if f is None:
            raise NotFound(evidence_id)
        blob_id = f.blob_id
        await self.s.delete(f)
        await self.s.flush()
        await self._drop_unused_blobs({blob_id})

    async def _drop_unused_blobs(self, blob_ids: set[Any]) -> None:
        """Blobs are shared by hash inside a tenant: delete one only when no file points at it any more."""
        for blob_id in {b for b in blob_ids if b is not None}:
            still_used = await self.s.scalar(select(EvidenceFile.id).where(EvidenceFile.blob_id == blob_id).limit(1))
            if still_used is None:
                blob = await self.s.get(EvidenceBlob, blob_id)
                if blob is not None:
                    await self.s.delete(blob)
        await self.s.flush()

    async def _entry(self, entry_id: Any) -> CpeEntry:
        row = await self.s.scalar(self._scope(CpeEntry).where(CpeEntry.id == _uuid(entry_id)))
        if row is None:
            raise NotFound(entry_id)
        return row

    # ---- evidence vault -------------------------------------------------------
    async def list_evidence(self, entry_id: str | None = None) -> list[Record]:
        q = (
            select(EvidenceFile)
            .join(CpeEntry, CpeEntry.id == EvidenceFile.entry_id)
            .where(EvidenceFile.tenant_id == self.tenant.id, CpeEntry.user_id == self.user.id)
            .order_by(EvidenceFile.id)
        )
        if entry_id:
            q = q.where(EvidenceFile.entry_id == _uuid(entry_id))
        return [evidence_dict(f) for f in await self.s.scalars(q)]

    async def attach_evidence(self, entry_id: str, filename: str, mime: str, payload: bytes) -> Record:
        filename, mime = clean_file(filename, mime)
        entry = await self._entry(entry_id)
        sha = hashlib.sha256(payload).hexdigest()
        same = await self.s.scalar(
            select(EvidenceFile).where(EvidenceFile.entry_id == entry.id, EvidenceFile.sha256_hash == sha)
        )
        if same is not None:
            return evidence_dict(same) | {"deduplicated": True}
        # Blobs are shared per tenant, but only report a duplicate of this user's own files: telling Kim
        # that a colleague already uploaded the same bytes would leak across users.
        reused = await self.s.scalar(
            select(EvidenceFile.id).join(CpeEntry, CpeEntry.id == EvidenceFile.entry_id)
            .where(CpeEntry.user_id == self.user.id, EvidenceFile.sha256_hash == sha).limit(1)) is not None
        blob_id, _ = await self._store_blob(sha, payload)
        row = EvidenceFile(
            tenant_id=self.tenant.id, entry_id=entry.id, blob_id=blob_id, filename=filename,
            mime=mime, size_bytes=len(payload), sha256_hash=sha,
            uploaded_at=self.today,
        )
        self.s.add(row)
        await self.s.flush()
        return evidence_dict(row) | {"deduplicated": reused}

    async def _store_blob(self, sha: str, payload: bytes) -> tuple[uuid.UUID, bool]:
        """One blob per (tenant, sha256): identical files are stored once."""
        existing = await self.s.scalar(
            select(EvidenceBlob.id).where(EvidenceBlob.tenant_id == self.tenant.id, EvidenceBlob.sha256_hash == sha)
        )
        if existing is not None:
            return existing, True
        blob = EvidenceBlob(tenant_id=self.tenant.id, sha256_hash=sha, payload=payload)
        self.s.add(blob)
        await self.s.flush()
        return blob.id, False

    async def evidence_payload(self, evidence_id: str) -> tuple[Record, bytes | None]:
        f = await self.s.scalar(
            select(EvidenceFile)
            .join(CpeEntry, CpeEntry.id == EvidenceFile.entry_id)
            .where(EvidenceFile.id == _uuid(evidence_id), EvidenceFile.tenant_id == self.tenant.id,
                   CpeEntry.user_id == self.user.id)
        )
        if f is None:
            raise NotFound(evidence_id)
        if f.blob_id is None:
            return evidence_dict(f), None
        payload = await self.s.scalar(select(EvidenceBlob.payload).where(EvidenceBlob.id == f.blob_id))
        return evidence_dict(f), payload

    # ---- summaries ----------------------------------------------------------
    async def cycle_summary(self) -> list[Record]:
        out = []
        for rec, progress, roll in ws.cycle_summary(await self.list_cycles(), await self.list_cpe_entries(), self.today):
            out.append({"cycle": rec, "progress": ws.progress_to_dict(progress), "rollover": float(roll)})
        return out

    async def fx_info(self) -> Record:
        as_of = await self.s.scalar(select(func.max(FxRate.as_of)))
        if as_of is None:
            return fixtures.fx_rates()
        rows = (await self.s.scalars(select(FxRate).where(FxRate.as_of == as_of))).all()
        return {
            "as_of": as_of.isoformat(),
            "source": rows[0].source if rows else "",
            "rates": {r.currency: str(r.per_eur.normalize()) for r in rows},
        }

    async def last_fx_job(self) -> Record | None:
        """The most recent FX sync (scheduled or manual), for "last refreshed" in the UI."""
        # Ignore jobs the scheduler queued ahead of time (run_at later today): they have not started yet.
        row = await self.s.scalar(select(BackgroundJob)
                                  .where(BackgroundJob.kind == "fx.sync", BackgroundJob.run_at <= func.now())
                                  .order_by(BackgroundJob.run_at.desc(), BackgroundJob.created_at.desc()).limit(1))
        return None if row is None else queue.job_dict(row.__dict__)

    async def refresh_fx(self, now_key: str) -> Record:
        """Queue an FX sync now. One per minute per workspace: double clicks return the same job."""
        job, _ = await queue.enqueue(self.s, "fx.sync", dedupe_key=f"fx.sync:manual:{self.tenant.id}:{now_key}",
                                     tenant_id=self.tenant.id, user_id=self.user.id, max_attempts=3)
        return job

    async def get_job(self, job_id: Any) -> Record:
        row = await self.s.get(BackgroundJob, _uuid(job_id))
        if row is None or row.user_id != self.user.id:
            raise NotFound(job_id)
        return queue.job_dict(row.__dict__)

    # ---- notifications -----------------------------------------------------------
    async def list_notifications(self, unread_only: bool = False) -> list[Record]:
        q = select(Notification).where(Notification.user_id == self.user.id)
        if unread_only:
            q = q.where(Notification.read_at.is_(None))
        rows = await self.s.scalars(q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(200))
        return [notification_dict(n) for n in rows]

    async def mark_notifications_read(self, ids: list[str] | None) -> int:
        q = (update(Notification).where(Notification.user_id == self.user.id, Notification.read_at.is_(None))
             .values(read_at=func.now()))
        if ids is not None:
            q = q.where(Notification.id.in_([_uuid(i) for i in ids]))
        return (await self.s.execute(q)).rowcount or 0

    async def spend_summary(self, year: int | None) -> list[Record]:
        fx = await self.fx_info()
        return ws.spend_rows(await self.list_activities(), self.tenant.base_currency, fx["rates"], year)

    async def export(self) -> Record:
        return {
            "profile": self.profile(),
            "activities": await self.list_activities(),
            "development": await self.list_development(),
            "credentials": await self.list_credentials(),
            "cycles": await self.list_cycles(),
            "passed_exams": await self.passed_exams(),
            "cpe_entries": await self.list_cpe_entries(),
            "evidence": await self.list_evidence(),
            "providers": await self.list_providers(),
        }

    async def wipe(self) -> None:
        """Dev reset: remove everything this user owns (the tenant row stays)."""
        # By user, never by tenant: in a corporate tenant the colleagues' data must survive (ADR-18).
        blob_ids = set(await self.s.scalars(
            select(EvidenceFile.blob_id).join(CpeEntry, CpeEntry.id == EvidenceFile.entry_id)
            .where(CpeEntry.user_id == self.user.id)))
        # Activities before learning sources: an activity refers to its source (ADR-20).
        for model in (Notification, CpeEntry, CpeCycle, PassedExam, Credential, DevelopmentItem, LearningActivity,
                      LearningProvider):
            await self.s.execute(delete(model).where(model.user_id == self.user.id))  # evidence_files cascade
        await self.s.flush()
        await self._drop_unused_blobs(blob_ids)


def notification_dict(n: Notification) -> Record:
    return {
        "id": str(n.id), "kind": n.kind, "ref_id": _iso(n.ref_id), "threshold": n.threshold, "title": n.title,
        "body": n.body, "due_date": _iso(n.due_date), "created_at": n.created_at.isoformat(),
        "read": n.read_at is not None,
    }
