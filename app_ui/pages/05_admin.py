from __future__ import annotations

import streamlit as st

from app_ui.components.widgets import money
from app_ui.data.repository import get_repo
from backend.domain.enums import Currency

repo = get_repo()
profile = repo.get_profile()

st.title("Settings")

st.subheader("My workspace")
with st.form("profile"):
    name = st.text_input("Display name", value=profile["display_name"])
    ccy = [c.value for c in Currency]
    base = st.radio("Base currency", ccy, index=ccy.index(profile["base_currency"]), horizontal=True,
                    help="Every cost keeps its original currency. Totals on the dashboard are shown in this one.")
    if st.form_submit_button("Save", type="primary"):
        repo.update_profile(display_name=name.strip() or profile["display_name"], base_currency=base)
        st.toast("Settings saved", icon="💾")
        st.rerun()

st.subheader("CPE cycles")
cycles = repo.list_cycles()
if not cycles:
    st.caption("No CPE cycles. They are created during onboarding for ISC2 certifications.")
for c in cycles:
    with st.container(border=True):
        st.markdown(f"**{c['credential']}** · {c['body']} {c['membership']} · {c['start']} → {c['end']}")
        paid = st.toggle(f"AMF {money(c['amf_amount'], c['amf_currency'])} due {c['amf_due']} is paid",
                         value=bool(c.get("amf_paid")), key=f"amf_{c['credential']}")
        if paid != bool(c.get("amf_paid")):
            repo.update_cycle(c["credential"], amf_paid=paid)
            st.rerun()

st.subheader("Exchange rates")
fx = repo.fx_info()
st.caption(f"{fx['source']}, as of {fx['as_of']}. A daily ECB/NBP sync replaces these in a later phase.")
st.table({"1 EUR =": {k: v for k, v in fx["rates"].items() if k != "EUR"}})

st.divider()
st.info("Team and organisation settings (sign-in domains, members and roles, cost centres, team skill matrix, "
        "budgets and audit exports) are planned for a later milestone.", icon="🚧")
