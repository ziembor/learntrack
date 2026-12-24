"""Phase 5 (ADR-18): corporate tenants, roles, team views, audit log. Isolation is app-level (no RLS),
so most of these are negative tests."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from backend.domain import team
from tests.conftest import TEST_DB_URL, TODAY

H = {p: {"X-Dev-User": p} for p in ("alex", "sam", "morgan", "riley", "kim", "lee")}


# ---- pure rules -----------------------------------------------------------------------------------
def test_role_ladder():
    assert team.has_role("tenant_admin", "manager") and team.has_role("manager", "learner")
    assert not team.has_role("learner", "manager") and not team.has_role("manager", "tenant_admin")
    assert not team.has_role("nonsense", "learner")
    assert team.effective_role("learner", "personal") == "tenant_admin"
    assert team.effective_role("learner", "corporate") == "learner"


def test_last_admin_guard():
    members = [{"id": "a", "role": "tenant_admin"}, {"id": "b", "role": "manager"}]
    with pytest.raises(team.LastAdminError):
        team.check_last_admin(members, "a", "manager")
    team.check_last_admin(members, "b", "learner")  # not an admin: fine
    team.check_last_admin(members + [{"id": "c", "role": "tenant_admin"}], "a", "learner")  # another admin left


def test_done_hours_prefers_real_effort():
    assert team.done_hours({"status": "done", "duration_minutes": 120, "actual_minutes": 90}) == 1.5
    assert team.done_hours({"status": "done", "duration_minutes": 120, "actual_minutes": None}) == 2.0
    assert team.done_hours({"status": "planned", "duration_minutes": 120}) == 0.0


def test_skill_matrix_and_budget_rules():
    members = [
        {"member": {"id": "1", "display_name": "A", "cost_center_id": "cc1"},
         "activities": [{"id": "x", "title": "t", "status": "done", "knowledge_area": "Security",
                         "duration_minutes": 60, "actual_minutes": None, "cost_amount": 100, "cost_currency": "EUR",
                         "funding_source": "employer-budget", "start_date": "2026-03-01"},
                        {"id": "y", "title": "u", "status": "done", "knowledge_area": "AI", "duration_minutes": 30,
                         "actual_minutes": 30, "cost_amount": 50, "cost_currency": "EUR",
                         "funding_source": "personal", "start_date": "2026-03-01"}],
         "credentials": [{"cert_id": "OLD", "expires": "2020-01-01"}, {"cert_id": "NEW", "expires": None}]},
        {"member": {"id": "2", "display_name": "B", "cost_center_id": None}, "activities": [], "credentials": []},
    ]
    m = team.skill_matrix(members, TODAY)
    assert m["areas"] == ["AI", "Security"]  # enum order, only areas with hours
    assert m["rows"][0]["hours"] == {"Security": 1.0, "AI": 0.5} and m["rows"][0]["credentials"] == ["NEW"]
    rates = {"EUR": 1, "PLN": 4, "USD": 1.1}
    rows = team.budget_summary([{"id": "cc1", "code": "SEC", "name": "Sec", "annual_budget": 400,
                                 "currency": "PLN"}], members, "EUR", rates, 2026)
    sec = rows[0]
    assert (sec["budget"], sec["spent"], sec["remaining"], sec["members"]) == (100.0, 100.0, 0.0, 1)
    assert sec["state"] == "near"  # personal spend is not counted against the employer budget
    assert rows[-1]["name"] == "Unassigned" and rows[-1]["members"] == 1


# ---- API: roles and isolation ---------------------------------------------------------------------------
def _members(c, who="riley"):
    return {m["display_name"]: m for m in c.get("/api/v1/team/members", headers=H[who]).json()}


def test_profile_reports_role_and_tenant(api_client):
    kim = api_client.get("/api/v1/me", headers=H["kim"]).json()
    assert (kim["role"], kim["tenant_kind"], kim["tenant_name"]) == ("learner", "corporate", "Kestrel Labs")
    alex = api_client.get("/api/v1/me", headers=H["alex"]).json()
    assert (alex["role"], alex["tenant_kind"]) == ("tenant_admin", "personal")


def test_colleagues_never_see_each_others_learning_data(api_client):
    kim = {r: api_client.get(f"/api/v1/{r}", headers=H["kim"]).json() for r in
           ("activities", "credentials", "cpe/entries", "evidence", "notifications", "cycles")}
    lee = {r: api_client.get(f"/api/v1/{r}", headers=H["lee"]).json() for r in kim}
    for r in kim:
        assert not ({x.get("id") for x in kim[r]} & {x.get("id") for x in lee[r]}), r
    assert {a["code"] for a in kim["activities"]} == {"SY0-701", "THM-SOC", "CYSA"}
    # A colleague's activity id is a 404 for me, not an edit.
    lee_activity = lee["activities"][0]["id"]
    assert api_client.patch(f"/api/v1/activities/{lee_activity}", json={"title": "x"},
                            headers=H["kim"]).status_code == 404


def test_learners_cannot_use_team_routes_and_managers_cannot_administer(api_client):
    for path in ("/api/v1/team/members", "/api/v1/team/skills", "/api/v1/team/development",
                 "/api/v1/team/budget"):
        assert api_client.get(path, headers=H["kim"]).status_code == 403
        assert api_client.get(path, headers=H["riley"]).status_code == 200
        assert api_client.get(path, headers=H["alex"]).status_code == 404  # personal workspace: no team
    assert api_client.get("/api/v1/admin/domains", headers=H["riley"]).status_code == 403
    assert api_client.post("/api/v1/admin/invites", json={"email": "x@kestrel.example", "role": "learner"},
                           headers=H["riley"]).status_code == 403
    assert api_client.get("/api/v1/admin/domains", headers=H["morgan"]).status_code == 200
    assert api_client.get("/api/v1/platform/tenants", headers=H["morgan"]).status_code == 403


def test_members_of_other_tenants_are_not_found(api_client):
    alex_id = api_client.get("/api/v1/me", headers=H["alex"]).json()  # dev id "alex"; find the uuid via SQL
    from backend.db import make_engine

    async def uid():
        engine = make_engine(TEST_DB_URL)
        async with engine.connect() as conn:
            v = await conn.scalar(text("SELECT id FROM users WHERE dev_login = 'alex'"))
        await engine.dispose()
        return str(v)

    other = asyncio.run(uid())
    assert alex_id["id"] == "alex"
    assert api_client.get(f"/api/v1/team/members/{other}/audit", params={"credential": "CISSP"},
                          headers=H["riley"]).status_code == 404
    assert api_client.patch(f"/api/v1/admin/members/{other}", json={"role": "manager"},
                            headers=H["morgan"]).status_code == 404
    assert api_client.get("/api/v1/team/members/not-a-uuid/audit", params={"credential": "CISSP"},
                          headers=H["riley"]).status_code == 404


def test_skill_matrix_and_budget(api_client):
    m = api_client.get("/api/v1/team/skills", headers=H["riley"]).json()
    names = [r["member"]["display_name"] for r in m["rows"]]
    assert set(names) >= {"Morgan Reyes", "Riley Chen", "Kim Novak", "Lee Okafor"}
    kim = next(r for r in m["rows"] if r["member"]["display_name"] == "Kim Novak")
    assert kim["hours"] == {"Operations": 45.0, "Security": 2.5} and kim["credentials"] == ["SY0-701"]
    cc = {c["code"]: c["id"] for c in api_client.get("/api/v1/admin/cost-centers", headers=H["riley"]).json()}
    cloud = api_client.get("/api/v1/team/skills", params={"cost_center_id": cc["CLOUD"]}, headers=H["riley"]).json()
    assert [r["member"]["display_name"] for r in cloud["rows"]] == ["Lee Okafor"]
    budget = {b["code"]: b for b in api_client.get("/api/v1/team/budget", params={"year": 2026},
                                                   headers=H["riley"]).json()}
    assert budget["SEC"]["currency"] == "EUR" and budget["SEC"]["budget"] == 9000.0 and budget["SEC"]["spent"] > 0
    assert budget["CLOUD"]["members"] == 1


def test_audit_export_is_logged_and_audit_log_is_append_only(api_client):
    morgan = _members(api_client)["Morgan Reyes"]
    r = api_client.get(f"/api/v1/team/members/{morgan['id']}/audit", params={"credential": "CISSP"},
                       headers=H["riley"])
    assert r.status_code == 200
    bundle = r.json()
    assert bundle["cycle"]["credential"] == "CISSP" and len(bundle["entries"]) == 2
    assert api_client.get(f"/api/v1/team/members/{morgan['id']}/audit", params={"credential": "NOPE"},
                          headers=H["riley"]).status_code == 404
    events = api_client.get("/api/v1/admin/audit-events", headers=H["morgan"]).json()
    assert events[0]["action"] == "audit.export" and events[0]["target_id"] == morgan["id"]
    assert events[0]["actor"] == "riley"

    from backend.db import make_engine

    async def tamper(sql):
        engine = make_engine(TEST_DB_URL)
        try:
            async with engine.begin() as conn:
                await conn.execute(text(sql))
        finally:
            await engine.dispose()

    for sql in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events", "TRUNCATE audit_events"):
        with pytest.raises(Exception, match="append-only"):
            asyncio.run(tamper(sql))


def test_role_changes_are_audited_and_last_admin_is_kept(api_client):
    people = _members(api_client, "morgan")
    morgan, kim = people["Morgan Reyes"], people["Kim Novak"]
    r = api_client.patch(f"/api/v1/admin/members/{morgan['id']}", json={"role": "manager"}, headers=H["morgan"])
    assert r.status_code == 422 and "Tenant Admin" in r.json()["detail"]
    r = api_client.patch(f"/api/v1/admin/members/{kim['id']}", json={"role": "manager"}, headers=H["morgan"])
    assert r.status_code == 200 and r.json()["role"] == "manager"
    ev = api_client.get("/api/v1/admin/audit-events", headers=H["morgan"]).json()[0]
    assert ev["action"] == "member.update" and ev["before"]["role"] == "learner" and ev["after"]["role"] == "manager"
    assert api_client.get("/api/v1/team/members", headers=H["kim"]).status_code == 200  # Kim is a manager now
    api_client.patch(f"/api/v1/admin/members/{kim['id']}", json={"role": "learner"}, headers=H["morgan"])
    assert api_client.get("/api/v1/team/members", headers=H["kim"]).status_code == 403


def test_cost_center_domain_and_invite_admin(api_client):
    h = H["morgan"]
    cc = api_client.post("/api/v1/admin/cost-centers", json={"code": "data", "name": "Data team",
                                                              "annual_budget": 5000, "currency": "USD"}, headers=h)
    assert cc.status_code == 200 and cc.json()["code"] == "DATA"
    dup = api_client.post("/api/v1/admin/cost-centers", json={"code": "DATA", "name": "Again", "annual_budget": 1,
                                                               "currency": "USD"}, headers=h)
    assert dup.status_code == 422
    lee = _members(api_client, "morgan")["Lee Okafor"]
    assert api_client.patch(f"/api/v1/admin/members/{lee['id']}", json={"cost_center_id": cc.json()["id"]},
                            headers=h).json()["cost_center"] == "DATA"
    assert api_client.delete(f"/api/v1/admin/cost-centers/{cc.json()['id']}", headers=h).status_code == 204
    assert _members(api_client, "morgan")["Lee Okafor"]["cost_center"] is None  # back to unassigned
    cloud = {c["code"]: c["id"] for c in api_client.get("/api/v1/admin/cost-centers", headers=h).json()}["CLOUD"]
    api_client.patch(f"/api/v1/admin/members/{lee['id']}", json={"cost_center_id": cloud}, headers=h)

    d = api_client.post("/api/v1/admin/domains", json={"domain": "Kestrel-Labs.example",
                                                        "issuer": "https://login.example/tenant/"}, headers=h)
    assert d.status_code == 201 and d.json()["domain"] == "kestrel-labs.example"
    assert api_client.post("/api/v1/admin/domains", json={"domain": "nodot", "issuer": "x"},
                           headers=h).status_code == 422
    assert api_client.delete(f"/api/v1/admin/domains/{d.json()['id']}", headers=h).status_code == 204
    inv = api_client.post("/api/v1/admin/invites", json={"email": "New.Person@Kestrel.example", "role": "manager"},
                          headers=h)
    assert inv.status_code == 201 and inv.json()["email"] == "new.person@kestrel.example"
    assert api_client.delete(f"/api/v1/admin/invites/{inv.json()['id']}", headers=h).status_code == 204
    actions = [e["action"] for e in api_client.get("/api/v1/admin/audit-events", headers=h).json()[:8]]
    assert {"cost_center.create", "cost_center.delete", "domain.add", "domain.remove", "invite.add",
            "invite.remove"} <= set(actions)


def test_corporate_currency_is_admin_only(api_client):
    r = api_client.patch("/api/v1/me", json={"base_currency": "USD"}, headers=H["kim"])
    assert r.status_code == 403
    assert api_client.patch("/api/v1/me", json={"base_currency": "EUR"}, headers=H["kim"]).status_code == 200
    assert api_client.put("/api/v1/admin/currency", json={"base_currency": "USD"}, headers=H["riley"]).status_code == 403
    assert api_client.put("/api/v1/admin/currency", json={"base_currency": "USD"}, headers=H["morgan"]).json() == \
        {"base_currency": "USD"}
    assert api_client.get("/api/v1/me", headers=H["kim"]).json()["base_currency"] == "USD"
    api_client.put("/api/v1/admin/currency", json={"base_currency": "EUR"}, headers=H["morgan"])


def test_corporate_demo_reset_touches_only_that_user(api_client):
    before = len(api_client.get("/api/v1/activities", headers=H["lee"]).json())
    api_client.post("/api/v1/activities", json={"title": "Kim temp", "activity_type": "book"}, headers=H["kim"])
    assert api_client.post("/api/v1/dev/reset", headers=H["kim"]).status_code == 204
    assert "Kim temp" not in {a["title"] for a in api_client.get("/api/v1/activities", headers=H["kim"]).json()}
    assert len(api_client.get("/api/v1/activities", headers=H["lee"]).json()) == before
    assert len(api_client.get("/api/v1/activities", headers=H["morgan"]).json()) == 4


def test_platform_admin_creates_tenants(api_client):
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
    from backend.settings import Settings

    with TestClient(create_app(Settings(_env_file=None, database_url=TEST_DB_URL, dev_login=True,
                                        platform_admins="alex"))) as c:
        assert c.get("/api/v1/me", headers=H["alex"]).json()["is_platform_admin"] is True
        tenants = {t["slug"]: t for t in c.get("/api/v1/platform/tenants", headers=H["alex"]).json()}
        assert tenants["kestrel"]["members"] >= 4
        slug = f"t{uuid.uuid4().hex[:10]}"
        r = c.post("/api/v1/platform/tenants", json={"name": "Osprey Ltd", "slug": slug, "base_currency": "PLN",
                                                     "domain": f"{slug}.example", "issuer": "https://idp.example",
                                                     "admin_email": f"boss@{slug}.example"}, headers=H["alex"])
        assert r.status_code == 201, r.text
        assert c.post("/api/v1/platform/tenants", json={"name": "Again", "slug": slug, "base_currency": "PLN"},
                      headers=H["alex"]).status_code == 422
        assert c.get("/api/v1/platform/tenants", headers=H["morgan"]).status_code == 403


# ---- first sign-in: invite / domain mapping (ADR-18) ------------------------------------------------
def test_first_sign_in_joins_by_verified_domain_only(api_client):
    from backend.auth.oidc import Identity
    from backend.auth.sessions import user_for_identity
    from backend.db import make_engine, make_sessionmaker
    from backend.models import Tenant, TenantInvite

    mock_issuer = "http://127.0.0.1:8080/learntrack"

    async def join(email, verified=True, issuer=mock_issuer, invite_role=None):
        engine = make_engine(TEST_DB_URL)
        try:
            async with make_sessionmaker(engine)() as s, s.begin():
                kestrel = await s.scalar(text("SELECT id FROM tenants WHERE slug = 'kestrel'"))
                if invite_role:
                    s.add(TenantInvite(tenant_id=kestrel, email=email.lower(), role=invite_role))
                    await s.flush()
                user = await user_for_identity(s, Identity(issuer, uuid.uuid4().hex, email, "Test", verified))
                tenant = await s.get(Tenant, user.tenant_id)
                return tenant.slug, user.role
        finally:
            await engine.dispose()

    async def cleanup(tag):  # keep the shared test database at the four seeded Kestrel members
        engine = make_engine(TEST_DB_URL)
        try:
            async with engine.begin() as conn:
                ids = [r[0] for r in await conn.execute(text("SELECT tenant_id FROM users WHERE email LIKE :p"),
                                                        {"p": f"%{tag}%"})]
                await conn.execute(text("DELETE FROM users WHERE email LIKE :p"), {"p": f"%{tag}%"})
                await conn.execute(text("DELETE FROM tenant_invites WHERE email LIKE :p"), {"p": f"%{tag}%"})
                await conn.execute(text("DELETE FROM tenants WHERE id = ANY(:ids) AND kind = 'personal'"), {"ids": ids})
        finally:
            await engine.dispose()

    tag = uuid.uuid4().hex[:8]
    try:
        assert asyncio.run(join(f"a{tag}@kestrel.example")) == ("kestrel", "learner")
        assert asyncio.run(join(f"b{tag}@kestrel.example", verified=False))[0].startswith("personal-")
        assert asyncio.run(join(f"c{tag}@kestrel.example", issuer="https://evil.example"))[0].startswith("personal-")
        # An invite only adds the role where the domain joins anyway; alone it waits for the person (ADR-28).
        assert asyncio.run(join(f"d{tag}@kestrel.example", invite_role="manager")) == ("kestrel", "manager")
        assert asyncio.run(join(f"e{tag}@elsewhere.example", invite_role="manager"))[0].startswith("personal-")
    finally:
        asyncio.run(cleanup(tag))


def test_members_grid_changes_put_promotions_first():
    from app_ui.data.org_view import NONE, member_changes

    roles = {"Learner": "learner", "Manager / Auditor": "manager", "Tenant Admin": "tenant_admin"}
    before = [{"id": "m", "Role": "Tenant Admin", "Cost center": "SEC"},
              {"id": "k", "Role": "Learner", "Cost center": "SEC"},
              {"id": "l", "Role": "Learner", "Cost center": "CLOUD"}]
    after = [{"id": "m", "Role": "Learner", "Cost center": "SEC"},
             {"id": "k", "Role": "Tenant Admin", "Cost center": NONE},
             {"id": "l", "Role": "Learner", "Cost center": "CLOUD"}]
    assert member_changes(before, after, roles, {"SEC": "cc1", "CLOUD": "cc2"}) == [
        ("k", {"role": "tenant_admin", "clear_cost_center": True}), ("m", {"role": "learner"})]


@pytest.mark.parametrize(("page", "persona", "expect"), [
    ("06_team.py", "riley", None), ("06_team.py", "kim", "Manager / Auditor role"),
    ("06_team.py", "alex", "organisation workspaces"),
    ("07_organisation.py", "morgan", None), ("07_organisation.py", "riley", "Tenant Admin role"),
    ("08_platform.py", "alex", None), ("08_platform.py", "morgan", "Platform Admin role"),
])
def test_organisation_pages_render_per_role(monkeypatch, page, persona, expect):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    monkeypatch.setenv("LEARNTRACK_PLATFORM_ADMINS", "alex")
    at = AppTest.from_file(f"../app_ui/pages/{page}", default_timeout=30)
    at.session_state["persona_id"] = persona
    at.run()
    assert not at.exception, at.exception
    shown = " ".join(str(x.value) for x in [*at.error, *at.info])
    if expect:
        assert expect in shown
    else:
        assert not at.error, shown


def test_platform_admin_needs_a_verified_email():
    from backend.api.app import is_platform_admin
    from backend.models import User
    from backend.settings import Settings

    s = Settings(_env_file=None, platform_admins="boss@corp.example, alex")
    assert is_platform_admin(User(dev_login="alex"), s)
    assert is_platform_admin(User(email="Boss@corp.example", email_verified=True), s)
    assert not is_platform_admin(User(email="boss@corp.example", email_verified=False), s)
    assert not is_platform_admin(User(email="someone@corp.example", email_verified=True), s)


def test_colleagues_cannot_reach_each_others_rows_by_id(api_client):
    """Same organisation, different people: every by-id route answers 404 (or changes nothing)."""
    morgan, kim, riley = H["morgan"], H["kim"], H["riley"]
    entry = api_client.get("/api/v1/cpe/entries", headers=morgan).json()[0]
    payload = f"morgan-only {uuid.uuid4()}".encode()
    ev = api_client.post(f"/api/v1/cpe/entries/{entry['id']}/evidence", headers=morgan,
                         files={"file": ("cert.pdf", payload, "application/pdf")}).json()
    cred = api_client.get("/api/v1/credentials", headers=morgan).json()[0]
    body = {k: entry[k] for k in ("credential", "title", "category", "group", "credits", "activity_date")}
    attempts = [
        ("GET", f"/api/v1/evidence/{ev['id']}/content", None),
        ("DELETE", f"/api/v1/evidence/{ev['id']}", None),
        ("PUT", f"/api/v1/cpe/entries/{entry['id']}", body),
        ("POST", f"/api/v1/cpe/entries/{entry['id']}/validate", body),
        ("DELETE", f"/api/v1/cpe/entries/{entry['id']}", None),
        ("PATCH", f"/api/v1/credentials/{cred['id']}", {"credential_number": "x"}),
        ("DELETE", f"/api/v1/credentials/{cred['id']}", None),
        ("PATCH", "/api/v1/cycles/CISSP", {"amf_paid": True}),
    ]
    for method, path, js in attempts:
        r = api_client.request(method, path, json=js, headers=kim)
        assert r.status_code == 404, (method, path, r.status_code)
    r = api_client.post(f"/api/v1/cpe/entries/{entry['id']}/evidence", headers=kim,
                        files={"file": ("x.pdf", b"x", "application/pdf")})
    assert r.status_code == 404
    # Morgan's rows are untouched, and Kim's export holds none of them.
    assert api_client.get(f"/api/v1/evidence/{ev['id']}/content", headers=morgan).content == payload
    export = api_client.get("/api/v1/export", headers=kim).text
    assert entry["id"] not in export and cred["id"] not in export and ev["id"] not in export
    # Riley uploading the same bytes is not told that someone else already has them.
    r_entry = api_client.get("/api/v1/cpe/entries", headers=riley).json()[0]
    dup = api_client.post(f"/api/v1/cpe/entries/{r_entry['id']}/evidence", headers=riley,
                          files={"file": ("same.pdf", payload, "application/pdf")}).json()
    assert dup["deduplicated"] is False
    for who, eid in ((morgan, ev["id"]), (riley, dup["id"])):
        api_client.delete(f"/api/v1/evidence/{eid}", headers=who)


# ---- email domains need a Platform Admin (ADR-24) -----------------------------------------------------------
def test_a_claimed_domain_joins_nobody_until_approved(api_client):
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
    from backend.auth.oidc import Identity
    from backend.auth.sessions import _organisation_for
    from backend.db import make_engine, make_sessionmaker
    from backend.settings import Settings

    issuer = "https://idp.example"

    async def joins(domain):
        engine = make_engine(TEST_DB_URL)
        try:
            async with make_sessionmaker(engine)() as s:
                tenant, _role, how = await _organisation_for(s, Identity(issuer, "x", f"new@{domain}", "New", True))
                return (tenant.slug, how) if tenant else None
        finally:
            await engine.dispose()

    with TestClient(create_app(Settings(_env_file=None, database_url=TEST_DB_URL, dev_login=True,
                                        platform_admins="alex"))) as c:
        name = f"d{uuid.uuid4().hex[:10]}.example"
        claim = c.post("/api/v1/admin/domains", json={"domain": name, "issuer": issuer}, headers=H["morgan"]).json()
        assert claim["approved"] is False and asyncio.run(joins(name)) is None
        for method, path in (("GET", "/api/v1/platform/domains"), ("DELETE", f"/api/v1/platform/domains/{claim['id']}"),
                             ("POST", f"/api/v1/platform/domains/{claim['id']}/approve")):
            assert c.request(method, path, headers=H["morgan"]).status_code == 403

        # A pending claim does not stop the Platform Admin from giving the domain to its real owner.
        slug = f"t{uuid.uuid4().hex[:10]}"
        assert c.post("/api/v1/platform/tenants", json={"name": "Owner", "slug": slug, "base_currency": "PLN",
                                                        "domain": name, "issuer": issuer}, headers=H["alex"]).status_code == 201
        assert asyncio.run(joins(name)) == (slug, "domain")
        r = c.post(f"/api/v1/platform/domains/{claim['id']}/approve", headers=H["alex"])
        assert r.status_code == 422 and "already mapped" in r.text
        assert asyncio.run(joins(name)) == (slug, "domain")
        assert c.delete(f"/api/v1/platform/domains/{claim['id']}", headers=H["alex"]).status_code == 204

        other = f"d{uuid.uuid4().hex[:10]}.example"
        claim = c.post("/api/v1/admin/domains", json={"domain": other, "issuer": issuer}, headers=H["morgan"]).json()
        listed = c.get("/api/v1/platform/domains", headers=H["alex"]).json()
        assert next(d for d in listed if d["id"] == claim["id"])["tenant"] == "Kestrel Labs"
        assert c.post(f"/api/v1/platform/domains/{claim['id']}/approve", headers=H["alex"]).status_code == 204
        assert asyncio.run(joins(other)) == ("kestrel", "domain")
        actions = [e["action"] for e in c.get("/api/v1/admin/audit-events", headers=H["morgan"]).json()[:4]]
        assert "domain.approve" in actions and "domain.reject" in actions
        assert c.delete(f"/api/v1/platform/domains/{claim['id']}", headers=H["alex"]).status_code == 204
        assert asyncio.run(joins(other)) is None


def test_mock_domain_approval(monkeypatch):
    from app_ui.data.mock_repo import MockRepository
    from tests.conftest import TODAY

    monkeypatch.setenv("LEARNTRACK_PLATFORM_ADMINS", "alex")
    store: dict = {}
    morgan, alex = MockRepository(store, "morgan", TODAY), MockRepository(store, "alex", TODAY)
    claim = morgan.add_domain("new.example", "https://idp.example")
    assert claim["approved"] is False
    with pytest.raises(ValueError, match="already mapped"):
        morgan.add_domain("new.example", "https://idp.example")
    with pytest.raises(PermissionError):
        morgan.approve_domain(claim["id"])
    assert alex.list_domain_claims()[0]["domain"] == "new.example"  # pending first
    alex.approve_domain(claim["id"])
    assert next(d for d in morgan.list_domains() if d["id"] == claim["id"])["approved"] is True
    alex.reject_domain(claim["id"])
    assert all(d["id"] != claim["id"] for d in morgan.list_domains())


def test_team_figures_take_a_fixed_number_of_queries(api_client):
    """One query per table for the whole team, not some for each member."""
    from sqlalchemy import event, select

    from backend.db import make_engine, make_sessionmaker
    from backend.models import Tenant, User
    from backend.services.store import WorkspaceStore
    from backend.services.team import TeamService
    from tests.conftest import TODAY

    async def count():
        engine = make_engine(TEST_DB_URL)
        seen = []
        event.listen(engine.sync_engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
        try:
            async with make_sessionmaker(engine)() as s:
                riley = await s.scalar(select(User).where(User.dev_login == "riley"))
                svc = TeamService(WorkspaceStore(s, riley, await s.get(Tenant, riley.tenant_id), TODAY))
                seen.clear()
                rows = await svc._member_data()
                return len(rows), len(seen)
        finally:
            await engine.dispose()

    members, queries = asyncio.run(count())
    assert members >= 4 and queries == 5  # cost centers, cycles, members, activities, credentials
