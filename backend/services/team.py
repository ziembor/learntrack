"""Team, tenant-admin and platform-admin operations (ADR-18).

Every cross-user read goes through `member()`, which only finds users of the caller's own tenant, or through
`_by_member()`, which reads a table for the whole team and filters on that same tenant.
RLS is not on (the project owner skipped it), so this is the isolation boundary: keep these the only ways in.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.domain import development as dev
from backend.domain import team
from backend.domain import workspace as ws
from backend.domain.enums import Currency
from backend.models import (
    AuditEvent,
    CostCenter,
    CpeCycle,
    Credential,
    DevelopmentItem,
    LearningActivity,
    LearningProvider,
    Tenant,
    TenantDomain,
    TenantInvite,
    User,
)
from backend.services.membership import move_out
from backend.services.store import (
    NotFound,
    WorkspaceStore,
    _uuid,
    activity_dict,
    credential_dict,
    cycle_dict,
    development_dict,
    provider_dict,
    provider_list,
    remove_provider,
    save_provider,
)

Record = dict[str, Any]
CURRENCIES = {c.value for c in Currency}


class TeamService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store
        self.s: AsyncSession = store.s
        self.actor: User = store.user
        self.tenant: Tenant = store.tenant

    # ---- audit -----------------------------------------------------------------------
    async def audit(self, action: str, target_type: str = "", target_id: Any = None, before: Any = None,
                    after: Any = None, tenant_id: Any = None) -> None:
        self.s.add(AuditEvent(
            tenant_id=tenant_id or self.tenant.id, actor_user_id=self.actor.id,
            actor_label=self.actor.email or self.actor.dev_login or self.actor.display_name or str(self.actor.id),
            action=action, target_type=target_type, target_id=None if target_id is None else str(target_id),
            before_state=before, after_state=after,
        ))
        await self.s.flush()

    async def list_audit_events(self, limit: int = 200) -> list[Record]:
        rows = await self.s.scalars(select(AuditEvent).where(AuditEvent.tenant_id == self.tenant.id)
                                    .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit))
        return [{"id": str(e.id), "at": e.created_at.isoformat(), "actor": e.actor_label, "action": e.action,
                 "target_type": e.target_type, "target_id": e.target_id, "before": e.before_state,
                 "after": e.after_state} for e in rows]

    # ---- members ----------------------------------------------------------------------
    async def _members(self) -> list[User]:
        return list(await self.s.scalars(select(User).where(User.tenant_id == self.tenant.id)
                                         .order_by(User.display_name, User.id)))

    async def member(self, member_id: Any) -> User:
        """A user of the caller's tenant, or NotFound (404) — never a user of another tenant."""
        uid = _uuid(member_id)  # malformed ids are NotFound too
        user = await self.s.scalar(select(User).where(User.id == uid, User.tenant_id == self.tenant.id))
        if user is None:
            raise NotFound(member_id)
        return user

    def member_store(self, user: User) -> WorkspaceStore:
        return WorkspaceStore(self.s, user, self.tenant, self.store.today)

    async def _cost_centers(self) -> dict[uuid.UUID, CostCenter]:
        rows = await self.s.scalars(select(CostCenter).where(CostCenter.tenant_id == self.tenant.id))
        return {c.id: c for c in rows}

    async def list_members(self) -> list[Record]:
        ccs = await self._cost_centers()
        cycles = await self.s.scalars(select(CpeCycle).where(CpeCycle.tenant_id == self.tenant.id))
        by_user: dict[uuid.UUID, list[Record]] = {}
        for c in cycles:
            by_user.setdefault(c.user_id, []).append(cycle_dict(c))
        return [self._member_dict(u, ccs, by_user.get(u.id, [])) for u in await self._members()]

    @staticmethod
    def _member_dict(u: User, ccs: dict, cycles: list[Record]) -> Record:
        cc = ccs.get(u.cost_center_id)
        return {"id": str(u.id), "display_name": u.display_name or u.email or u.dev_login or "New member",
                "email": u.email or "", "role": u.role, "cost_center_id": str(cc.id) if cc else None,
                "cost_center": cc.code if cc else None, "onboarded": u.onboarded, **team.member_cycles(cycles)}

    async def _member_data(self, cost_center_id: str | None = None) -> list[Record]:
        members = [m for m in await self.list_members()
                   if not cost_center_id or m["cost_center_id"] == cost_center_id]
        ids = [_uuid(m["id"]) for m in members]
        activities = await self._by_member(LearningActivity, activity_dict, ids)
        credentials = await self._by_member(Credential, credential_dict, ids)
        return [{"member": m, "activities": activities.get(m["id"], []), "credentials": credentials.get(m["id"], [])}
                for m in members]

    async def _by_member(self, model: Any, to_dict: Callable[[Any], Record], ids: list[uuid.UUID],
                         *where: Any) -> dict[str, list[Record]]:
        """One query for these members' rows, grouped by member id."""
        rows = await self.s.scalars(select(model).where(model.tenant_id == self.tenant.id, model.user_id.in_(ids),
                                                         *where).order_by(model.id))
        out: dict[str, list[Record]] = {}
        for row in rows:
            out.setdefault(str(row.user_id), []).append(to_dict(row))
        return out

    # ---- manager views -------------------------------------------------------------------
    async def skill_matrix(self, cost_center_id: str | None = None) -> Record:
        return team.skill_matrix(await self._member_data(cost_center_id), self.store.today)

    async def shared_development(self, cost_center_id: str | None = None) -> list[Record]:
        """Only what each member chose to share (ADR-26). Private items are not read from the database at all."""
        members = [m for m in await self.list_members()
                   if not cost_center_id or m["cost_center_id"] == cost_center_id]
        items = await self._by_member(DevelopmentItem, development_dict, [_uuid(m["id"]) for m in members],
                                      DevelopmentItem.shared.is_(True))
        return dev.team_view({"member": m, "items": items.get(m["id"], [])} for m in members)

    async def budget(self, year: int) -> list[Record]:
        fx = await self.store.fx_info()
        ccs = [{"id": str(c.id), "code": c.code, "name": c.name, "annual_budget": c.annual_budget,
                "currency": c.currency} for c in sorted((await self._cost_centers()).values(), key=lambda c: c.code)]
        return team.budget_summary(ccs, await self._member_data(), self.tenant.base_currency, fx["rates"], year)

    async def audit_bundle(self, member_id: Any, credential: str, start: date | None = None) -> Record:
        """What a Manager / Auditor needs to build one member's CPE audit package. Logged."""
        user = await self.member(member_id)
        ms = self.member_store(user)
        cycles = await ms.list_cycles()
        cycle = ws.pick_cycle(cycles, credential, start, self.store.today)
        if cycle is None:
            raise NotFound(credential)
        entries = ws.entries_for_cycle(await ms.list_cpe_entries(), cycles, cycle)
        ids = {e["id"] for e in entries}
        evidence = [f for f in await ms.list_evidence() if f["entry_id"] in ids]
        await self.audit("audit.export", "member", user.id,
                         after={"credential": credential, "cycle_start": cycle["start"], "claims": len(entries), "files": len(evidence)})
        return {"member": self._member_dict(user, await self._cost_centers(), cycles),
                "cycle": cycle, "entries": entries, "evidence": evidence}

    async def member_evidence(self, member_id: Any, evidence_id: str) -> tuple[Record, bytes | None]:
        user = await self.member(member_id)
        meta, payload = await self.member_store(user).evidence_payload(evidence_id)
        if payload is not None:
            await self.audit("audit.evidence", "member", user.id,
                             after={"evidence": meta["id"], "filename": meta["filename"]})
        return meta, payload

    # ---- tenant admin ------------------------------------------------------------------------
    async def update_member(self, member_id: Any, fields: Record) -> Record:
        user = await self.member(member_id)
        if "role" in fields and fields["role"] != user.role:
            if fields["role"] not in team.ROLES:
                raise ValueError(f"Unknown role {fields['role']!r}.")
            team.check_last_admin([{"id": str(u.id), "role": u.role} for u in await self._members()],
                                  str(user.id), fields["role"])
        if "cost_center_id" in fields and fields["cost_center_id"] is not None:
            if _uuid(fields["cost_center_id"]) not in await self._cost_centers():
                raise NotFound(fields["cost_center_id"])
        sets = {k: fields[k] for k in ("role", "cost_center_id") if k in fields}
        if sets:
            row = (await self.s.execute(text(
                "UPDATE users SET role = COALESCE(:role, role), "
                "cost_center_id = CASE WHEN :set_cc THEN CAST(:cc AS uuid) ELSE cost_center_id END "
                "WHERE id = :id RETURNING to_jsonb(OLD) AS before_state, to_jsonb(NEW) AS after_state"
            ), {"role": sets.get("role"), "set_cc": "cost_center_id" in sets,
                "cc": sets.get("cost_center_id"), "id": user.id})).mappings().one()
            keep = ("role", "cost_center_id")
            await self.audit("member.update", "member", user.id,
                             before={k: row["before_state"][k] for k in keep},
                             after={k: row["after_state"][k] for k in keep})
            await self.s.refresh(user)
        return self._member_dict(user, await self._cost_centers(), [])

    async def remove_member(self, member_id: Any) -> None:
        """Take someone out of the organisation. Their learning data leaves with them (ADR-28)."""
        user = await self.member(member_id)
        if user.id == self.actor.id:
            raise ValueError("You cannot remove yourself. Ask another Tenant Admin.")
        await self.audit("member.remove", "member", user.id,
                         before={"name": user.display_name, "email": user.email, "role": user.role})
        if user.email:  # the used invite must not block a new one
            await self.s.execute(delete(TenantInvite).where(TenantInvite.tenant_id == self.tenant.id,
                                                            TenantInvite.email == user.email.strip().lower()))
        await move_out(self.s, user, self.tenant)

    async def list_cost_centers(self) -> list[Record]:
        return [{"id": str(c.id), "code": c.code, "name": c.name, "annual_budget": float(c.annual_budget),
                 "currency": c.currency} for c in sorted((await self._cost_centers()).values(), key=lambda c: c.code)]

    async def save_cost_center(self, rec: Record) -> Record:
        if rec.get("currency") not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        code = (rec.get("code") or "").strip().upper()
        if not code or not (rec.get("name") or "").strip():
            raise ValueError("A cost center needs a code and a name.")
        values = {"code": code, "name": rec["name"].strip(), "annual_budget": Decimal(str(rec.get("annual_budget") or 0)),
                  "currency": rec["currency"]}
        if values["annual_budget"] < 0:
            raise ValueError("The budget cannot be negative.")
        if rec.get("id"):
            cc = (await self._cost_centers()).get(_uuid(rec["id"]))
            if cc is None:
                raise NotFound(rec["id"])
            before = {"code": cc.code, "name": cc.name, "annual_budget": float(cc.annual_budget), "currency": cc.currency}
            for k, v in values.items():
                setattr(cc, k, v)
            action = "cost_center.update"
        else:
            cc = CostCenter(tenant_id=self.tenant.id, **values)
            self.s.add(cc)
            before, action = None, "cost_center.create"
        await self._flush_unique("A cost center with this code already exists.")
        await self.audit(action, "cost_center", cc.id, before=before,
                         after={"code": cc.code, "name": cc.name, "annual_budget": float(cc.annual_budget),
                                "currency": cc.currency})
        return {"id": str(cc.id), **{k: (float(v) if isinstance(v, Decimal) else v) for k, v in values.items()}}

    async def delete_cost_center(self, cc_id: Any) -> None:
        cc = (await self._cost_centers()).get(_uuid(cc_id))
        if cc is None:
            raise NotFound(cc_id)
        await self.s.delete(cc)  # members fall back to "Unassigned" (ON DELETE SET NULL)
        await self.s.flush()
        await self.audit("cost_center.delete", "cost_center", cc_id, before={"code": cc.code, "name": cc.name})

    # ---- learning sources (ADR-20) ---------------------------------------------------------
    async def list_tenant_providers(self) -> list[Record]:
        rows = await self.s.scalars(provider_list("tenant", self.tenant.id).order_by(func.lower(LearningProvider.name)))
        return [provider_dict(p) for p in rows]

    async def save_tenant_provider(self, rec: Record) -> Record:
        row, before = await save_provider(self.s, provider_list("tenant", self.tenant.id), "tenant",
                                          self.tenant.id, None, rec,
                                          "A learning source with this name already exists in your organisation.")
        await self.s.flush()
        after = {"name": row.name, "url": row.url, "archived": row.archived}
        await self.audit("learning_source.update" if before else "learning_source.create", "learning_source",
                         row.id, before=before, after=after)
        return provider_dict(row)

    async def remove_tenant_provider(self, provider_id: Any) -> str:
        query = provider_list("tenant", self.tenant.id)
        row = await self.s.scalar(query.where(LearningProvider.id == _uuid(provider_id)))
        if row is None:
            raise NotFound(provider_id)
        before = {"name": row.name, "url": row.url, "archived": row.archived}
        outcome = await remove_provider(self.s, query, provider_id)
        await self.audit("learning_source.archive" if outcome == "archived" else "learning_source.delete",
                         "learning_source", provider_id, before=before)
        return outcome

    # The platform list is not audited yet: where platform changes are filed is an open question (ADR-20).
    async def list_platform_providers(self) -> list[Record]:
        rows = await self.s.scalars(provider_list("platform").order_by(func.lower(LearningProvider.name)))
        return [provider_dict(p) for p in rows]

    async def save_platform_provider(self, rec: Record) -> Record:
        row, _before = await save_provider(self.s, provider_list("platform"), "platform", None, None, rec,
                                           "A learning source with this name is already on the platform list.")
        await self.s.flush()
        return provider_dict(row)

    async def remove_platform_provider(self, provider_id: Any) -> str:
        return await remove_provider(self.s, provider_list("platform"), provider_id)

    async def list_domains(self) -> list[Record]:
        rows = await self.s.scalars(select(TenantDomain).where(TenantDomain.tenant_id == self.tenant.id)
                                    .order_by(TenantDomain.domain))
        return [self._domain_dict(d) for d in rows]

    @staticmethod
    def _domain_dict(d: TenantDomain) -> Record:
        return {"id": str(d.id), "domain": d.domain, "issuer": d.issuer, "approved": d.approved_at is not None}

    async def add_domain(self, domain: str, issuer: str, approved: bool = False) -> Record:
        """Claim a domain. It joins nobody until a Platform Admin approves it (ADR-24)."""
        domain = (domain or "").strip().lower().lstrip("@")
        issuer = (issuer or "").strip().rstrip("/")
        if "." not in domain or " " in domain or not issuer.startswith(("https://", "http://")):
            raise ValueError("Enter a domain like example.com and the sign-in provider's issuer URL.")
        if await self.s.scalar(select(TenantDomain.id).where(
                TenantDomain.domain == domain, TenantDomain.issuer == issuer, TenantDomain.approved_at.is_not(None))):
            raise ValueError(team.DOMAIN_TAKEN)
        d = TenantDomain(tenant_id=self.tenant.id, domain=domain, issuer=issuer,
                         approved_at=datetime.now(timezone.utc) if approved else None)
        self.s.add(d)
        await self._flush_unique(team.DOMAIN_TAKEN)
        await self.audit("domain.add", "domain", d.id, after={"domain": domain, "issuer": issuer, "approved": approved})
        return self._domain_dict(d)

    async def delete_domain(self, domain_id: Any) -> None:
        d = await self.s.scalar(select(TenantDomain).where(TenantDomain.id == _uuid(domain_id),
                                                           TenantDomain.tenant_id == self.tenant.id))
        if d is None:
            raise NotFound(domain_id)
        await self.s.delete(d)
        await self.s.flush()
        await self.audit("domain.remove", "domain", domain_id, before={"domain": d.domain, "issuer": d.issuer})

    async def list_invites(self) -> list[Record]:
        rows = await self.s.scalars(select(TenantInvite).where(TenantInvite.tenant_id == self.tenant.id)
                                    .order_by(TenantInvite.created_at.desc()))
        return [{"id": str(i.id), "email": i.email, "role": i.role, "used": i.used_at is not None,
                 "declined": i.declined_at is not None} for i in rows]

    async def add_invite(self, email: str, role: str, tenant: Tenant | None = None) -> Record:
        email = (email or "").strip().lower()
        if not team.is_email(email) or role not in team.ROLES:
            raise ValueError("Enter an email address and a role.")
        tenant = tenant or self.tenant
        inv = TenantInvite(tenant_id=tenant.id, email=email, role=role)
        self.s.add(inv)
        await self._flush_unique("This person is already invited.")
        await self.audit("invite.add", "invite", inv.id, after={"email": email, "role": role}, tenant_id=tenant.id)
        return {"id": str(inv.id), "email": email, "role": role, "used": False, "declined": False}

    async def delete_invite(self, invite_id: Any) -> None:
        inv = await self.s.scalar(select(TenantInvite).where(TenantInvite.id == _uuid(invite_id),
                                                             TenantInvite.tenant_id == self.tenant.id))
        if inv is None:
            raise NotFound(invite_id)
        await self.s.delete(inv)
        await self.s.flush()
        await self.audit("invite.remove", "invite", invite_id, before={"email": inv.email, "role": inv.role})

    async def set_currency(self, currency: str) -> Record:
        if currency not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        before = self.tenant.base_currency
        if currency != before:
            self.tenant.base_currency = currency
            await self.s.flush()
            await self.audit("tenant.currency", "tenant", self.tenant.id, before={"base_currency": before},
                             after={"base_currency": currency})
        return {"base_currency": currency}

    # ---- platform admin ------------------------------------------------------------------------
    async def list_domain_claims(self) -> list[Record]:
        rows = await self.s.execute(select(TenantDomain, Tenant.name).join(Tenant, Tenant.id == TenantDomain.tenant_id)
                                    .order_by(TenantDomain.approved_at.is_not(None), TenantDomain.domain, Tenant.name))
        return [self._domain_dict(d) | {"tenant": name} for d, name in rows]

    async def _domain_claim(self, domain_id: Any) -> TenantDomain:
        d = await self.s.scalar(select(TenantDomain).where(TenantDomain.id == _uuid(domain_id)))
        if d is None:
            raise NotFound(domain_id)
        return d

    async def approve_domain(self, domain_id: Any) -> None:
        d = await self._domain_claim(domain_id)
        if d.approved_at is not None:
            return
        d.approved_at = datetime.now(timezone.utc)
        await self._flush_unique(team.DOMAIN_TAKEN)
        await self.audit("domain.approve", "domain", d.id, after={"domain": d.domain, "issuer": d.issuer},
                         tenant_id=d.tenant_id)  # in the log of the organisation it concerns

    async def reject_domain(self, domain_id: Any) -> None:
        """Refuse a pending claim, or withdraw an approved one. People who joined stay members."""
        d = await self._domain_claim(domain_id)
        before = {"domain": d.domain, "issuer": d.issuer, "approved": d.approved_at is not None}
        tenant_id = d.tenant_id
        await self.s.delete(d)
        await self.s.flush()
        await self.audit("domain.reject", "domain", domain_id, before=before, tenant_id=tenant_id)

    async def list_tenants(self) -> list[Record]:
        counts = dict((await self.s.execute(select(User.tenant_id, func.count()).group_by(User.tenant_id))).all())
        rows = await self.s.scalars(select(Tenant).order_by(Tenant.kind, Tenant.name))
        return [{"id": str(t.id), "slug": t.slug, "name": t.name, "kind": t.kind, "base_currency": t.base_currency,
                 "members": counts.get(t.id, 0), "created_at": t.created_at.isoformat()} for t in rows]

    async def create_tenant(self, rec: Record) -> Record:
        name, slug = (rec.get("name") or "").strip(), (rec.get("slug") or "").strip().lower()
        if not name or not slug.replace("-", "").isalnum():
            raise ValueError("A tenant needs a name and a short id (letters, digits and dashes).")
        if rec.get("base_currency") not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        t = Tenant(slug=slug, name=name, kind="corporate", base_currency=rec["base_currency"])
        self.s.add(t)
        await self._flush_unique("A tenant with this id already exists.")
        await self.audit("tenant.create", "tenant", t.id, after={"slug": slug, "name": name,
                                                                 "base_currency": t.base_currency}, tenant_id=t.id)
        scoped = TeamService(WorkspaceStore(self.s, self.actor, t, self.store.today))
        if rec.get("domain"):
            await scoped.add_domain(rec["domain"], rec.get("issuer") or "", approved=True)
        if rec.get("admin_email"):
            await scoped.add_invite(rec["admin_email"], "tenant_admin")
        return {"id": str(t.id), "slug": slug, "name": name, "kind": "corporate", "base_currency": t.base_currency,
                "members": 0, "created_at": None}

    async def _flush_unique(self, message: str) -> None:
        from sqlalchemy.exc import IntegrityError

        try:
            async with self.s.begin_nested():
                await self.s.flush()
        except IntegrityError as exc:
            raise ValueError(message) from exc
