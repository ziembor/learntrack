from datetime import date

import pytest

from app_ui.data.mock_repo import MockRepository
from tests.mslearn_sample import SAMPLE

TODAY = date(2026, 11, 29)


@pytest.fixture
def repo():
    return MockRepository({}, "alex", TODAY)


def test_personas_listed(repo):
    ids = {p["id"] for p in repo.list_personas()}
    assert {"alex", "sam"} <= ids


def test_activity_upsert_and_delete(repo):
    a = repo.upsert_activity({"title": "New thing", "status": "planned", "code": "X"})
    assert a["id"]
    repo.upsert_activity({"id": a["id"], "status": "done"})
    assert next(x for x in repo.list_activities() if x["id"] == a["id"])["status"] == "done"
    repo.delete_activity(a["id"])
    assert all(x["id"] != a["id"] for x in repo.list_activities())


def test_transcript_import_preview_and_apply(repo):
    preview = repo.preview_transcript_import(SAMPLE)
    assert {c["cert_id"] for c in preview["new_credentials"]} == {"SC-200", "AAA111-000003"}
    updated = {c["cert_id"]: c["changes"] for c in preview["updated_credentials"]}
    assert updated["AZ-500"]["expires"] == ["2026-12-20", "2027-12-20"]
    repo.apply_import(SAMPLE)
    assert repo.preview_transcript_import(SAMPLE)["new_credentials"] == []
    assert "SC-200" in repo._s["passed_exams"]


def test_transcript_import_dates_exams_recorded_without_one(repo):
    repo._s["passed_exams"].append("SC-200")
    preview = repo.preview_transcript_import(SAMPLE)
    assert "SC-200" in [e["code"] for e in preview["dated_exams"]]
    assert "SC-200" not in [e["code"] for e in preview["new_exams"]]
    repo.apply_import(SAMPLE)
    assert repo._passed_exam_dates()["SC-200"] == date(2026, 10, 30)
    assert repo.preview_transcript_import(SAMPLE)["dated_exams"] == []


def test_add_cpe_entry_rejects_duplicate_and_rounds(repo):
    base = {"title": "Some course", "category": "course", "group": "A", "credits": 2.6,
            "activity_date": "2026-11-01", "credential": "CISSP"}
    rec = repo.add_cpe_entry(base)
    assert rec["credits"] == 2.5
    with pytest.raises(ValueError):
        repo.add_cpe_entry(base)


def test_evidence_dedup(repo):
    first = repo.attach_evidence("e07", "a.pdf", "application/pdf", b"%PDF-1 demo")
    again = repo.attach_evidence("e07", "a-copy.pdf", "application/pdf", b"%PDF-1 demo")
    assert again["deduplicated"] and again["id"] == first["id"]
    other = repo.attach_evidence("e08", "a.pdf", "application/pdf", b"%PDF-1 demo")
    assert other["deduplicated"] and other["id"] != first["id"]
    assert len(repo._s["blobs"]) == 1
    assert repo.get_evidence_payload(other["id"]) == b"%PDF-1 demo"


def test_cycle_summary_and_spend(repo):
    [(cycle, progress, _roll)] = repo.cycle_summary()
    assert cycle["credential"] == "CISSP"
    assert progress.group_a == 58 and progress.group_b == 9
    rows = repo.spend_summary()
    assert all(r["amount_base"] >= 0 for r in rows)
    conf = next(r for r in rows if r["activity_id"] == "a12")
    assert conf["currency"] == "PLN" and conf["amount_base"] == 900.0


def test_onboarding_methods_and_reset():
    store = {}
    repo = MockRepository(store, "sam", TODAY)
    repo.update_profile(display_name="Sam", onboarded=True)
    repo.add_cycle({"credential": "CC", "body": "ISC2", "membership": "associate",
                    "start": "2026-01-01", "end": "2026-12-31", "amf_amount": 50, "amf_currency": "USD",
                    "amf_due": "2027-01-01", "amf_paid": False})
    cred = repo.add_credential({"cert_id": "CC", "name": "CC", "issuer": "ISC2", "kind": "certification",
                                "earned": "2026-01-01", "expires": "2026-12-31"})
    assert cred["id"] and repo.list_credentials()[0]["cert_id"] == "CC"
    assert repo.update_cycle("CC", amf_paid=True)["amf_paid"] is True
    [(_, progress, _)] = repo.cycle_summary()
    assert progress.required_total == 15
    with pytest.raises(KeyError):
        repo.update_cycle("NOPE", amf_paid=True)
    repo.reset()
    assert MockRepository(store, "sam", TODAY).get_profile()["onboarded"] is False


def test_a_gap_between_cycles_carries_nothing(repo):
    from backend.domain.workspace import cycle_summary, open_cycles

    def cyc(start, end):
        return {"credential": "CISSP", "body": "ISC2", "membership": "member", "start": start, "end": end}

    claims = [{"id": str(n), "title": str(n), "category": "course", "group": "A", "credits": 40, "credential": "CISSP",
               "activity_date": d} for n, d in enumerate(["2020-01-01", "2021-01-01", "2022-01-01", "2022-12-01"])]
    first = cyc("2020-01-01", "2022-12-31")
    follows = cycle_summary([first, cyc("2023-01-01", "2025-12-31")], claims, date(2024, 1, 1))
    assert [float(p.carried_in) for r, p, _ in follows if r["phase"] == "current"] == [40]
    lapsed = cycle_summary([first, cyc("2024-01-01", "2026-12-31")], claims, date(2024, 2, 1))
    assert [float(p.carried_in) for _, p, _ in lapsed] == [0, 0]
    # An incomplete cycle in its grace period still needs work, even when the next one has started.
    grace = cycle_summary([first, cyc("2023-01-01", "2025-12-31")], claims[:1], date(2023, 2, 1))
    assert [r["start"] for r, _, _ in open_cycles(grace)] == ["2020-01-01", "2023-01-01"]
