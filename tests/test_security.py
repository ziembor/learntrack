"""Findings of the OWASP Top 10 review (version 0.4.1): request limits, odd input, logging, joining and leaving."""

import asyncio
import uuid

import pytest
from sqlalchemy import select, text

from backend.api.app import MAX_BODY
from backend.auth.oidc import Identity
from backend.auth.sessions import user_for_identity
from backend.db import make_engine, make_sessionmaker
from backend.domain import team
from backend.models import AuditEvent, AuthSession, EvidenceBlob, EvidenceFile, LearningActivity, Tenant, User
from backend.services import membership
from backend.services.store import MAX_FILENAME, NotFound, WorkspaceStore, clean_file
from backend.services.team import TeamService
from tests.conftest import TEST_DB_URL, TODAY

API = "/api/v1"
H = {p: {"X-Dev-User": p} for p in ("alex", "morgan", "riley", "kim")}
MB = 2**20


# ---- request size ----------------------------------------------------------------------------------
def _stream(client, path: str, content_type: bytes, head: bytes, tail: bytes, megabytes: int = 40) -> tuple[int, int]:
    """POST without sign-in and without a Content-Length. Returns (status, bytes the API took in)."""
    parts = iter([head, *[b"0" * MB] * megabytes, tail])
    taken, status = 0, 0

    async def receive():
        nonlocal taken
        body = next(parts, b"")
        taken += len(body)
        return {"type": "http.request", "body": body, "more_body": body is not tail and body != b""}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(b"content-type", content_type)], "client": ("192.0.2.1", 1), "server": ("test", 80)}
    client.portal.call(client.app, scope, receive, send)
    return status, taken


def test_a_huge_body_is_refused_before_it_is_read(api_client):
    status, taken = _stream(api_client, f"{API}/activities", b"application/json", b'{"title":"', b'"}')
    assert status == 413 and taken <= MAX_BODY + MB
    head = b'--B\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n'
    status, taken = _stream(api_client, f"{API}/cpe/entries/x/evidence", b"multipart/form-data; boundary=B", head,
                            b"\r\n--B--\r\n")
    assert status == 401 and taken == 0  # the session is checked first

    r = api_client.post(f"{API}/activities", headers=H["alex"], json={"title": "x" * (3 * MB)})
    assert r.status_code == 413


def test_evidence_limit_and_form_field(api_client):
    entry = api_client.get(f"{API}/cpe/entries", headers=H["alex"]).json()[0]["id"]
    url = f"{API}/cpe/entries/{entry}/evidence"
    r = api_client.post(url, headers=H["alex"], files={"file": ("a.pdf", b"0" * (15 * MB + 1), "application/pdf")})
    assert (r.status_code, r.json()["detail"]) == (413, "File is larger than 15 MB.")
    r = api_client.post(url, headers=H["alex"], files={"file": ("a.pdf", b"0" * (17 * MB), "application/pdf")})
    assert r.status_code == 413
    assert api_client.post(url, headers=H["alex"], files={"other": ("a.pdf", b"0")}).status_code == 422
    assert api_client.post(url, headers=H["alex"], data={"file": "text"}).status_code == 422
    ok = api_client.post(url, headers=H["alex"], files={"file": ("a.pdf", b"0" * (15 * MB), "application/pdf")})
    assert ok.status_code == 201
    assert api_client.delete(f"{API}/evidence/{ok.json()['id']}", headers=H["alex"]).status_code == 204


# ---- odd input -------------------------------------------------------------------------------------
@pytest.mark.parametrize(("who", "method", "path", "body"), [
    ("alex", "POST", "/activities", {"title": "a\0b", "activity_type": "course"}),
    ("alex", "POST", "/development", {"kind": "skill", "title": "a\0b", "perspective": "today"}),
    ("alex", "PATCH", "/me", {"display_name": "a\0b"}),
    ("alex", "PATCH", "/me", {"bodies": ["a\0b"]}),
    ("alex", "POST", "/credentials", {"cert_id": "BIG", "name": "n" * 501, "issuer": "x"}),
    ("alex", "POST", "/credentials", {"cert_id": "BIG", "name": "n", "issuer": "x", "badge_url": "h" * 2001}),
    ("morgan", "POST", "/admin/cost-centers", {"code": "X", "name": "x", "annual_budget": 1e300, "currency": "PLN"}),
    ("morgan", "POST", "/admin/cost-centers", {"code": "X\0", "name": "x", "annual_budget": 1, "currency": "PLN"}),
    ("morgan", "POST", "/admin/invites", {"email": "@", "role": "learner"}),
])
def test_values_that_cannot_be_stored_are_refused(api_client, who, method, path, body):
    assert api_client.request(method, API + path, headers=H[who], json=body).status_code == 422


def test_other_unstorable_values_get_a_422_too(api_client, monkeypatch):
    async def overflow(self):
        await self.s.execute(text("SELECT 1e300::numeric(12, 2)"))
    monkeypatch.setattr(WorkspaceStore, "list_credentials", overflow)
    r = api_client.get(f"{API}/credentials", headers=H["alex"])
    assert r.status_code == 422 and "cannot be saved" in r.json()["detail"]


def test_uploaded_file_names_and_types_are_cleaned():
    assert clean_file("a\0b.pdf", "application/pdf") == ("ab.pdf", "application/pdf")
    assert clean_file("zaświadczenie.pdf", "x/" + "y" * 300) == ("zaświadczenie.pdf", "application/octet-stream")
    long, _ = clean_file("l" * 5000 + ".pdf", "")
    assert len(long) == MAX_FILENAME and long.endswith(".pdf")
    assert clean_file("\0", "text/html\r\nX: y") == ("evidence", "application/octet-stream")


@pytest.mark.parametrize(("email", "ok"), [
    ("a@b.example", True), ("a.b+c@sub.b.example", True), ("@", False), ("a@b", False), ("a b@c.example", False),
    ("a@@b.example", False), ("a" * 320 + "@b.example", False)])
def test_email_check(email, ok):
    assert team.is_email(email) is ok


# ---- audit log -------------------------------------------------------------------------------------
def test_opening_a_colleagues_evidence_is_logged(api_client):
    entry = api_client.get(f"{API}/cpe/entries", headers=H["morgan"]).json()[0]["id"]
    f = api_client.post(f"{API}/cpe/entries/{entry}/evidence", headers=H["morgan"],
                        files={"file": ("s.pdf", uuid.uuid4().bytes, "application/pdf")}).json()
    member = next(m["id"] for m in api_client.get(f"{API}/team/members", headers=H["riley"]).json()
                  if m["display_name"] == "Morgan Reyes")
    r = api_client.get(f"{API}/team/members/{member}/evidence/{f['id']}/content", headers=H["riley"])
    assert r.status_code == 200
    last = api_client.get(f"{API}/admin/audit-events", headers=H["morgan"]).json()[0]
    assert last["action"] == "audit.evidence" and last["after"]["evidence"] == f["id"]


# ---- invites and leaving (ADR-28) --------------------------------------------------------------------
@pytest.fixture
def db(api_client):
    """Run a coroutine in one transaction that is rolled back, so the shared test database stays as it was."""
    def run(work):
        async def go():
            engine = make_engine(TEST_DB_URL)
            try:
                async with make_sessionmaker(engine)() as s:
                    try:
                        await work(s)
                    finally:
                        await s.rollback()
            finally:
                await engine.dispose()
        asyncio.run(go())
    return run


async def _admin(s) -> TeamService:
    user = await s.scalar(select(User).where(User.dev_login == "morgan"))
    return TeamService(WorkspaceStore(s, user, await s.get(Tenant, user.tenant_id), TODAY))


async def _store(s, user) -> WorkspaceStore:
    return WorkspaceStore(s, user, await s.get(Tenant, user.tenant_id), TODAY)


async def _sign_in(s, email, verified=True) -> User:
    return await user_for_identity(s, Identity("https://idp.test", uuid.uuid4().hex, email, "Pat", verified))


def test_invited_person_is_asked_and_can_decline(db):
    async def work(s):
        admin = await _admin(s)
        await admin.add_invite("Pat@Elsewhere.example", "manager")
        pat = await _sign_in(s, "pat@elsewhere.example")
        store = await _store(s, pat)
        assert store.tenant.kind == "personal"
        [invite] = await membership.my_invites(store)
        assert (invite["organisation"], invite["role"]) == ("Kestrel Labs", "manager")

        other = await _store(s, await _sign_in(s, "someone@elsewhere.example"))
        unverified = await _store(s, await _sign_in(s, "pat@elsewhere.example", verified=False))
        for stranger in (other, unverified):
            assert await membership.my_invites(stranger) == []
            with pytest.raises(NotFound):
                await membership.accept_invite(stranger, invite["id"])

        await membership.decline_invite(store, invite["id"])
        assert await membership.my_invites(store) == [] and pat.tenant_id == store.tenant.id
        with pytest.raises(NotFound):
            await membership.accept_invite(store, invite["id"])
        assert [i["declined"] for i in await admin.list_invites() if i["id"] == invite["id"]] == [True]
        assert (await admin.list_audit_events(1))[0]["action"] == "invite.decline"
    db(work)


def test_data_follows_a_person_who_joins_and_leaves(db):
    async def work(s):
        admin = await _admin(s)
        await admin.add_invite("pat@elsewhere.example", "learner")
        pat = await _sign_in(s, "pat@elsewhere.example")
        store = await _store(s, pat)
        personal = store.tenant.id
        own = await store.save_own_provider({"name": "My site", "url": "https://my.test"})
        await store.upsert_activity({"code": "OWN", "title": "Own", "activity_type": "course", "provider_id": own["id"]})
        await store.add_cycle({"credential": "CISSP", "body": "ISC2", "membership": "member", "start": "2026-01-01",
                               "end": "2028-12-31"})
        entry = await store.add_cpe_entry({"title": "Talk", "category": "webinar", "group": "A", "credits": 1,
                                           "activity_date": "2026-05-01", "credential": "CISSP"})
        payload = uuid.uuid4().bytes
        file = await store.attach_evidence(entry["id"], "a.pdf", "application/pdf", payload)
        await store.upsert_development({"kind": "skill", "title": "Talks", "perspective": "today"})

        [invite] = await membership.my_invites(store)
        await membership.accept_invite(store, invite["id"])
        assert (pat.tenant_id, pat.role) == (admin.tenant.id, "learner")
        assert await s.scalar(select(Tenant.id).where(Tenant.id == personal)) is None  # empty now
        assert (await admin.list_audit_events(1))[0]["action"] == "member.join"

        store = await _store(s, pat)
        assert (await store.evidence_payload(file["id"]))[1] == payload
        [skill] = await store.list_development()
        await store.upsert_development({"id": skill["id"], "shared": True})
        org_source = await admin.save_tenant_provider({"name": "Org academy", "url": "https://org.test"})
        course = await store.upsert_activity({"code": "ORG", "title": "Org course", "activity_type": "course",
                                              "provider_id": org_source["id"]})
        # The same file uploaded by a colleague must survive when Pat leaves.
        theirs = (await admin.store.list_cpe_entries())[0]
        kept = await admin.store.attach_evidence(theirs["id"], "same.pdf", "application/pdf", payload)
        s.add(AuthSession(sid_hash=uuid.uuid4().bytes * 2, user_id=pat.id, tenant_id=pat.tenant_id, tokens=b"x",
                          expires_at=text("now() + interval '1 hour'")))
        await s.flush()

        await admin.remove_member(str(pat.id))
        await s.refresh(pat)
        store = await _store(s, pat)
        assert store.tenant.kind == "personal" and pat.tenant_id != admin.tenant.id
        assert await s.scalar(select(AuthSession.id).where(AuthSession.user_id == pat.id)) is None
        assert (await store.evidence_payload(file["id"]))[1] == payload
        assert (await admin.store.evidence_payload(kept["id"]))[1] == payload
        assert {a["title"] for a in await store.list_activities()} == {"Own", "Org course"}
        assert [i["shared"] for i in await store.list_development()] == [False]
        sources = {p["name"]: p for p in await store.list_own_providers()}
        assert set(sources) == {"My site", "Org academy"}
        used = await s.scalar(select(LearningActivity.provider_id).where(
            LearningActivity.id == uuid.UUID(course["id"])).execution_options(populate_existing=True))
        assert str(used) == sources["Org academy"]["id"]
        for table in membership.OWNED:  # nothing of Pat's is left behind in the organisation
            assert await s.scalar(select(table.c.user_id).where(
                table.c.user_id == pat.id, table.c.tenant_id == admin.tenant.id).limit(1)) is None, table.name
        assert await s.scalar(select(EvidenceFile.id).join(EvidenceBlob, EvidenceBlob.id == EvidenceFile.blob_id)
                              .where(EvidenceBlob.tenant_id != EvidenceFile.tenant_id).limit(1)) is None
        assert (await s.scalars(select(AuditEvent.action).where(AuditEvent.target_id == str(pat.id)))).all().count(
            "member.remove") == 1
        assert (await admin.add_invite("pat@elsewhere.example", "learner"))["used"] is False  # can be asked again
        assert len(await membership.my_invites(store)) == 1
    db(work)


def test_member_of_an_organisation_is_not_offered_another(db):
    async def work(s):
        admin = await _admin(s)
        pat = await _sign_in(s, "pat@elsewhere.example")
        await admin.add_invite("pat@elsewhere.example", "learner")
        store = await _store(s, pat)
        [invite] = await membership.my_invites(store)
        await membership.accept_invite(store, invite["id"])
        s.add(Tenant(slug="second-org", name="Second", kind="corporate"))
        await s.flush()
        second = await s.scalar(select(Tenant).where(Tenant.slug == "second-org"))
        await TeamService(WorkspaceStore(s, admin.actor, second, TODAY)).add_invite("pat@elsewhere.example", "learner")
        assert await membership.my_invites(await _store(s, pat)) == []
    db(work)


def test_only_a_tenant_admin_removes_members(api_client):
    member = next(m["id"] for m in api_client.get(f"{API}/team/members", headers=H["riley"]).json()
                  if m["display_name"] == "Kim Novak")
    for who, status in (("kim", 403), ("riley", 403), ("alex", 404)):
        assert api_client.delete(f"{API}/admin/members/{member}", headers=H[who]).status_code == status


# ---- pages -------------------------------------------------------------------------------------------
def _invitation_app():
    import streamlit as st

    from app_ui.components import invites

    class Repo:
        auth_mode = "oidc"

        def list_my_invites(self):
            return [] if st.session_state.get("answer") else [{"id": "1", "organisation": "**Org**", "role": "learner"}]

        def accept_invite(self, invite_id):
            st.session_state["answer"] = ("accept", invite_id)

        def decline_invite(self, invite_id):
            st.session_state["answer"] = ("decline", invite_id)

    repo = Repo()
    waiting = invites.pending(repo, {"tenant_kind": "personal"})
    if waiting:
        invites.render(repo, waiting)
    else:
        st.write("nothing to answer")


@pytest.mark.parametrize(("button", "answer"), [("Accept", ("accept", "1")), ("Decline", ("decline", "1")),
                                                ("Decide later", None)])
def test_invitation_page(button, answer):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_invitation_app, default_timeout=30).run()
    assert at.text[0].value == "**Org**"  # shown as typed, not as formatting
    next(b for b in at.button if b.label == button).click().run()
    assert not at.exception, at.exception
    assert at.markdown[0].value == "nothing to answer"
    assert ("answer" in at.session_state) is (answer is not None)
    if answer:
        assert at.session_state["answer"] == answer


def test_provider_error_text_is_not_shown(api_client):
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
    from backend.settings import Settings

    settings = Settings(_env_file=None, database_url=TEST_DB_URL, oidc_issuer_url="http://127.0.0.1:9/x",
                        oidc_client_id="c", session_encryption_key="A" * 43 + "=", public_api_url="http://testserver",
                        ui_url="http://ui.test")
    with TestClient(create_app(settings)) as client:
        r = client.get("/auth/callback", params={"error": "x", "error_description": "Call +48 000 to unlock"})
    assert r.status_code == 400 and "Call" not in r.text and "did not sign you in" in r.text
