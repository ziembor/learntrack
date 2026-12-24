"""Joining an organisation by invite, and leaving it (ADR-28).

A person's learning data follows them: into the organisation when they accept, and back into a personal workspace
when a Tenant Admin removes them. Nothing here is reachable without the invite's own email or the Tenant Admin role.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    AuditEvent,
    AuthSession,
    Base,
    CpeEntry,
    DevelopmentItem,
    DevelopmentItemActivity,
    EvidenceBlob,
    EvidenceFile,
    LearningActivity,
    LearningProvider,
    Tenant,
    TenantInvite,
    User,
)
from backend.services.store import NotFound, WorkspaceStore, _uuid, provider_list, save_provider

Record = dict[str, Any]
# Every table with rows of one user in one tenant. Taken from the models, so a new table is never forgotten.
OWNED = [t for t in Base.metadata.sorted_tables if {"tenant_id", "user_id"} <= set(t.columns.keys())]


async def move_user(s: AsyncSession, user: User, target: Tenant) -> None:
    """Move a user and everything they own to another tenant. The caller sets role, cost center and audit entries."""
    old = user.tenant_id
    for table in OWNED:
        await s.execute(update(table).where(table.c.user_id == user.id).values(tenant_id=target.id))
    items = select(DevelopmentItem.id).where(DevelopmentItem.user_id == user.id)
    link, file, blob = DevelopmentItemActivity.__table__, EvidenceFile.__table__, EvidenceBlob.__table__
    await s.execute(update(link).where(link.c.item_id.in_(items)).values(tenant_id=target.id))

    # Evidence content is stored once per tenant and hash, so it is copied and the old copy dropped if unused.
    mine = file.c.entry_id.in_(select(CpeEntry.id).where(CpeEntry.user_id == user.id))
    old_blobs = set(await s.scalars(select(file.c.blob_id).where(mine, file.c.blob_id.is_not(None))))
    if old_blobs:
        copied = select(func.cast(str(target.id), blob.c.tenant_id.type), blob.c.sha256_hash, blob.c.payload).where(
            blob.c.id.in_(old_blobs))
        await s.execute(insert(blob).from_select(["tenant_id", "sha256_hash", "payload"], copied)
                        .on_conflict_do_nothing())
        new = select(blob.c.id).where(blob.c.tenant_id == target.id,
                                      blob.c.sha256_hash == file.c.sha256_hash).scalar_subquery()
        await s.execute(update(file).where(mine, file.c.blob_id.is_not(None)).values(blob_id=new))
    await s.execute(update(file).where(mine).values(tenant_id=target.id))
    if old_blobs:
        used = select(file.c.blob_id).where(file.c.blob_id.is_not(None))
        await s.execute(delete(blob).where(blob.c.id.in_(old_blobs), blob.c.id.not_in(used)))
    user.tenant_id = target.id
    await s.flush()
    await _own_copies_of_sources(s, user, old, target)


async def _own_copies_of_sources(s: AsyncSession, user: User, old: uuid.UUID, target: Tenant) -> None:
    """The old organisation's learning sources are out of reach now: activities get the learner's own copy."""
    act = LearningActivity.__table__
    used = select(act.c.provider_id).where(act.c.user_id == user.id)
    own = provider_list("user", target.id, user.id)
    for source in list(await s.scalars(provider_list("tenant", old).where(LearningProvider.id.in_(used)))):
        copy = await s.scalar(own.where(func.lower(LearningProvider.name) == source.name.lower()))
        if copy is None:
            copy, _ = await save_provider(s, own, "user", target.id, user.id,
                                          {"name": source.name, "url": source.url}, "")
        await s.execute(update(act).where(act.c.user_id == user.id, act.c.provider_id == source.id)
                        .values(provider_id=copy.id))


def personal_tenant(label: str, currency: str | None = None) -> Tenant:
    extra = {"base_currency": currency} if currency else {}
    return Tenant(slug=f"personal-{uuid.uuid4().hex[:16]}", name=f"{label} workspace"[:200], kind="personal", **extra)


# ---- the invited person ----------------------------------------------------------------------------
def _my_pending(store: WorkspaceStore):
    """Open invites for the caller's own verified email; none for a member of an organisation."""
    user = store.user
    if store.tenant.kind != "personal" or not (user.email and user.email_verified):
        return None
    return select(TenantInvite).where(TenantInvite.email == user.email.strip().lower(),
                                      TenantInvite.used_at.is_(None), TenantInvite.declined_at.is_(None))


async def my_invites(store: WorkspaceStore) -> list[Record]:
    query = _my_pending(store)
    if query is None:
        return []
    rows = await store.s.execute(query.add_columns(Tenant.name).join(Tenant, Tenant.id == TenantInvite.tenant_id)
                                 .order_by(TenantInvite.created_at))
    return [{"id": str(i.id), "organisation": name, "role": i.role} for i, name in rows]


async def _my_invite(store: WorkspaceStore, invite_id: Any) -> TenantInvite:
    query = _my_pending(store)
    row = None if query is None else await store.s.scalar(
        query.where(TenantInvite.id == _uuid(invite_id)).with_for_update())
    if row is None:
        raise NotFound(invite_id)
    return row


def _event(store: WorkspaceStore, tenant_id: uuid.UUID, action: str, target_type: str, target_id: Any,
           after: Record) -> AuditEvent:
    user = store.user
    return AuditEvent(tenant_id=tenant_id, actor_user_id=user.id, actor_label=user.email or str(user.id),
                      action=action, target_type=target_type, target_id=str(target_id), after_state=after)


async def accept_invite(store: WorkspaceStore, invite_id: Any) -> None:
    s, user, personal = store.s, store.user, store.tenant
    invite = await _my_invite(store, invite_id)
    invite.used_at = func.now()
    organisation, role = await s.get(Tenant, invite.tenant_id), invite.role
    await move_user(s, user, organisation)
    user.role, user.cost_center_id = role, None
    s.add(_event(store, organisation.id, "member.join", "member", user.id, {"via": "invite", "role": role}))
    await s.flush()
    if await s.scalar(select(func.count()).select_from(User).where(User.tenant_id == personal.id)) == 0:
        await s.execute(delete(Tenant).where(Tenant.id == personal.id, Tenant.kind == "personal"))


async def decline_invite(store: WorkspaceStore, invite_id: Any) -> None:
    invite = await _my_invite(store, invite_id)
    invite.declined_at = func.now()
    store.s.add(_event(store, invite.tenant_id, "invite.decline", "invite", invite.id, {"email": invite.email}))
    await store.s.flush()


# ---- leaving ---------------------------------------------------------------------------------------
async def move_out(s: AsyncSession, user: User, organisation: Tenant) -> None:
    """Give a member their own personal workspace, with their data, and end their sessions."""
    label = user.display_name or user.email or "My"
    personal = personal_tenant(label, organisation.base_currency)
    s.add(personal)
    await s.flush()
    await s.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    item = DevelopmentItem.__table__
    await s.execute(update(item).where(item.c.user_id == user.id).values(shared=False))  # nobody to share with
    user.role, user.cost_center_id = "learner", None
    await move_user(s, user, personal)
