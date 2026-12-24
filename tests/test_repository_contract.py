"""The same behaviour checks run against the mock repository and the real API + PostgreSQL.

If both pass, the UI behaves the same in LEARNTRACK_DATA=mock and LEARNTRACK_DATA=api.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app_ui.data.mock_repo import MockRepository
from backend.domain.providers import PLATFORM_PROVIDERS
from tests.conftest import TODAY
from tests.mslearn_sample import SAMPLE


@pytest.fixture(params=["mock", "api"])
def repo_factory(request):
    if request.param == "mock":
        store: dict = {}
        return lambda persona="alex": MockRepository(store, persona, TODAY)
    from app_ui.data.api_repo import ApiRepository

    client = request.getfixturevalue("api_client")

    def make(persona="alex"):
        r = ApiRepository(client, persona, TODAY)
        r.reset()
        return ApiRepository(client, persona, TODAY)

    return make


@pytest.fixture
def repo(repo_factory):
    return repo_factory("alex")


def by_title(rows, title):
    return next(r for r in rows if r["title"] == title)


def test_profile_and_personas(repo):
    assert repo.get_profile()["display_name"] == "Alex Nowak"
    assert {p["id"] for p in repo.list_personas()} >= {"alex", "sam"}
    repo.update_profile(base_currency="EUR")
    assert repo.get_profile()["base_currency"] == "EUR"


def test_activity_crud(repo):
    assert len(repo.list_activities()) == 25
    created = repo.upsert_activity({"code": "SC-200", "title": "SC-200 exam", "activity_type": "exam",
                                    "status": "planned", "priority": 1, "cost_amount": 165, "cost_currency": "USD",
                                    "start_date": "2027-01-10"})
    assert created["id"]
    assert created.get("actual_minutes") is None
    repo.upsert_activity({"id": created["id"], "status": "paid", "actual_minutes": 450,
                           "comment": "Booked via employer voucher"})
    again = by_title(repo.list_activities(), "SC-200 exam")
    assert again["status"] == "paid" and again["start_date"] == "2027-01-10" and again["priority"] == 1
    assert again["actual_minutes"] == 450 and again["comment"] == "Booked via employer voucher"
    repo.delete_activity(created["id"])
    assert all(a["title"] != "SC-200 exam" for a in repo.list_activities())


def test_unknown_activity_update_fails(repo):
    with pytest.raises(KeyError):
        repo.upsert_activity({"id": "00000000-0000-7000-8000-000000000000", "status": "done"})


def test_learning_sources_on_activities(repo):
    sources = {p["code"]: p for p in repo.list_providers() if p["scope"] == "platform"}
    assert {code for code, _name, _url in PLATFORM_PROVIDERS} <= set(sources)
    isc2 = sources["isc2"]["id"]
    created = repo.upsert_activity({"title": "Sourced", "code": "SRC", "activity_type": "course", "status": "planned",
                                    "provider_id": isc2})
    assert created["provider_id"] == isc2
    repo.upsert_activity({"id": created["id"], "status": "paid"})  # a partial update keeps the source
    assert by_title(repo.list_activities(), "Sourced")["provider_id"] == isc2
    for unknown in ("00000000-0000-7000-8000-000000000000", "not-an-id"):
        with pytest.raises(KeyError):
            repo.upsert_activity({"id": created["id"], "provider_id": unknown})
    repo.upsert_activity({"id": created["id"], "provider_id": None})
    assert by_title(repo.list_activities(), "Sourced")["provider_id"] is None
    assert repo.upsert_activity({"title": "Unsourced", "code": "NS", "activity_type": "course",
                                 "status": "planned"}).get("provider_id") is None


def test_credential_edit_and_delete(repo):
    cissp = next(c for c in repo.list_credentials() if c["cert_id"] == "CISSP")
    updated = repo.update_credential(cissp["id"], credential_number="NEW-42", badge_url="https://example.org/b")
    assert updated["credential_number"] == "NEW-42" and updated["expires"] == "2028-03-31"
    assert next(c for c in repo.list_credentials() if c["cert_id"] == "CISSP")["badge_url"] == "https://example.org/b"
    extra = repo.add_credential({"cert_id": "TMP", "name": "Temp", "issuer": "Other", "kind": "certification",
                                 "credential_number": "", "earned": "2026-01-01", "expires": None,
                                 "source": "manual", "badge_url": ""})
    repo.delete_credential(extra["id"])
    assert all(c["cert_id"] != "TMP" for c in repo.list_credentials())
    with pytest.raises(KeyError):
        repo.update_credential("00000000-0000-7000-8000-000000000000", name="x")


def test_transcript_import(repo):
    activities = len(repo.list_activities())
    preview = repo.preview_transcript_import(SAMPLE)
    assert {c["cert_id"] for c in preview["new_credentials"]} == {"SC-200", "AAA111-000003"}
    assert [c["cert_id"] for c in preview["updated_credentials"]] == ["AZ-500"]
    assert [e["code"] for e in preview["unmatched_exams"]] == ["058"]
    assert repo.apply_import(SAMPLE) == {"added": 2, "updated": 1, "exams": len(preview["new_exams"])}
    creds = {c["cert_id"]: c for c in repo.list_credentials()}
    assert creds["AZ-500"]["expires"] == "2027-12-20"
    assert [e["code"] for e in creds["SC-200"]["exams"]] == ["SC-200"]
    assert [e["code"] for e in creds["AZ-500"]["exams"]] == ["AZ-500"]
    after = repo.preview_transcript_import(SAMPLE)
    assert after["new_credentials"] == [] and after["updated_credentials"] == [] and after["new_exams"] == []
    assert len(repo.list_activities()) == activities  # modules are not imported
    with pytest.raises(ValueError, match="was not found"):
        repo.preview_transcript_import("not a transcript")
    # SC-200 now counts as passed: claiming it again is blocked
    bad = repo.validate_cpe({"title": "SC-200", "category": "exam", "group": "A", "credits": 5,
                             "activity_date": "2026-11-01", "credential": "CISSP", "exam_code": "SC-200"})
    assert any("already passed" in e for e in bad.errors)
    # ... but the first pass itself can be claimed, once
    first = {"title": "SC-200", "category": "exam", "group": "A", "credits": 5, "activity_date": "2026-10-30",
             "credential": "CISSP", "exam_code": "SC-200"}
    repo.add_cpe_entry(first)
    again = repo.validate_cpe(first | {"title": "SC-200 again", "activity_date": "2026-10-29"})
    assert any("already claimed" in e for e in again.errors)
    assert after["dated_exams"] == []


def test_cpe_validation_and_claim(repo):
    bad = repo.validate_cpe({"title": "Big project", "category": "work-project", "group": "A", "credits": 12.3,
                             "activity_date": "2026-11-01", "credential": "CISSP", "summary": ""})
    assert not bad.ok and bad.credits == Decimal("12.25")
    assert any("capped at 10" in e for e in bad.errors)
    with pytest.raises(ValueError):
        repo.add_cpe_entry({"title": "Big project", "category": "work-project", "group": "A", "credits": 12,
                            "activity_date": "2026-11-01", "credential": "CISSP"})
    before = repo.cycle_summary()[0][1].group_a
    saved = repo.add_cpe_entry({"title": "OWASP talk", "category": "conference", "group": "A", "credits": 1.6,
                                "activity_date": "2026-11-01", "credential": "CISSP"})
    assert saved["credits"] == 1.5
    rec, progress, rollover = repo.cycle_summary()[0]
    assert rec["credential"] == "CISSP" and progress.group_a == before + Decimal("1.5")
    assert progress.required_total == 120 and progress.state in {"on-track", "behind"}
    with pytest.raises(ValueError):  # duplicate
        repo.add_cpe_entry({"title": "owasp  talk", "category": "conference", "group": "A", "credits": 1,
                            "activity_date": "2026-11-01", "credential": "CISSP"})


def test_evidence_vault(repo):
    entries = repo.list_cpe_entries()
    project = by_title(entries, "Zero-trust network segmentation rollout")
    volunteering = by_title(entries, "Local ISC2 chapter: organised student mentoring")
    assert repo.list_evidence(project["id"]) == []
    first = repo.attach_evidence(project["id"], "design.pdf", "application/pdf", b"%PDF-1.4 design")
    assert first["has_payload"] and not first["deduplicated"]
    same = repo.attach_evidence(project["id"], "design-copy.pdf", "application/pdf", b"%PDF-1.4 design")
    assert same["deduplicated"] and same["id"] == first["id"]
    other = repo.attach_evidence(volunteering["id"], "design.pdf", "application/pdf", b"%PDF-1.4 design")
    assert other["deduplicated"] and other["id"] != first["id"]  # new file row, shared blob
    assert repo.get_evidence_payload(other["id"]) == b"%PDF-1.4 design"
    polish = repo.attach_evidence(project["id"], "zaświadczenie.pdf", "application/pdf", b"%PDF-1.4 pl")
    assert polish["filename"] == "zaświadczenie.pdf" and repo.get_evidence_payload(polish["id"]) == b"%PDF-1.4 pl"
    demo = repo.list_evidence(by_title(entries, "CONFidence 2025, Kraków")["id"])
    assert len(demo) == 2 and repo.get_evidence_payload(demo[0]["id"]) is None


def test_spend_and_fx(repo):
    rows = {r["activity_id"]: r for r in repo.spend_summary()}
    conf = next(r for r in rows.values() if r["title"] == "CONFidence 2025, Kraków")
    assert conf["amount_base"] == 900.0 and conf["committed"]
    repo.update_profile(base_currency="EUR")
    conf_eur = next(r for r in repo.spend_summary() if r["title"] == "CONFidence 2025, Kraków")
    assert conf_eur["amount_base"] == round(900 / 4.24, 2)
    assert all(r["year"] == 2026 for r in repo.spend_summary(year=2026))
    assert repo.fx_info()["rates"]["PLN"] in ("4.24", 4.24)


def test_onboarding_flow_and_reset(repo_factory):
    sam = repo_factory("sam")
    assert sam.get_profile()["onboarded"] is False
    sam.update_profile(display_name="Sam K", onboarded=True, bodies=["ISC2"])
    sam.add_cycle({"credential": "CC", "body": "ISC2", "membership": "associate", "start": "2026-01-01",
                   "end": "2026-12-31", "amf_amount": 50, "amf_currency": "USD", "amf_due": "2027-01-01",
                   "amf_paid": False})
    sam.add_credential({"cert_id": "CC", "name": "CC", "issuer": "ISC2", "kind": "certification",
                        "credential_number": "", "earned": "2026-01-01", "expires": "2026-12-31", "source": "manual",
                        "badge_url": ""})
    assert sam.update_cycle("CC", amf_paid=True)["amf_paid"] is True
    [(_, progress, _)] = sam.cycle_summary()
    assert progress.required_total == 15
    with pytest.raises(KeyError):
        sam.update_cycle("NOPE", amf_paid=True)
    sam.reset()
    assert repo_factory("sam").get_profile()["onboarded"] is False


def test_pmi_and_isaca_cycles(repo_factory):
    from datetime import date

    from app_ui.data.settings_view import new_cycle

    sam = repo_factory("sam")
    sam.update_profile(bodies=["PMI", "ISACA"])
    sam.add_cycle(new_cycle("PMI", "CAPM", "member", date(2026, 1, 1))[0])
    sam.add_cycle(new_cycle("ISACA", "CISA", "member", date(2026, 1, 1))[0])
    assert set(sam.get_profile()["bodies"]) == {"PMI", "ISACA"}
    progress = {rec["credential"]: (rec, p) for rec, p, _ in sam.cycle_summary()}
    rec, capm = progress["CAPM"]
    assert rec["body"] == "PMI" and capm.required_total == 15 and capm.required_group_a == 9
    assert rec["amf_due"][:10] == rec["end"][:10]  # PMI renews once, at the end of the cycle
    _, cisa = progress["CISA"]
    assert cisa.required_total == 120 and cisa.annual_minimum == 20
    assert progress["CISA"][0]["amf_due"][:10] == "2026-12-31"  # ISACA bills by 31 December
    practitioner = {"title": "Led a project", "category": "work-project", "group": "B", "credits": 3,
                    "activity_date": "2026-05-01", "credential": "CAPM", "summary": "Delivery lead"}
    assert any("2 PDU" in e for e in sam.validate_cpe(practitioner).errors)
    sam.reset()


def test_export(repo):
    import json

    data = json.loads(repo.export_json())
    assert {"profile", "activities", "credentials", "cycles", "cpe_entries", "evidence"} <= set(data)


def test_cpe_claim_edit_and_delete(repo):
    entries = repo.list_cpe_entries()
    claim = next(e for e in entries if e["title"] == "Zero-trust network segmentation rollout")
    total_before = sum(e["credits"] for e in entries)
    original_credits = claim["credits"]

    # An unchanged claim is not its own duplicate; credits are rounded like a new claim.
    same = {k: claim[k] for k in ("title", "category", "group", "credits", "activity_date", "credential",
                                  "exam_code", "summary")}
    assert repo.validate_cpe_edit(claim["id"], same).ok
    updated = repo.update_cpe_entry(claim["id"], same | {"credits": 8.3, "group": "B"})
    assert updated["credits"] == 8.25 and updated["group"] == "B"
    total_before += 8.25 - original_credits
    assert next(e for e in repo.list_cpe_entries() if e["id"] == claim["id"])["credits"] == 8.25

    # Rule violations are rejected and change nothing.
    with pytest.raises(ValueError):
        repo.update_cpe_entry(claim["id"], same | {"credits": 99})
    other = next(e for e in entries if e["id"] != claim["id"])
    dup = same | {k: other[k] for k in ("title", "activity_date", "category", "credential")}
    assert any("Duplicate" in err for err in repo.validate_cpe_edit(claim["id"], dup).errors)

    # Deleting removes the claim and its evidence.
    repo.attach_evidence(claim["id"], "proof.pdf", "application/pdf", b"%PDF-1.4 proof")
    assert repo.list_evidence(claim["id"])
    repo.delete_cpe_entry(claim["id"])
    left = repo.list_cpe_entries()
    assert all(e["id"] != claim["id"] for e in left)
    assert sum(e["credits"] for e in left) == pytest.approx(total_before - 8.25)
    assert not [f for f in repo.list_evidence() if f["entry_id"] == claim["id"]]
    with pytest.raises(KeyError):
        repo.delete_cpe_entry(claim["id"])


def test_remove_one_evidence_file(repo):
    claim = repo.list_cpe_entries()[0]
    a = repo.attach_evidence(claim["id"], "a.pdf", "application/pdf", b"%PDF-1.4 a")
    b = repo.attach_evidence(claim["id"], "b.pdf", "application/pdf", b"%PDF-1.4 b")
    repo.delete_evidence(a["id"])
    ids = {f["id"] for f in repo.list_evidence(claim["id"])}
    assert a["id"] not in ids and b["id"] in ids
    assert repo.get_evidence_payload(b["id"]) == b"%PDF-1.4 b"
    with pytest.raises(KeyError):
        repo.delete_evidence(a["id"])


# ---- organisation features (ADR-18) ----------------------------------------------------------------
def test_team_views_need_a_manager_in_an_organisation(repo_factory):
    with pytest.raises(KeyError):
        repo_factory("alex").team_members()  # personal workspace
    with pytest.raises(PermissionError):
        repo_factory("kim").team_skill_matrix()
    riley = repo_factory("riley")
    profile = riley.get_profile()
    assert (profile["role"], profile["tenant_kind"], profile["tenant_name"]) == ("manager", "corporate",
                                                                                 "Kestrel Labs")
    people = {m["display_name"]: m for m in riley.team_members()}
    assert {"Morgan Reyes", "Riley Chen", "Kim Novak", "Lee Okafor"} <= set(people)
    matrix = riley.team_skill_matrix()
    assert "Security" in matrix["areas"]
    budget = {b["code"]: b for b in riley.team_budget(2026)}
    assert budget["SEC"]["budget"] == 9000.0 and budget["SEC"]["currency"] == "EUR"
    bundle = riley.member_audit_bundle(people["Morgan Reyes"]["id"], "CISSP")
    assert bundle["cycle"]["credential"] == "CISSP" and len(bundle["entries"]) == 2
    with pytest.raises(KeyError):
        riley.member_audit_bundle(people["Morgan Reyes"]["id"], "NOPE")
    with pytest.raises(PermissionError):
        riley.add_invite("x@kestrel.example", "learner")


def test_removed_member_leaves_with_their_data(repo_factory):
    kim = repo_factory("kim")
    before = sorted(a["title"] for a in kim.list_activities())
    morgan = repo_factory("morgan")
    people = {m["display_name"]: m["id"] for m in morgan.team_members()}
    with pytest.raises(ValueError, match="yourself"):
        morgan.remove_member(people["Morgan Reyes"])
    morgan.remove_member(people["Kim Novak"])
    try:
        assert "Kim Novak" not in {m["display_name"] for m in morgan.team_members()}
        assert morgan.list_audit_events()[0]["action"] == "member.remove"
        with pytest.raises(KeyError):
            morgan.remove_member(people["Kim Novak"])
        kim = type(kim)(kim._c, "kim", TODAY) if hasattr(kim, "_c") else kim  # read again, without the memo
        assert kim.get_profile()["tenant_kind"] == "personal"
        assert sorted(a["title"] for a in kim.list_activities()) == before
        assert not any(i["shared"] for i in kim.list_development())
        assert kim.list_my_invites() == []
        with pytest.raises(KeyError):
            kim.accept_invite("nope")
    finally:
        repo_factory("kim").reset()


def test_tenant_admin_manages_members_and_logs_it(repo_factory):
    morgan = repo_factory("morgan")
    people = {m["display_name"]: m for m in morgan.team_members()}
    with pytest.raises(ValueError, match="Tenant Admin"):
        morgan.update_member(people["Morgan Reyes"]["id"], role="manager")
    lee = people["Lee Okafor"]
    sec = next(c for c in morgan.list_cost_centers() if c["code"] == "SEC")
    assert morgan.update_member(lee["id"], cost_center_id=sec["id"])["cost_center"] == "SEC"
    assert morgan.update_member(lee["id"], clear_cost_center=True)["cost_center"] is None
    cloud = next(c for c in morgan.list_cost_centers() if c["code"] == "CLOUD")
    morgan.update_member(lee["id"], cost_center_id=cloud["id"])
    assert morgan.list_audit_events()[0]["action"] == "member.update"
    with pytest.raises(ValueError):
        morgan.save_cost_center({"code": "SEC", "name": "Dup", "annual_budget": 1, "currency": "EUR"})
    with pytest.raises(PermissionError):
        repo_factory("kim").update_profile(base_currency="USD")
    with pytest.raises(PermissionError):
        morgan.list_tenants()  # not a Platform Admin


def test_duplicates_and_wrong_dates_are_explained(repo_factory):
    from datetime import date

    from app_ui.data.settings_view import new_cycle

    sam = repo_factory("sam")
    cred = {"cert_id": "CC", "name": "CC", "issuer": "ISC2", "kind": "certification", "source": "manual"}
    first = sam.add_credential(cred)
    with pytest.raises(ValueError, match="already have a credential"):
        sam.add_credential(cred)
    other = sam.add_credential(cred | {"cert_id": "CISM"})
    with pytest.raises(ValueError, match="already have a credential"):
        sam.update_credential(other["id"], cert_id="CC")
    assert sam.update_credential(first["id"], cert_id="CC", name="Renamed")["name"] == "Renamed"
    assert [c["cert_id"] for c in sam.list_credentials()] == ["CC", "CISM"]  # nothing half-saved

    cycle = new_cycle("ISACA", "CISA", "member", date(2026, 1, 1))[0]
    sam.add_cycle(cycle)
    with pytest.raises(ValueError, match="overlap your CISA cycle 2026-01-01 to 2028-12-31"):
        sam.add_cycle(cycle)
    with pytest.raises(ValueError, match="must end after"):
        sam.add_cycle(cycle | {"credential": "CISM", "end": cycle["start"]})

    # ISACA has no per-activity limit, so more than 40 credits can be saved.
    claim = {"title": "Long course", "category": "course", "group": "A", "credits": 60,
             "activity_date": "2026-05-01", "credential": "CISA"}
    assert sam.add_cpe_entry(claim)["credits"] == 60
    assert not sam.validate_cpe(claim | {"title": "Huge", "credits": 5000}).ok
    sam.reset()


def test_claim_outside_the_cycle_warns(repo):
    start = next(c["start"] for c in repo.list_cycles() if c["credential"] == "CISSP")
    claim = {"title": "Old webinar", "category": "webinar", "group": "A", "credits": 1, "activity_date": "2020-01-01",
             "credential": "CISSP"}
    early = repo.validate_cpe(claim)
    assert early.ok and any("outside your CISSP cycle" in w for w in early.warnings)
    assert repo.validate_cpe(claim | {"activity_date": start}).warnings == []


def test_next_cycle_takes_the_rollover(repo_factory):
    from datetime import date

    from app_ui.data.settings_view import new_cycle

    sam = repo_factory("sam")
    old = new_cycle("ISC2", "CISSP", "member", date(2023, 7, 1))[0]
    following = new_cycle("ISC2", "CISSP", "member", date(2026, 7, 1))[0]
    sam.add_cycle(following)
    sam.add_cycle(old)
    assert [c["start"] for c in sam.list_cycles()] == ["2023-07-01", "2026-07-01"]
    base = {"category": "course", "group": "A", "credentials": None, "credential": "CISSP"}
    for n, (day, credits) in enumerate([("2023-08-01", 40), ("2024-08-01", 40), ("2025-08-01", 30), ("2026-05-01", 25),
                                        ("2026-08-01", 5)]):
        sam.add_cpe_entry(base | {"title": f"Course {n}", "activity_date": day, "credits": credits})
    (now, progress, _), (past, before, roll) = sam.cycle_summary()
    assert (now["start"], now["phase"], past["phase"]) == ("2026-07-01", "current", "past")
    assert before.state == "complete" and before.counted_total == 135 and roll == 15  # 135 - 120, earned in May
    assert progress.carried_in == 15 and progress.group_a == 20
    # A claim in either cycle is fine; one before both is not counted.
    early = base | {"title": "Early", "credits": 1, "activity_date": "2020-01-01"}
    assert any("outside your CISSP cycles" in w for w in sam.validate_cpe(early).warnings)
    assert sam.validate_cpe(early | {"activity_date": "2024-01-01"}).warnings == []
    # The fee of one cycle does not touch the other. Without a start date it is the latest one.
    sam.update_cycle("CISSP", start="2023-07-01", amf_paid=True)
    assert [c["amf_paid"] for c in sam.list_cycles()] == [True, False]
    assert sam.update_cycle("CISSP", amf_paid=True)["start"] == "2026-07-01"
    with pytest.raises(KeyError):
        sam.update_cycle("CISSP", start="2001-01-01", amf_paid=True)
    sam.reset()


# ---- development items (ADR-26) ------------------------------------------------------------------
def test_development_crud_and_links(repo):
    before = repo.list_development()
    assert len(before) == 10
    a, b = repo.list_activities()[:2]
    made = repo.upsert_development({"kind": "skill", "title": " Kubernetes ", "perspective": "year",
                                    "target_level": 3, "activity_ids": [a["id"], b["id"]]})
    assert (made["title"], made["current_level"], made["reviewed_on"]) == ("Kubernetes", None, TODAY.isoformat())
    assert set(made["activity_ids"]) == {a["id"], b["id"]} and made["shared"] is False
    assert set(made) == set(before[0])  # same record shape as the list
    changed = repo.upsert_development({"id": made["id"], "current_level": 1})
    assert changed["current_level"] == 1 and changed["target_level"] == 3 and len(changed["activity_ids"]) == 2
    repo.delete_activity(b["id"])
    assert by_title(repo.list_development(), "Kubernetes")["activity_ids"] == [a["id"]]
    assert repo.upsert_development({"id": made["id"], "activity_ids": []})["activity_ids"] == []
    assert "Kubernetes" in repo.export_json()
    repo.delete_development(made["id"])
    assert len(repo.list_development()) == 10
    with pytest.raises(KeyError):
        repo.delete_development(made["id"])
    with pytest.raises(KeyError):
        repo.upsert_development({"id": made["id"], "note": "x"})


def test_development_achieve_and_rejections(repo):
    item = repo.upsert_development({"kind": "practice", "title": "Release notes", "perspective": "today"})
    with pytest.raises(ValueError):
        repo.upsert_development({"id": item["id"], "achieved": True})
    done = repo.upsert_development({"id": item["id"], "practice_state": "regularly", "achieved": True})
    assert done["achieved_on"] == TODAY.isoformat()
    assert repo.upsert_development({"id": item["id"], "achieved": False})["achieved_on"] is None
    with pytest.raises(ValueError):  # a personal workspace has nobody to share with
        repo.upsert_development({"id": item["id"], "shared": True})
    starter = {"kind": "skill", "title": "Linux", "perspective": "yesterday", "starter_code": "cld-linux"}
    repo.upsert_development(starter)
    with pytest.raises(ValueError, match="already on your list"):
        repo.upsert_development(starter)


def test_development_rerate_after_a_finished_activity(repo):
    from backend.domain.development import to_rerate

    act = repo.upsert_activity({"code": "K8S", "title": "K8s course", "activity_type": "course", "status": "planned"})
    item = repo.upsert_development({"kind": "skill", "title": "K8s", "perspective": "today",
                                    "activity_ids": [act["id"]]})

    def waiting():
        return to_rerate(by_title(repo.list_development(), "K8s"), {a["id"]: a for a in repo.list_activities()})

    assert waiting() == []
    repo.upsert_activity({"id": act["id"], "status": "done"})
    assert waiting() == [act["id"]]
    repo.upsert_development({"id": item["id"], "activity_ids": [act["id"]]})  # linking says nothing about the level
    assert waiting() == [act["id"]]
    repo.upsert_development({"id": item["id"], "current_level": 2})
    assert waiting() == []


def test_development_links_only_own_activities(repo_factory):
    foreign = repo_factory("kim").list_activities()[0]["id"]
    alex = repo_factory("alex")
    with pytest.raises(KeyError):
        alex.upsert_development({"kind": "skill", "title": "X", "perspective": "today", "activity_ids": [foreign]})
    assert all(i["title"] != "X" for i in alex.list_development())  # nothing half-saved


def test_team_sees_only_shared_development_items(repo_factory):
    kim, riley = repo_factory("kim"), repo_factory("riley")

    def kims():
        fresh = [m for m in type(riley)(*_args(riley)).team_development() if m["member"]["display_name"] == "Kim Novak"]
        return [i["title"] for m in fresh for i in m["items"]]

    def _args(r):
        return (r._store, "riley", TODAY) if hasattr(r, "_store") else (r._c, "riley", TODAY)

    assert len(kim.list_development()) == 3
    assert kims() == ["Incident response: contain, investigate, recover, report"]
    text = str(riley.team_development())
    assert "note" not in text and "Riley for a place" not in text and "Networking for defenders" not in text
    item = by_title(kim.list_development(), "Incident response: contain, investigate, recover, report")
    kim.upsert_development({"id": item["id"], "shared": False})
    assert kims() == []  # Kim is left out completely
    with pytest.raises(PermissionError):
        kim.team_development()
    with pytest.raises(KeyError):
        repo_factory("alex").team_development()
