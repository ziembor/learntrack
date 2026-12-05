"""Learning providers schema (ADR-20, migration 0006). Schema tests roll everything back."""

from __future__ import annotations

import asyncio
import importlib

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app_ui.data.api_repo import ApiRepository
from backend.domain.providers import PLATFORM_PROVIDERS
from tests.conftest import TEST_DB_URL, TODAY

INSERT = ("INSERT INTO learning_providers (scope, tenant_id, user_id, code, name, url) "
          "VALUES (:scope, :tenant, :user, :code, :name, :url) RETURNING id")


def test_migration_copy_matches_the_domain_list():
    # When the list changes, point this at the newer migration; never edit 0006.
    migration = importlib.import_module("backend.migrations.versions.0006_learning_providers")
    assert migration.PLATFORM_PROVIDERS == PLATFORM_PROVIDERS


def run(check):
    """Run `check(conn)` in a transaction that is always rolled back."""

    async def main():
        engine = create_async_engine(TEST_DB_URL)
        try:
            async with engine.connect() as conn:
                tx = await conn.begin()
                try:
                    await check(conn)
                finally:
                    await tx.rollback()
        finally:
            await engine.dispose()

    asyncio.run(main())


async def refused(conn, sql, **params):
    with pytest.raises(IntegrityError):
        async with conn.begin_nested():
            await conn.execute(text(sql), params)


async def add(conn, **values):
    row = {"scope": "platform", "tenant": None, "user": None, "code": "x", "name": "X", "url": "https://x.example"}
    return await conn.scalar(text(INSERT), row | values)


async def owner(conn):
    """A throw-away tenant with one user."""
    tenant = await conn.scalar(text("INSERT INTO tenants (slug, name) VALUES ('adr20', 'ADR-20') RETURNING id"))
    user = await conn.scalar(text("INSERT INTO users (tenant_id) VALUES (:t) RETURNING id"), {"t": tenant})
    return tenant, user


def test_platform_list_is_inserted_by_the_migration(api_client):
    async def check(conn):
        rows = await conn.execute(text("SELECT code, name, url FROM learning_providers WHERE scope = 'platform'"))
        assert set(PLATFORM_PROVIDERS) <= {tuple(r) for r in rows}

    run(check)


def test_scope_must_match_owner(api_client):
    async def check(conn):
        tenant, user = await owner(conn)
        for scope, t, u in [("platform", tenant, None), ("tenant", None, None), ("tenant", tenant, user),
                            ("user", tenant, None), ("user", None, user), ("other", None, None)]:
            await refused(conn, INSERT, scope=scope, tenant=t, user=u, code="x", name="X", url="https://x.example")

    run(check)


def test_codes_and_names_are_unique_within_one_list_only(api_client):
    async def check(conn):
        tenant, user = await owner(conn)
        lists = [{}, {"scope": "tenant", "tenant": tenant}, {"scope": "user", "tenant": tenant, "user": user}]
        for where in lists:
            await add(conn, **where)  # the same code and name are fine in each list
        for where in lists:
            row = {"scope": "platform", "tenant": None, "user": None, "url": "https://x.example"} | where
            await refused(conn, INSERT, **row, code="x", name="Other")
            await refused(conn, INSERT, **row, code="other", name="x")  # names ignore case

    run(check)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x.example", "https://", "https:///path",
                                 "https://x.example/a b", "x.example"])
def test_only_web_links_are_stored(api_client, url):
    async def check(conn):
        await refused(conn, INSERT, scope="platform", tenant=None, user=None, code="x", name="X", url=url)

    run(check)


@pytest.mark.parametrize("delete", ["users", "tenants"])
def test_provider_in_use_is_kept_but_its_owner_can_be_deleted(api_client, delete):
    async def check(conn):
        tenant, user = await owner(conn)
        own = await add(conn, scope="user", tenant=tenant, user=user)
        shared = await add(conn, scope="tenant", tenant=tenant)
        for provider in (own, shared):
            await conn.execute(text(
                "INSERT INTO learning_activities (tenant_id, user_id, code, title, activity_type, provider_id) "
                "VALUES (:t, :u, 'c', 't', 'course', :p)"), {"t": tenant, "u": user, "p": provider})
            await refused(conn, "DELETE FROM learning_providers WHERE id = :id", id=provider)
        await conn.execute(text(f"DELETE FROM {delete} WHERE id = :id"), {"id": user if delete == "users" else tenant})
        left = await conn.scalar(text("SELECT count(*) FROM learning_providers WHERE id = :id"), {"id": own})
        assert left == 0

    run(check)


@pytest.fixture
def foreign_and_archived(api_client):
    """Committed rows the API can see: another organisation's source, and an archived platform one."""
    ids: dict[str, str] = {}

    async def execute(work):
        engine = create_async_engine(TEST_DB_URL)
        try:
            async with engine.begin() as conn:
                await work(conn)
        finally:
            await engine.dispose()

    async def create(conn):
        kestrel = await conn.scalar(text("SELECT id FROM tenants WHERE slug = 'kestrel'"))
        ids["foreign"] = str(await add(conn, scope="tenant", tenant=kestrel, code="t-isolation", name="Kestrel only"))
        ids["archived"] = str(await add(conn, code="t-archived", name="Retired source"))
        await conn.execute(text("UPDATE learning_providers SET archived = true WHERE id = :id"),
                           {"id": ids["archived"]})

    async def remove(conn):
        for provider in ids.values():
            await conn.execute(text("UPDATE learning_activities SET provider_id = NULL WHERE provider_id = :id"),
                               {"id": provider})
            await conn.execute(text("DELETE FROM learning_providers WHERE id = :id"), {"id": provider})

    asyncio.run(execute(create))
    yield ids | {"attach": lambda activity, provider: asyncio.run(execute(lambda conn: conn.execute(
        text("UPDATE learning_activities SET provider_id = :p WHERE id = :a"), {"p": provider, "a": activity})))}
    asyncio.run(execute(remove))


def test_api_hides_other_organisations_and_refuses_archived(api_client, foreign_and_archived):
    foreign, archived = foreign_and_archived["foreign"], foreign_and_archived["archived"]
    alex = ApiRepository(api_client, "alex", TODAY)
    alex.reset()
    kim = ApiRepository(api_client, "kim", TODAY)  # a Kestrel member

    assert foreign in {p["id"] for p in kim.list_providers()}
    assert foreign not in {p["id"] for p in alex.list_providers()}
    activity = alex.list_activities()[0]["id"]
    with pytest.raises(KeyError):
        alex.upsert_activity({"id": activity, "provider_id": foreign})
    with pytest.raises(KeyError):
        alex.upsert_activity({"title": "Sneaky", "activity_type": "course", "provider_id": foreign})
    assert all(a["title"] != "Sneaky" for a in alex.list_activities())

    assert next(p for p in alex.list_providers() if p["id"] == archived)["archived"]
    with pytest.raises(ValueError, match="archived"):
        alex.upsert_activity({"id": activity, "provider_id": archived})
    foreign_and_archived["attach"](activity, archived)  # it was in use before it was archived
    saved = alex.upsert_activity({"id": activity, "provider_id": archived, "comment": "still saves"})
    assert saved["provider_id"] == archived and saved["comment"] == "still saves"

