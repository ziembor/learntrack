"""LearnTrack prototype entry point: `streamlit run app_ui/main.py`."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow running without an editable install
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app_ui.components.widgets import badge  # noqa: E402
from app_ui.data.repository import data_mode, get_repo, today  # noqa: E402
from backend.domain.cpe_rules import ISC2_PROFILE, add_months  # noqa: E402
from backend.domain.enums import Currency  # noqa: E402

st.set_page_config(page_title="LearnTrack", page_icon="🎓", layout="wide")

repo = get_repo()
profile = repo.get_profile()
HERE = Path(__file__).parent


def _switch_persona() -> None:
    st.session_state.persona_id = st.session_state._persona_pick


with st.sidebar:
    personas = repo.list_personas()
    labels = {p["id"]: f"{p['display_name'] or p['id'].title()} — {p['headline']}" for p in personas}
    st.selectbox(
        "Demo user",
        options=list(labels),
        format_func=labels.get,
        index=list(labels).index(st.session_state.persona_id),
        key="_persona_pick",
        on_change=_switch_persona,
        help="Prototype only: replaces sign-in. Each demo user keeps their own edits for this browser session.",
    )
    if profile.get("onboarded"):
        st.markdown(f"Base currency {badge(profile['base_currency'], 'blue')}")
    fx = repo.fx_info()
    st.caption(f"FX rates as of {fx['as_of']} · {fx['source']}")
    c1, c2 = st.columns(2)
    c1.download_button(
        "Export", repo.export_json(), file_name=f"learntrack_{repo.persona_id}.json", mime="application/json",
        width="stretch", help="Download everything in this workspace as JSON.",
    )
    if c2.button("Reset", width="stretch", help="Discard your edits and reload this demo user's sample data."):
        repo.reset()
        st.rerun()
    st.divider()
    if data_mode() == "api":
        st.caption("LearnTrack · API mode. Data is saved in PostgreSQL; Reset reloads this demo user's sample data.")
    else:
        st.caption("LearnTrack · prototype mode. Data is demo fixtures, nothing is saved to a server.")


def onboarding() -> None:
    st.title("Welcome to LearnTrack 🎓")
    st.write("Track what you plan to learn, the credentials you hold, and the CPE credits that keep them alive.")
    with st.form("onboarding"):
        name = st.text_input("What should we call you?", placeholder="e.g. Sam Kowalski")
        base = st.radio(
            "Base currency for budgets",
            [c.value for c in Currency],
            index=[c.value for c in Currency].index(profile.get("base_currency", "EUR")),
            horizontal=True,
            help="Costs keep their original currency; totals are converted to this one.",
        )
        track = st.checkbox("I hold an ISC2 certification and need to track CPE credits", value=True)
        c1, c2, c3 = st.columns(3)
        cert = c1.selectbox("Certification", ["CISSP", "CCSP", "SSCP", "CC", "CSSLP", "CGRC"])
        membership = c2.selectbox("Membership", ["member", "associate"], help="Members: 3-year cycle. Associates: 1-year cycle.")
        start = c3.date_input("Current cycle started", value=date(today().year, 1, 1), format="YYYY-MM-DD")
        st.caption("Microsoft certifications can be imported later from your MS Learn transcript on the Credentials page.")
        submitted = st.form_submit_button("Create my workspace", type="primary")
    if submitted:
        if not name.strip():
            st.error("Please enter a name.")
            return
        repo.update_profile(display_name=name.strip(), base_currency=base, onboarded=True,
                            bodies=["ISC2"] if track else [])
        if track:
            years = ISC2_PROFILE.cycle_years[membership]
            end = add_months(start, 12 * years)
            end = date.fromordinal(end.toordinal() - 1)
            repo.add_cycle({"credential": cert, "body": "ISC2", "membership": membership,
                            "start": start.isoformat(), "end": end.isoformat(),
                            "amf_amount": 135 if membership == "member" else 50, "amf_currency": "USD",
                            "amf_due": add_months(start, 12).isoformat(), "amf_paid": False})
            repo.add_credential({
                "cert_id": cert, "name": cert, "issuer": "ISC2",
                "kind": "certification", "credential_number": "", "earned": start.isoformat(),
                "expires": end.isoformat(), "source": "manual", "badge_url": "",
            })
        st.rerun()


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
nav.run()
