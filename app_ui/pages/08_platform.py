"""Platform page (Platform Admin; ADR-18): every tenant, and creating organisation tenants."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app_ui.components.sources import manage_sources
from app_ui.components.widgets import badge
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

# ---- email domains (ADR-24) ----------------------------------------------------------------------------
claims = repo.list_domain_claims()
waiting = sum(not d["approved"] for d in claims)
st.markdown("### Email domains")
st.caption("An approved domain joins new users with a verified email there to the organisation, where its managers see "
           "their learning data. Approve one only if the organisation owns it, never a public mail service."
           + (f" **{waiting} waiting.**" if waiting else ""))
for d in claims:
    c1, c2, c3 = st.columns([5, 1.2, 1.2], vertical_alignment="center")
    c1.markdown(f"**@{d['domain']}** · {d['tenant']} "
                f"{badge('active', 'green') if d['approved'] else badge('waiting for approval', 'orange')}  \n"
                f"`{d['issuer']}`")
    try:
        if not d["approved"] and c2.button("Approve", key=f"dom_ok_{d['id']}", type="primary"):
            repo.approve_domain(d["id"])
            st.toast(f"@{d['domain']} approved", icon="✅")
            st.rerun()
        if c3.button("Withdraw" if d["approved"] else "Refuse", key=f"dom_no_{d['id']}",
                     help="People who already joined stay members."):
            repo.reject_domain(d["id"])
            st.toast(f"@{d['domain']} removed")
            st.rerun()
    except (ValueError, KeyError) as exc:
        st.error(str(exc).strip("'\""))
if not claims:
    st.caption(":gray[No organisation has claimed a domain.]")

# ---- platform learning sources (ADR-20): the list every workspace sees ---------------------------------
st.markdown("### Platform learning sources")
st.caption("Shown to every workspace on this installation. The starting list comes with the database; changes "
           "here are not in the audit log yet (where platform changes are recorded is still open).")
platform_sources = repo.list_platform_providers()
manage_sources("platform_src", platform_sources, repo.save_platform_provider, repo.delete_platform_provider,
               empty="No platform learning sources.")
