"""LearnTrack prototype entry point: `streamlit run app_ui/main.py`."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow running without an editable install
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app_ui.components import invites as invites_page  # noqa: E402
from app_ui.components import onboarding as onboarding_wizard  # noqa: E402
from app_ui.components import sidebar  # noqa: E402
from app_ui.data.repository import auth_config, get_repo, today  # noqa: E402

st.set_page_config(page_title="LearnTrack", page_icon="🎓", layout="wide")

repo = get_repo()
HERE = Path(__file__).parent

if repo.auth_mode == "oidc":
    from app_ui.components import signin  # noqa: E402
    from app_ui.data.api_repo import NotSignedIn  # noqa: E402

    try:
        profile = repo.get_profile() if repo.session_id else None
    except NotSignedIn:
        profile, reason = None, "Your session has ended. Sign in again to continue."
    else:
        reason = None
    if profile is None:
        def sign_in() -> None:
            signin.render(auth_config(), reason)

        st.navigation([st.Page(sign_in, title="Sign in", icon="🔐")], position="hidden").run()
        st.stop()
else:
    profile = repo.get_profile()


def _switch_persona() -> None:
    st.session_state.persona_id = st.session_state._persona_pick


def _explore(persona_id: str) -> None:
    st.session_state.persona_id = persona_id
    st.session_state._persona_pick = persona_id


def onboarding() -> None:
    demo = next((p["id"] for p in repo.list_personas() if p["id"] != repo.persona_id and p["display_name"]), None)
    onboarding_wizard.render(repo, profile, today(), demo, _explore)


def _organisation_pages() -> dict[str, list]:
    """Pages by role (ADR-18). Navigation only hides them: the API checks the role on every call."""
    from backend.domain.team import has_role

    pages = []
    if profile.get("tenant_kind") == "corporate" and has_role(profile.get("role", ""), "manager"):
        pages.append(st.Page(HERE / "pages/06_team.py", title="Team", icon="👥", url_path="team"))
        if has_role(profile["role"], "tenant_admin"):
            pages.append(st.Page(HERE / "pages/07_organisation.py", title="Organisation", icon="🏢",
                                 url_path="organisation"))
    if profile.get("is_platform_admin"):
        pages.append(st.Page(HERE / "pages/08_platform.py", title="Platform", icon="🛰️", url_path="platform"))
    return {"Organisation": pages} if pages else {}


my_invites = invites_page.pending(repo, profile)


def invitation() -> None:
    invites_page.render(repo, my_invites)


if my_invites:
    nav = st.navigation([st.Page(invitation, title="Invitation", icon="✉️")])
elif not profile.get("onboarded"):
    nav = st.navigation([st.Page(onboarding, title="Welcome", icon="👋")])
else:
    nav = st.navigation(
        {
            "My learning": [
                st.Page(HERE / "pages/01_dashboard.py", title="Dashboard", icon="📊", url_path="dashboard", default=True),
                st.Page(HERE / "pages/02_roadmap.py", title="Roadmap", icon="🗺️", url_path="roadmap"),
                st.Page(HERE / "pages/09_development.py", title="Development", icon="🌱", url_path="development"),
                st.Page(HERE / "pages/03_credentials.py", title="Credentials", icon="🏅", url_path="credentials"),
                st.Page(HERE / "pages/04_cpe_vault.py", title="CPE & evidence", icon="🗂️", url_path="cpe"),
            ],
            "Workspace": [
                st.Page(HERE / "pages/05_admin.py", title="Settings", icon="⚙️", url_path="settings"),
            ],
            **_organisation_pages(),
        }
    )
sidebar.render(repo, profile, today(), _switch_persona,
               auth_config() if repo.auth_mode == "oidc" else None)  # after st.navigation: it links to pages
nav.run()
