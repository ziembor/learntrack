"""LearnTrack prototype entry point: `streamlit run app_ui/main.py`."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow running without an editable install
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app_ui.components import onboarding as onboarding_wizard  # noqa: E402
from app_ui.components import sidebar  # noqa: E402
from app_ui.data.repository import get_repo, today  # noqa: E402

st.set_page_config(page_title="LearnTrack", page_icon="🎓", layout="wide")

repo = get_repo()
profile = repo.get_profile()
HERE = Path(__file__).parent


def _switch_persona() -> None:
    st.session_state.persona_id = st.session_state._persona_pick


def _explore(persona_id: str) -> None:
    st.session_state.persona_id = persona_id
    st.session_state._persona_pick = persona_id


def onboarding() -> None:
    demo = next((p["id"] for p in repo.list_personas() if p["id"] != repo.persona_id and p["display_name"]), None)
    onboarding_wizard.render(repo, profile, today(), demo, _explore)


if not profile.get("onboarded"):
    nav = st.navigation([st.Page(onboarding, title="Welcome", icon="👋")])
else:
    nav = st.navigation(
        {
            "My learning": [
                st.Page(HERE / "pages/01_dashboard.py", title="Dashboard", icon="📊", url_path="dashboard", default=True),
                st.Page(HERE / "pages/02_roadmap.py", title="Roadmap", icon="🗺️", url_path="roadmap"),
                st.Page(HERE / "pages/03_credentials.py", title="Credentials", icon="🏅", url_path="credentials"),
                st.Page(HERE / "pages/04_cpe_vault.py", title="CPE & evidence", icon="🗂️", url_path="cpe"),
            ],
            "Workspace": [
                st.Page(HERE / "pages/05_admin.py", title="Settings", icon="⚙️", url_path="settings"),
            ],
        }
    )
sidebar.render(repo, profile, today(), _switch_persona)  # after st.navigation: it links to pages
nav.run()
