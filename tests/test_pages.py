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
    assert [t.label for t in at.tabs] == ["Profile", "CPE cycles", "Currency & rates", "Your data"]
    (currency,) = [r for r in at.radio if r.label == "Base currency"]
    assert currency.disabled is locked
