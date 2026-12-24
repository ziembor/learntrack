"""Smoke test: every learner page renders on the mock data, for a personal and an organisation learner.

The organisation pages (06–08) have their own per-role tests in test_team.py.
"""

from pathlib import Path

import pytest

PAGES = ["01_dashboard.py", "02_roadmap.py", "03_credentials.py", "04_cpe_vault.py", "05_admin.py"]


def test_the_learner_pages_exist():
    pages = Path(__file__).parents[1] / "app_ui" / "pages"
    assert all((pages / p).is_file() for p in PAGES)


@pytest.mark.parametrize("persona", ["alex", "kim"])
@pytest.mark.parametrize("page", PAGES)
def test_learner_page_renders(monkeypatch, page, persona):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    # Through main.py, as a user gets there: pages link to each other with st.page_link, which needs
    # the navigation that main.py builds.
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = persona
    at.run()
    at.switch_page(f"pages/{page}").run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]


@pytest.mark.parametrize(("persona", "locked"), [("alex", False), ("kim", True)])
def test_settings_page_tabs_and_currency_lock(monkeypatch, persona, locked):
    """05_admin.py is the Settings page. An organisation member's base currency belongs to the Tenant Admin."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = persona
    at.run()
    at.switch_page("pages/05_admin.py").run()
    assert at.title[0].value == "Settings"
    assert [t.label for t in at.tabs] == ["Profile", "CPE cycles", "Learning sources", "Currency & rates", "Your data"]
    (currency,) = [r for r in at.radio if r.label == "Base currency"]
    assert currency.disabled is locked


def test_roadmap_learning_source_link_edit_and_filter(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = "alex"
    at.run()
    at.switch_page("pages/02_roadmap.py").run()
    first = at.session_state["mock_store"]["alex"]["activities"][0]
    first["provider_id"] = "lp-isc2"
    # The fixture's ISC2 webinar (a08) also has ISC2; this test is about the single-item case.
    next(a for a in at.session_state["mock_store"]["alex"]["activities"] if a["id"] == "a08")["provider_id"] = None
    at.run()
    assert any("](<https://www.isc2.org>)" in c.value for c in at.caption)

    (flt,) = [m for m in at.multiselect if m.label == "Learning source"]
    flt.select("lp-isc2")
    at.run()
    assert any(c.value.startswith("Showing 1 of") for c in at.caption)
    # Move the only ISC2 item to another source while the filter still holds ISC2.
    next(b for b in at.button if b.key == f"ed_{first['id']}").click().run()
    (picker,) = [s for s in at.selectbox if s.label == "Learning source"]
    assert picker.value == "lp-isc2"
    picker.select("lp-pmi")
    next(b for b in at.button if b.label == "Save changes").click()
    # AppTest does not keep a dialog open across reruns: press Edit again so the submitted form is processed.
    next(b for b in at.button if b.key == f"ed_{first['id']}").click()
    at.run()
    assert not at.exception, at.exception
    assert [m.value for m in at.multiselect if m.label == "Learning source"] == [[]]  # filter cleared
    saved = next(a for a in at.session_state["mock_store"]["alex"]["activities"] if a["id"] == first["id"])
    assert saved["provider_id"] == "lp-pmi"


@pytest.mark.parametrize("button", ["Add credential", "Import MS Learn transcript", "edit"])
def test_credential_dialogs_open(monkeypatch, button):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = "alex"
    at.run()
    at.switch_page("pages/03_credentials.py").run()
    next(b for b in at.button if b.label == button or (button == "edit" and str(b.key).startswith("ced_"))).click().run()
    assert not at.exception, at.exception
    fields = [t.label for t in at.text_input] + [t.label for t in at.text_area]
    assert ("Transcript text" if button.startswith("Import") else "Short name / code *") in fields


@pytest.mark.parametrize("page", ["04_cpe_vault.py", "05_admin.py"])
def test_downloads_are_built_only_on_click(monkeypatch, page):
    from streamlit.testing.v1 import AppTest

    from app_ui.data.mock_repo import MockRepository

    def built(*_args):
        raise AssertionError("built while rendering")

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    monkeypatch.setattr(MockRepository, "get_evidence_payload", built)
    monkeypatch.setattr(MockRepository, "export_json", built)
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = "alex"
    at.run()
    at.switch_page(f"pages/{page}").run()
    assert not at.exception, at.exception
    assert len(at.get("download_button")) >= 2  # the sidebar export and the page's own


def test_pages_show_two_cycles_of_one_certification(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = "alex"
    at.run()
    cycles = at.session_state["mock_store"]["alex"]["cycles"]
    cycles.append(cycles[0] | {"start": "2022-04-01", "end": "2025-03-31"})
    for page in PAGES:
        at.switch_page(f"pages/{page}").run()
        assert not at.exception, (page, at.exception)
    at.switch_page("pages/04_cpe_vault.py").run()
    (picker,) = [s for s in at.selectbox if s.label == "Cycle"]
    assert "2025-04-01" in picker.options[0] and "2022-04-01" in picker.options[1]
    picker.select_index(1).run()
    assert not at.exception, at.exception


def _open(monkeypatch, persona, page):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("LEARNTRACK_DATA", "mock")
    monkeypatch.setenv("LEARNTRACK_PLATFORM_ADMINS", "alex")
    at = AppTest.from_file("../app_ui/main.py", default_timeout=60)
    at.session_state["persona_id"] = persona
    at.run()
    at.switch_page(f"pages/{page}").run()
    return at


def _press(at, label):
    return next(b for b in at.button if b.label == label).click()


def test_add_the_next_cycle_from_settings(monkeypatch):
    at = _open(monkeypatch, "alex", "05_admin.py")
    _press(at, "Add cycle").run()
    assert not at.exception, at.exception
    next(s for s in at.selectbox if s.label == "Certification").select("CISSP")
    _press(at, "Add cycle").run()  # AppTest closes a dialog on each run: open it again
    (start,) = [d for d in at.date_input if d.label == "Cycle starts"]
    assert start.value.isoformat() == "2028-04-01"  # the day after Alex's cycle ends
    next(b for b in at.button if b.key == "nc_add").click()
    _press(at, "Add cycle").run()
    assert not at.exception, at.exception
    state = at.session_state["mock_store"]["alex"]
    assert [c["start"] for c in state["cycles"]] == ["2025-04-01", "2028-04-01"]
    assert next(c for c in state["credentials"] if c["cert_id"] == "CISSP")["expires"] == "2031-03-31"


def test_platform_admin_approves_a_domain_on_the_page(monkeypatch):
    from app_ui.data.mock_repo import MockRepository
    from tests.conftest import TODAY

    at = _open(monkeypatch, "alex", "08_platform.py")
    store = at.session_state["mock_store"]
    MockRepository(store, "morgan", TODAY).add_domain("new.example", "https://idp.example")
    at.run()
    _press(at, "Approve").run()
    assert not at.exception, at.exception
    assert not [b for b in at.button if b.label == "Approve"]
    assert all(d["approved"] for d in MockRepository(store, "morgan", TODAY).list_domains())
