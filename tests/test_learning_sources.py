"""Learning sources (ADR-20): the rules, the mock repository, and the API's role, isolation and reset checks.

The first two groups need no database. The API group uses the shared test database, like the other API tests.
"""

from __future__ import annotations

import uuid

import pytest

from app_ui.data.mock_repo import MockRepository
from backend.domain.providers import clean_provider, code_for, remove_in_list, upsert_in_list
from tests.conftest import TODAY

H = {p: {"X-Dev-User": p} for p in ("alex", "kim", "riley", "morgan", "lee", "sam")}
API = "/api/v1"


# ---- rules (pure) -----------------------------------------------------------------------------------
@pytest.mark.parametrize("name, url", [
    ("", "https://x.example"), ("   ", "https://x.example"), ("x" * 201, "https://x.example"),
    ("X", "javascript:alert(1)"), ("X", "ftp://x.example"), ("X", "https://"), ("X", "https:///path"),
    ("X", "https://x.example/a b"), ("X", "x.example"), ("X", "https://x.example/" + "a" * 2000),
])
def test_bad_names_and_links_are_refused(name, url):
    with pytest.raises(ValueError):
        clean_provider(name, url)


def test_names_are_trimmed_and_web_links_accepted():
    assert clean_provider("  Microsoft Learn ", " https://learn.microsoft.com/en-us ") == (
        "Microsoft Learn", "https://learn.microsoft.com/en-us")
    assert clean_provider("X", "HTTP://x.example")  # the scheme ignores case, as in the database


def test_codes_come_from_the_name_and_stay_unique_in_their_list():
    assert code_for("ISC2", set()) == "isc2"
    assert code_for("ISC2", {"isc2"}) == "isc2-2"
    assert code_for("!!!", set()) == "source"


def test_a_used_source_is_archived_and_an_unused_one_is_deleted():
    rows = [{"id": "p1", "code": "a", "name": "A", "url": "https://a.example", "archived": False},
            {"id": "p2", "code": "b", "name": "B", "url": "https://b.example", "archived": False}]
    assert remove_in_list(rows, "p1", in_use=True) == "archived"
    assert [r["id"] for r in rows] == ["p1", "p2"] and rows[0]["archived"]
    assert remove_in_list(rows, "p2", in_use=False) == "deleted"
    assert [r["id"] for r in rows] == ["p1"]
    with pytest.raises(KeyError):
        remove_in_list(rows, "missing", in_use=False)


def test_names_are_unique_per_list_ignoring_case_and_can_be_restored():
    rows: list[dict] = []
    upsert_in_list(rows, {"name": "Coursera", "url": "https://c.example"}, scope="user",
                   new_id=lambda: "u1", duplicate="taken")
    with pytest.raises(ValueError, match="taken"):
        upsert_in_list(rows, {"name": "COURSERA", "url": "https://c.example"}, scope="user",
                       new_id=lambda: "u2", duplicate="taken")
    row, before = upsert_in_list(rows, {"id": "u1", "archived": True}, scope="user", new_id=lambda: "u3",
                                 duplicate="taken")
    assert row["archived"] and row["name"] == "Coursera" and before["archived"] is False
    row, _ = upsert_in_list(rows, {"id": "u1", "archived": False}, scope="user", new_id=lambda: "u4", duplicate="x")
    assert row["archived"] is False


# ---- mock repository (no database) ----------------------------------------------------------------
@pytest.fixture
def store():
    return {}


def mock(store, persona):
    return MockRepository(store, persona, TODAY)


def by_code(rows):
    return {r["code"]: r for r in rows}


def test_each_learner_sees_the_platform_list_their_own_and_their_organisations(store):
    kim_codes = {p["code"] for p in mock(store, "kim").list_providers()}
    assert {"isc2", "tryhackme", "kestrel-academy"} <= kim_codes
    alex_codes = {p["code"] for p in mock(store, "alex").list_providers()}
    assert {"isc2", "krakow-meetups"} <= alex_codes
    assert "kestrel-academy" not in alex_codes and "tryhackme" not in alex_codes  # another organisation, another person


def test_fixture_source_codes_become_ids_on_activities(store):
    alex = mock(store, "alex")
    activities = by_code(alex.list_activities())
    assert activities["AZ-500"]["provider_id"] == "lp-mslearn"
    assert activities["ISC2-SB-CIR"]["provider_id"] == "lp-isc2"
    assert "provider" not in activities["AZ-500"]
    assert by_code(mock(store, "kim").list_activities())["THM-SOC"]["provider_id"] == "lp-u-tryhackme"


def test_an_own_source_is_private_and_removal_follows_the_rule(store):
    alex, sam = mock(store, "alex"), mock(store, "sam")
    created = alex.save_own_provider({"name": "Night school", "url": "https://school.example"})
    assert "Night school" not in {p["name"] for p in sam.list_providers()}
    used = alex.save_own_provider({"name": "Used one", "url": "https://used.example"})
    alex.upsert_activity({"id": "a01", "provider_id": used["id"]})
    assert alex.delete_own_provider(created["id"]) == "deleted"
    assert alex.delete_own_provider(used["id"]) == "archived"
    kept = next(p for p in alex.list_providers() if p["id"] == used["id"])
    assert kept["archived"] and by_code(alex.list_activities())["AZ-500"]["provider_id"] == used["id"]


def test_the_organisation_list_is_for_tenant_admins_and_is_audited(store):
    kim, morgan = mock(store, "kim"), mock(store, "morgan")
    with pytest.raises(PermissionError):
        kim.save_tenant_provider({"name": "Not for me", "url": "https://n.example"})
    with pytest.raises(PermissionError):
        kim.list_tenant_providers()
    saved = morgan.save_tenant_provider({"name": "Kestrel Books", "url": "https://books.kestrel.example"})
    assert saved["scope"] == "tenant" and saved["id"] in {p["id"] for p in kim.list_providers()}
    assert morgan.list_audit_events()[0]["action"] == "learning_source.create"


def test_archiving_counts_activities_of_every_workspace(store):
    morgan, lee = mock(store, "morgan"), mock(store, "lee")
    shared = next(p for p in morgan.list_tenant_providers() if p["code"] == "kestrel-academy")
    assert morgan.delete_tenant_provider(shared["id"]) == "archived"  # Lee's AZ-500 course uses it
    assert next(p for p in lee.list_providers() if p["id"] == shared["id"])["archived"]


def test_the_platform_list_is_admin_only_and_shared_by_every_workspace(store, monkeypatch):
    monkeypatch.setenv("LEARNTRACK_PLATFORM_ADMINS", "alex")
    with pytest.raises(PermissionError):
        mock(store, "kim").save_platform_provider({"name": "Nope", "url": "https://n.example"})
    added = mock(store, "alex").save_platform_provider({"name": "Open Academy", "url": "https://open.example"})
    assert added["id"] in {p["id"] for p in mock(store, "kim").list_providers()}


# ---- API (needs the test database) ----------------------------------------------------------------
def test_learning_source_routes_are_gated_by_role(api_client):
    assert api_client.get(f"{API}/providers/mine", headers=H["kim"]).status_code == 200
    assert api_client.get(f"{API}/admin/providers", headers=H["kim"]).status_code == 403
    assert api_client.get(f"{API}/admin/providers", headers=H["riley"]).status_code == 403
    assert api_client.get(f"{API}/admin/providers", headers=H["alex"]).status_code == 404  # personal workspace
    assert api_client.get(f"{API}/admin/providers", headers=H["morgan"]).status_code == 200
    assert api_client.get(f"{API}/platform/providers", headers=H["morgan"]).status_code == 403


def test_own_sources_are_private_and_checked(api_client):
    name = f"Own {uuid.uuid4().hex[:8]}"
    created = api_client.post(f"{API}/providers/mine", json={"name": name, "url": "https://own.example"},
                              headers=H["alex"])
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    assert pid not in {p["id"] for p in api_client.get(f"{API}/providers", headers=H["kim"]).json()}
    assert api_client.post(f"{API}/providers/mine", json={"name": name.upper(), "url": "https://own.example"},
                           headers=H["alex"]).status_code == 422
    assert api_client.post(f"{API}/providers/mine", json={"name": "Bad", "url": "ftp://x.example"},
                           headers=H["alex"]).status_code == 422
    renamed = api_client.patch(f"{API}/providers/mine/{pid}", json={"name": name + " 2"}, headers=H["alex"])
    assert renamed.status_code == 200 and renamed.json()["code"] == created.json()["code"]
    assert api_client.delete(f"{API}/providers/mine/{pid}", headers=H["alex"]).json() == {"outcome": "deleted"}


def test_a_demo_reset_removes_own_sources_that_activities_used(api_client):
    name = f"Used {uuid.uuid4().hex[:8]}"
    pid = api_client.post(f"{API}/providers/mine", json={"name": name, "url": "https://used.example"},
                          headers=H["alex"]).json()["id"]
    activity = next(a for a in api_client.get(f"{API}/activities", headers=H["alex"]).json() if a["code"] == "AZ-500")
    assert api_client.patch(f"{API}/activities/{activity['id']}", json={"provider_id": pid},
                            headers=H["alex"]).status_code == 200
    assert api_client.delete(f"{API}/providers/mine/{pid}", headers=H["alex"]).json() == {"outcome": "archived"}
    assert api_client.post(f"{API}/dev/reset", headers=H["alex"]).status_code == 204  # no foreign key error
    assert all(p["id"] != pid for p in api_client.get(f"{API}/providers/mine", headers=H["alex"]).json())


def test_organisation_sources_are_shared_audited_and_admin_only(api_client):
    name = f"Org {uuid.uuid4().hex[:8]}"
    created = api_client.post(f"{API}/admin/providers", json={"name": name, "url": "https://org.example"},
                              headers=H["morgan"])
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    assert pid in {p["id"] for p in api_client.get(f"{API}/providers", headers=H["kim"]).json()}
    assert api_client.post(f"{API}/admin/providers", json={"name": "Nope", "url": "https://n.example"},
                           headers=H["kim"]).status_code == 403
    actions = {e["action"] for e in api_client.get(f"{API}/admin/audit-events", headers=H["morgan"]).json()}
    assert "learning_source.create" in actions
    assert api_client.delete(f"{API}/admin/providers/{pid}", headers=H["morgan"]).json() == {"outcome": "deleted"}
