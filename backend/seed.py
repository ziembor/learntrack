"""Load demo personas and FX rates into the database.

    uv run python -m backend.seed            # create missing demo users
    uv run python -m backend.seed --reset    # wipe and re-create them
"""

from __future__ import annotations

import argparse
import asyncio
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend import fixtures
from backend.db import engine_for, make_sessionmaker
from backend.domain import workspace as ws
from backend.domain.providers import clean_provider
from backend.models import (
    CostCenter,
    CpeEntry,
    EvidenceFile,
    FxRate,
    LearningProvider,
    PassedExam,
    Tenant,
    TenantDomain,
    User,
)
from backend.services.store import WorkspaceStore
from backend.settings import get_settings, today


async def seed_fx(session: AsyncSession) -> None:
    fx = fixtures.fx_rates()
    as_of = ws.to_date(fx["as_of"])
    for ccy, rate in fx["rates"].items():
        stmt = insert(FxRate).values(as_of=as_of, currency=ccy, per_eur=Decimal(rate), source=fx["source"])
        await session.execute(stmt.on_conflict_do_update(
            index_elements=[FxRate.as_of, FxRate.currency], set_={"per_eur": stmt.excluded.per_eur}
        ))


async def ensure_tenant_providers(session: AsyncSession, tenant: Tenant, entries: list[dict]) -> None:
    """The organisation's learning sources from the fixture (ADR-20). Adds missing codes only."""
    existing = set(await session.scalars(select(LearningProvider.code).where(
        LearningProvider.scope == "tenant", LearningProvider.tenant_id == tenant.id)))
    for e in entries:
        if e["code"] not in existing:
            name, url = clean_provider(e["name"], e["url"])
            session.add(LearningProvider(scope="tenant", tenant_id=tenant.id, code=e["code"], name=name, url=url))
    await session.flush()


async def get_or_create_corporate_tenant(session: AsyncSession, slug: str) -> Tenant:
    """A demo corporate tenant with its cost centers and domain mappings (ADR-18)."""
    data = fixtures.tenant(slug)
    # The demo domains join through whichever provider this deployment uses (the fixture names the
    # dev mock provider; the container stack's mock lives at another URL). Domain joins check the issuer.
    issuer = get_settings().oidc_issuer_url
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is not None:
        if issuer:
            for d in data["domains"]:
                row = await session.scalar(select(TenantDomain).where(
                    TenantDomain.tenant_id == tenant.id, TenantDomain.domain == d["domain"]))
                if row is not None:
                    row.issuer = issuer
        await ensure_tenant_providers(session, tenant, data.get("providers", []))
        return tenant
    tenant = Tenant(slug=slug, name=data["name"], kind="corporate", base_currency=data["base_currency"])
    session.add(tenant)
    await session.flush()
    for cc in data["cost_centers"]:
        session.add(CostCenter(tenant_id=tenant.id, code=cc["code"], name=cc["name"],
                               annual_budget=Decimal(str(cc["annual_budget"])), currency=cc["currency"]))
    for d in data["domains"]:
        session.add(TenantDomain(tenant_id=tenant.id, domain=d["domain"], issuer=issuer or d["issuer"],
                                 approved_at=func.now()))
    await session.flush()
    await ensure_tenant_providers(session, tenant, data.get("providers", []))
    return tenant


async def get_or_create_user(session: AsyncSession, persona_id: str) -> tuple[User, Tenant, bool]:
    user = await session.scalar(select(User).where(User.dev_login == persona_id))
    profile = fixtures.persona(persona_id)["profile"]
    if user is not None:
        tenant = await session.get(Tenant, user.tenant_id)
        if profile.get("tenant") and tenant.slug != profile["tenant"]:
            # A demo user seeded before it belonged to a company: move it (its rows are reloaded by reset).
            await WorkspaceStore(session, user, tenant, today()).wipe()
            tenant = await get_or_create_corporate_tenant(session, profile["tenant"])
            user.tenant_id = tenant.id
            await session.flush()
            return user, tenant, True
        return user, tenant, False
    if profile.get("tenant"):
        tenant = await get_or_create_corporate_tenant(session, profile["tenant"])
    else:
        tenant = Tenant(slug=f"personal-{persona_id}", name=f"{persona_id.title()}'s workspace", kind="personal",
                        base_currency=profile["base_currency"])
        session.add(tenant)
        await session.flush()
    user = User(tenant_id=tenant.id, dev_login=persona_id)
    session.add(user)
    await session.flush()
    return user, tenant, True


async def load_persona(session: AsyncSession, user: User, tenant: Tenant) -> None:
    """(Re)fill a demo user's workspace from its fixture file."""
    data = fixtures.persona(user.dev_login)
    store = WorkspaceStore(session, user, tenant, today())
    await store.wipe()
    p = data["profile"]
    user.display_name, user.headline = p["display_name"], p["headline"]
    user.bodies, user.onboarded = list(p["bodies"]), p["onboarded"]
    if tenant.kind == "corporate":
        # Team membership comes from the fixture; the tenant's own settings are left alone.
        user.role = p.get("role", "learner")
        code = p.get("cost_center")
        user.cost_center_id = code and await session.scalar(
            select(CostCenter.id).where(CostCenter.tenant_id == tenant.id, CostCenter.code == code))
    else:
        tenant.base_currency = p["base_currency"]

    for e in data.get("providers", []):  # the learner's own sources (ADR-20)
        await store.save_own_provider(e)
    activity_ids = {}
    for a in data["activities"]:
        activity = {k: v for k, v in a.items() if k != "id"}
        code = activity.pop("provider", None)  # a source code from the fixture, resolved to its id
        if code:
            activity["provider_id"] = await store.provider_id_for_code(code)
            if activity["provider_id"] is None:
                raise ValueError(f"Fixture {user.dev_login}: no learning source with code {code!r}")
        saved = await store.upsert_activity(activity)
        activity_ids[a["id"]] = saved["id"]
    for d in data.get("development", []):
        links = {k: [activity_ids[i] for i in d.get(k, [])] for k in ("activity_ids", "rated_ids")}
        await store.upsert_development({k: v for k, v in d.items() if k != "id"} | links, fixture=True)
    for c in data["credentials"]:
        await store.add_credential({k: v for k, v in c.items() if k != "id"})
    for code in data["passed_exams"]:
        session.add(PassedExam(tenant_id=tenant.id, user_id=user.id, exam_code=code))
    for cyc in data["cycles"]:
        await store.add_cycle(cyc)
    entry_ids = {}
    for e in data["cpe_entries"]:
        # Seeded history is inserted as-is (not re-validated) so fixtures can hold any past state.
        row = CpeEntry(
            tenant_id=tenant.id, user_id=user.id, credential=e["credential"], title=e["title"],
            category=e["category"], cpe_group=e["group"], credits=Decimal(str(e["credits"])),
            activity_date=ws.to_date(e["activity_date"]), exam_code=e.get("exam_code"),
            summary=e.get("summary") or "", activity_id=activity_ids.get(e.get("activity_id")),
        )
        session.add(row)
        await session.flush()
        entry_ids[e["id"]] = row.id
    for f in data["evidence"]:
        # Demo files have metadata only (no bytes), like a vault entry whose payload was not migrated.
        session.add(EvidenceFile(
            tenant_id=tenant.id, entry_id=entry_ids[f["entry_id"]], blob_id=None, filename=f["filename"],
            mime=f["mime"], size_bytes=f["size"], sha256_hash=f["sha256"], uploaded_at=ws.to_date(f["uploaded_at"]),
        ))
    await session.flush()


async def seed(session: AsyncSession, reset: bool = False) -> list[str]:
    await seed_fx(session)
    for slug in fixtures.tenant_slugs():
        await get_or_create_corporate_tenant(session, slug)   # also re-pins demo domains to the issuer
    created = []
    for pid in fixtures.persona_ids():
        user, tenant, is_new = await get_or_create_user(session, pid)
        if is_new or reset:
            await load_persona(session, user, tenant)
            created.append(pid)
    return created


async def main(reset: bool) -> None:
    engine = engine_for(get_settings())
    async with make_sessionmaker(engine)() as session, session.begin():
        created = await seed(session, reset)
    await engine.dispose()
    print(f"Seeded: {', '.join(created) or 'nothing new (use --reset to reload)'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="wipe and reload the demo users")
    asyncio.run(main(parser.parse_args().reset))
