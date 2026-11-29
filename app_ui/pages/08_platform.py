"""Platform page (Platform Admin; ADR-18): every tenant, and creating organisation tenants."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app_ui.data.repository import get_repo
from backend.domain.enums import Currency

repo = get_repo()
CCYS = [c.value for c in Currency]

st.title("Platform")
st.caption("All workspaces on this LearnTrack installation. Platform Admins are set by the operator "
           "(`LEARNTRACK_PLATFORM_ADMINS`), never from the UI.")

try:
    tenants = repo.list_tenants()
except PermissionError as exc:
    st.error(str(exc), icon=":material/lock:")
    st.stop()

orgs = [t for t in tenants if t["kind"] == "corporate"]
c1, c2, c3 = st.columns(3)
c1.metric("Organisations", len(orgs))
c2.metric("Personal workspaces", len(tenants) - len(orgs))
c3.metric("People", sum(t["members"] for t in tenants))

st.dataframe(pd.DataFrame([{"Name": t["name"], "Id": t["slug"], "Kind": t["kind"].title(),
                            "Currency": t["base_currency"], "Members": t["members"]} for t in tenants]),
             hide_index=True, width="stretch")

with st.form("new_tenant", clear_on_submit=True):
    st.markdown("**New organisation**")
    a, b, c = st.columns([2, 1.3, 1])
    name = a.text_input("Name", max_chars=200, placeholder="e.g. Osprey Ltd")
    slug = b.text_input("Short id", max_chars=64, placeholder="osprey", help="Letters, digits and dashes.")
    ccy = c.selectbox("Base currency", CCYS)
    d, i, e = st.columns([1.3, 2, 1.7])
    domain = d.text_input("Email domain (optional)", placeholder="osprey.example")
    issuer = i.text_input("Sign-in provider issuer (with a domain)", placeholder="https://login.example.com/")
    admin = e.text_input("First Tenant Admin's email (optional)", placeholder="it-lead@osprey.example",
                         help="Invited as Tenant Admin; they take over on their first sign-in.")
    if st.form_submit_button("Create organisation", type="primary"):
        try:
            t = repo.create_tenant({"name": name, "slug": slug, "base_currency": ccy, "domain": domain or None,
                                    "issuer": issuer or None, "admin_email": admin or None})
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
        else:
            st.toast(f"{t['name']} created", icon="🏢")
            st.rerun()
