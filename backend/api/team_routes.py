"""/api/v1/team, /api/v1/admin and /api/v1/platform routes (ADR-18).

Every route depends on `require(min_role)`; there is no other way to reach TeamService.
No `from __future__ import annotations`: FastAPI must see the real Annotated dependency types.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import Response
from pydantic import Field

from backend.api.downloads import attachment_headers
from backend.api.schemas import ProviderIn, ProviderPatch, _In
from backend.domain import team
from backend.services.store import WorkspaceStore
from backend.services.team import TeamService

API = "/api/v1"


class MemberPatch(_In):
    role: str | None = None
    cost_center_id: str | None = None
    clear_cost_center: bool = False


class CostCenterIn(_In):
    id: str | None = None
    code: str = Field(max_length=32)
    name: str = Field(max_length=200)
    annual_budget: float = Field(ge=0, lt=1e10)
    currency: str


class DomainIn(_In):
    domain: str = Field(max_length=253)
    issuer: str = Field(max_length=500)


class InviteIn(_In):
    email: str = Field(max_length=320)
    role: str


class CurrencyIn(_In):
    base_currency: str


class TenantIn(_In):
    name: str = Field(max_length=200)
    slug: str = Field(max_length=64)
    base_currency: str
    domain: str | None = None
    issuer: str | None = None
    admin_email: str | None = None


def add_team_routes(app: FastAPI, store_dep: Any) -> None:
    Store = Annotated[WorkspaceStore, Depends(store_dep)]

    def require(minimum: str):
        async def dep(store: Store) -> TeamService:
            if store.tenant.kind != "corporate":
                raise HTTPException(404, "Team features are for organisation workspaces.")
            if not team.has_role(store.role, minimum):
                raise HTTPException(403, f"This needs the {team.ROLE_LABELS[minimum]} role.")
            return TeamService(store)
        return dep

    async def platform(store: Store) -> TeamService:
        if not store.platform_admin:
            raise HTTPException(403, "This needs the Platform Admin role.")
        return TeamService(store)

    Manager = Annotated[TeamService, Depends(require("manager"))]
    Admin = Annotated[TeamService, Depends(require("tenant_admin"))]
    Platform = Annotated[TeamService, Depends(platform)]
    r = APIRouter(prefix=API)

    # ---- manager / auditor --------------------------------------------------------------
    @r.get("/team/members")
    async def members(svc: Manager) -> list[dict[str, Any]]:
        return await svc.list_members()

    @r.get("/team/skills")
    async def skills(svc: Manager, cost_center_id: str | None = Query(None)) -> dict[str, Any]:
        return await svc.skill_matrix(cost_center_id)

    @r.get("/team/development")
    async def shared_development(svc: Manager, cost_center_id: str | None = Query(None)) -> list[dict[str, Any]]:
        return await svc.shared_development(cost_center_id)

    @r.get("/team/budget")
    async def budget(svc: Manager, year: int | None = Query(None)) -> list[dict[str, Any]]:
        return await svc.budget(year or svc.store.today.year)

    @r.get("/team/members/{member_id}/audit")
    async def audit_bundle(member_id: str, svc: Manager, credential: str = Query(...),
                           start: date | None = Query(None)) -> dict[str, Any]:
        return await svc.audit_bundle(member_id, credential, start)

    @r.get("/team/members/{member_id}/evidence/{evidence_id}/content")
    async def member_evidence(member_id: str, evidence_id: str, svc: Manager) -> Response:
        meta, payload = await svc.member_evidence(member_id, evidence_id)
        if payload is None:
            raise HTTPException(404, "This demo file has no stored content.")
        return Response(payload, media_type=meta["mime"], headers=attachment_headers(meta["filename"]))

    # ---- tenant admin ------------------------------------------------------------------------
    @r.patch("/admin/members/{member_id}")
    async def update_member(member_id: str, body: MemberPatch, svc: Admin) -> dict[str, Any]:
        fields = body.model_dump(exclude_unset=True, exclude={"clear_cost_center"})
        if body.clear_cost_center:
            fields["cost_center_id"] = None
        return await svc.update_member(member_id, fields)

    @r.delete("/admin/members/{member_id}", status_code=204)
    async def remove_member(member_id: str, svc: Admin) -> None:
        await svc.remove_member(member_id)

    @r.get("/admin/cost-centers")
    async def cost_centers(svc: Manager) -> list[dict[str, Any]]:  # managers see them in budget filters
        return await svc.list_cost_centers()

    @r.post("/admin/cost-centers")
    async def save_cost_center(body: CostCenterIn, svc: Admin) -> dict[str, Any]:
        return await svc.save_cost_center(body.model_dump())

    @r.delete("/admin/cost-centers/{cc_id}", status_code=204)
    async def delete_cost_center(cc_id: str, svc: Admin) -> None:
        await svc.delete_cost_center(cc_id)

    @r.get("/admin/providers")
    async def tenant_providers(svc: Admin) -> list[dict[str, Any]]:
        return await svc.list_tenant_providers()

    @r.post("/admin/providers", status_code=201)
    async def create_tenant_provider(body: ProviderIn, svc: Admin) -> dict[str, Any]:
        return await svc.save_tenant_provider(body.model_dump())

    @r.patch("/admin/providers/{provider_id}")
    async def update_tenant_provider(provider_id: str, body: ProviderPatch, svc: Admin) -> dict[str, Any]:
        return await svc.save_tenant_provider(body.model_dump(exclude_unset=True) | {"id": provider_id})

    @r.delete("/admin/providers/{provider_id}")
    async def delete_tenant_provider(provider_id: str, svc: Admin) -> dict[str, str]:
        return {"outcome": await svc.remove_tenant_provider(provider_id)}

    @r.get("/admin/domains")
    async def domains(svc: Admin) -> list[dict[str, Any]]:
        return await svc.list_domains()

    @r.post("/admin/domains", status_code=201)
    async def add_domain(body: DomainIn, svc: Admin) -> dict[str, Any]:
        return await svc.add_domain(body.domain, body.issuer)

    @r.delete("/admin/domains/{domain_id}", status_code=204)
    async def delete_domain(domain_id: str, svc: Admin) -> None:
        await svc.delete_domain(domain_id)

    @r.get("/admin/invites")
    async def invites(svc: Admin) -> list[dict[str, Any]]:
        return await svc.list_invites()

    @r.post("/admin/invites", status_code=201)
    async def add_invite(body: InviteIn, svc: Admin) -> dict[str, Any]:
        return await svc.add_invite(body.email, body.role)

    @r.delete("/admin/invites/{invite_id}", status_code=204)
    async def delete_invite(invite_id: str, svc: Admin) -> None:
        await svc.delete_invite(invite_id)

    @r.put("/admin/currency")
    async def set_currency(body: CurrencyIn, svc: Admin) -> dict[str, Any]:
        return await svc.set_currency(body.base_currency)

    @r.get("/admin/audit-events")
    async def audit_events(svc: Admin, limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
        return await svc.list_audit_events(limit)

    # ---- platform admin ---------------------------------------------------------------------------
    @r.get("/platform/providers")
    async def platform_providers(svc: Platform) -> list[dict[str, Any]]:
        return await svc.list_platform_providers()

    @r.post("/platform/providers", status_code=201)
    async def create_platform_provider(body: ProviderIn, svc: Platform) -> dict[str, Any]:
        return await svc.save_platform_provider(body.model_dump())

    @r.patch("/platform/providers/{provider_id}")
    async def update_platform_provider(provider_id: str, body: ProviderPatch, svc: Platform) -> dict[str, Any]:
        return await svc.save_platform_provider(body.model_dump(exclude_unset=True) | {"id": provider_id})

    @r.delete("/platform/providers/{provider_id}")
    async def delete_platform_provider(provider_id: str, svc: Platform) -> dict[str, str]:
        return {"outcome": await svc.remove_platform_provider(provider_id)}

    @r.get("/platform/domains")
    async def domain_claims(svc: Platform) -> list[dict[str, Any]]:
        return await svc.list_domain_claims()

    @r.post("/platform/domains/{domain_id}/approve", status_code=204)
    async def approve_domain(domain_id: str, svc: Platform) -> None:
        await svc.approve_domain(domain_id)

    @r.delete("/platform/domains/{domain_id}", status_code=204)
    async def reject_domain(domain_id: str, svc: Platform) -> None:
        await svc.reject_domain(domain_id)

    @r.get("/platform/tenants")
    async def tenants(svc: Platform) -> list[dict[str, Any]]:
        return await svc.list_tenants()

    @r.post("/platform/tenants", status_code=201)
    async def create_tenant(body: TenantIn, svc: Platform) -> dict[str, Any]:
        return await svc.create_tenant(body.model_dump())

    app.include_router(r)

