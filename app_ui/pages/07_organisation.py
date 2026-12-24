"""Organisation page (Tenant Admin; ADR-18): members and roles, cost centers, sign-in, currency, audit log."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from app_ui.components.sources import manage_sources
from app_ui.components.widgets import badge, empty_state, money
from app_ui.data.org_view import NONE, member_changes
from app_ui.data.repository import get_repo
from backend.domain.enums import Currency
from backend.domain.team import ROLE_LABELS, ROLES

repo = get_repo()
profile = repo.get_profile()
CCYS = [c.value for c in Currency]

st.title("Organisation")
st.caption(f"{profile.get('tenant_name')} · members and roles, cost centers, who may join, and the audit log.")

try:
    members = repo.team_members()
    cost_centers = repo.list_cost_centers()
    domains = repo.list_domains()
    sources = repo.list_tenant_providers()
except PermissionError as exc:
    st.error(str(exc), icon=":material/lock:")
    st.stop()
except KeyError:
    st.info("Organisation settings are for organisation workspaces.", icon=":material/group_off:")
    st.stop()


def attempt(action, success: str) -> None:
    """Run a write; show the API's reason when it is refused, otherwise toast and rerun."""
    try:
        action()
    except (ValueError, PermissionError, KeyError) as exc:
        st.error(str(exc).strip("'\""), icon=":material/error:")
    else:
        st.toast(success, icon="✅")
        st.rerun()


members_tab, cc_tab, sources_tab, signin_tab, ccy_tab, log_tab = st.tabs(
    ["Members", "Cost centers", "Learning sources", "Sign-in & invites", "Currency", "Audit log"], key="org_tabs")

# ---- members ---------------------------------------------------------------------------------------
with members_tab:
    cc_codes = {c["id"]: c["code"] for c in cost_centers}
    frame = pd.DataFrame([{"id": m["id"], "Member": m["display_name"], "Email": m["email"],
                           "Role": ROLE_LABELS[m["role"]], "Cost center": m.get("cost_center") or NONE,
                           "CPE cycles": ", ".join(m["cycles"])} for m in members])
    edited = st.data_editor(
        frame, hide_index=True, width="stretch", key="org_members", disabled=["Member", "Email", "CPE cycles"],
        column_order=["Member", *(["Email"] if any(m["email"] for m in members) else []), "Role", "Cost center",
                      "CPE cycles"],
        column_config={
            "Role": st.column_config.SelectboxColumn("Role", options=[ROLE_LABELS[r] for r in ROLES], required=True),
            "Cost center": st.column_config.SelectboxColumn("Cost center", options=[NONE, *cc_codes.values()],
                                                            required=True),
        },
    )
    changes = member_changes(frame.to_dict("records"), edited.to_dict("records"),
                             {v: k for k, v in ROLE_LABELS.items()}, {v: k for k, v in cc_codes.items()})
    c1, c2 = st.columns([1, 3], vertical_alignment="center")
    if c1.button(f"Save {len(changes)} change{'s' if len(changes) != 1 else ''}", type="primary",
                 disabled=not changes, icon=":material/save:"):
        def save() -> None:
            for member_id, kw in changes:
                repo.update_member(member_id, **kw)
        attempt(save, "Members updated")
    c2.caption("Managers / Auditors see the team views; Tenant Admins also manage this page. "
               "Every change is recorded in the audit log.")
    names = {m["id"]: m["display_name"] for m in members}
    with st.popover("Remove a member", icon=":material/person_remove:"):
        leaver = st.selectbox("Member", list(names), index=None, format_func=names.get, placeholder="Choose a person")
        st.caption("They are signed out and keep their learning data in a personal workspace. Managers here no longer "
                   "see it, so download any CPE audit pack you need first.")
        if st.button("Remove from the organisation", type="primary", disabled=leaver is None):
            attempt(lambda: repo.remove_member(leaver), "Member removed")

# ---- cost centers -----------------------------------------------------------------------------------
with cc_tab:
    if cost_centers:
        st.dataframe(pd.DataFrame([{"Code": c["code"], "Name": c["name"],
                                    "Annual budget": money(c["annual_budget"], c["currency"]),
                                    "Members": sum(1 for m in members if m.get("cost_center_id") == c["id"])}
                                   for c in cost_centers]), hide_index=True, width="stretch")
    else:
        empty_state("No cost centers yet.", "Add one below; budgets on the Team page are tracked per cost center.")
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Add or change a cost center**")
        target = st.selectbox("Cost center", [None, *cost_centers], key="cc_target",
                              format_func=lambda c: "New cost center" if c is None else f"{c['code']} · {c['name']}")
        t = target or {}
        with st.form(f"cc_form_{t.get('id', 'new')}", clear_on_submit=target is None):
            code = st.text_input("Code", value=t.get("code", ""), max_chars=32, placeholder="e.g. SEC")
            name = st.text_input("Name", value=t.get("name", ""), max_chars=200, placeholder="e.g. Security team")
            a, b = st.columns([2, 1])
            amount = a.number_input("Annual budget", min_value=0.0, step=500.0, value=t.get("annual_budget"),
                                    placeholder="e.g. 9000")
            ccy = b.selectbox("Currency", CCYS, index=CCYS.index(t.get("currency", profile["base_currency"])))
            if st.form_submit_button("Save cost center", type="primary"):
                rec = {"id": t.get("id"), "code": code, "name": name, "annual_budget": amount or 0, "currency": ccy}
                attempt(lambda: repo.save_cost_center(rec), f"Cost center {code.strip().upper()} saved")
    with right:
        st.markdown("**Remove a cost center**")
        gone = st.selectbox("Cost center to remove", cost_centers, index=None, placeholder="Pick one",
                            format_func=lambda c: f"{c['code']} · {c['name']}", key="cc_remove")
        st.caption("Its members become unassigned. Past spend is not deleted.")
        if st.button("Remove", disabled=gone is None, icon=":material/delete:"):
            attempt(lambda: repo.delete_cost_center(gone["id"]), f"Cost center {gone['code']} removed")

# ---- learning sources (ADR-20): the organisation's list, shown to its members ---------------------------
with sources_tab:
    st.caption("Learning sources for everyone at this organisation, next to the platform list. Members can add "
               "their own in Settings. Every change is recorded in the audit log.")
    manage_sources("org_src", sources, repo.save_tenant_provider, repo.delete_tenant_provider,
                   empty="No organisation learning sources yet.")

# ---- sign-in: domains and invites --------------------------------------------------------------------
with signin_tab:
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("#### Email domains")
        st.caption("Someone signing in for the first time with a **verified** email at one of these domains, from "
                   "the named sign-in provider, joins as a Learner. Others get a personal workspace. A new domain works once the "
                   "Platform Admin has approved it.")
        for d in domains:
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.markdown(f"**@{d['domain']}** {badge('active', 'green') if d['approved'] else badge('waiting for approval', 'orange')}"
                        f"  \n`{d['issuer']}`")
            if c2.button("", key=f"rm_dom_{d['id']}", icon=":material/delete:", help=f"Remove @{d['domain']}"):
                attempt(lambda d=d: repo.delete_domain(d["id"]), f"@{d['domain']} removed")
        if not domains:
            st.caption(":gray[No domains: only invited people can join.]")
        with st.form("domain_form", clear_on_submit=True):
            dom = st.text_input("Domain", placeholder="example.com")
            iss = st.text_input("Sign-in provider (issuer URL)", placeholder="https://login.microsoftonline.com/<tenant>/v2.0",
                                help="Pinning the issuer stops another provider from vouching for your domain.")
            if st.form_submit_button("Add domain"):
                attempt(lambda: repo.add_domain(dom, iss), f"@{dom.strip().lower()} sent for approval")
    with right:
        st.markdown("#### Invites")
        st.caption("An invite lets one person join with a chosen role, whatever their email domain. They are "
                   "asked at sign-in and can decline. Their email must be verified by the sign-in provider.")
        for inv in repo.list_invites():
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.markdown(f"**{inv['email']}** {badge(ROLE_LABELS[inv['role']], 'blue')} "
                        f"{badge('joined', 'green') if inv['used'] else badge('declined', 'red') if inv['declined'] else badge('pending', 'gray')}")
            if c2.button("", key=f"rm_inv_{inv['id']}", icon=":material/delete:", help="Withdraw this invite"):
                attempt(lambda inv=inv: repo.delete_invite(inv["id"]), f"Invite for {inv['email']} removed")
        with st.form("invite_form", clear_on_submit=True):
            email = st.text_input("Email", placeholder="name@example.com")
            role = st.selectbox("Role", ROLES, format_func=ROLE_LABELS.get)
            if st.form_submit_button("Invite"):
                attempt(lambda: repo.add_invite(email, role), f"Invited {email.strip().lower()}")

# ---- currency ------------------------------------------------------------------------------------------
with ccy_tab:
    st.markdown(f"Everyone at {profile.get('tenant_name')} sees totals and budgets in "
                f"{badge(profile['base_currency'], 'blue')}. Each cost keeps its own currency.")
    with st.form("org_ccy"):
        new = st.radio("Organisation base currency", CCYS, index=CCYS.index(profile["base_currency"]), horizontal=True)
        if st.form_submit_button("Save currency", type="primary"):
            if new == profile["base_currency"]:
                st.info("No change.")
            else:
                attempt(lambda: repo.set_tenant_currency(new), f"Base currency is now {new}")

# ---- audit log -------------------------------------------------------------------------------------------
ACTIONS = {"member.join": "Joined", "member.update": "Member changed", "audit.export": "Audit pack exported",
           "cost_center.create": "Cost center added", "cost_center.update": "Cost center changed",
           "cost_center.delete": "Cost center removed", "domain.add": "Domain added", "domain.remove": "Domain removed",
           "domain.approve": "Domain approved", "domain.reject": "Domain refused or withdrawn",
           "invite.add": "Invited", "invite.remove": "Invite withdrawn", "tenant.currency": "Currency changed",
           "tenant.create": "Organisation created", "learning_source.create": "Learning source added",
           "learning_source.update": "Learning source changed", "learning_source.archive": "Learning source archived",
           "learning_source.delete": "Learning source removed"}
with log_tab:
    events = repo.list_audit_events()
    names = {m["id"]: m["display_name"] for m in members}
    if not events:
        empty_state("Nothing recorded yet.", "Role changes, invites, domain changes and audit exports appear here.")
    else:
        def detail(e: dict) -> str:
            before, after = e.get("before") or {}, e.get("after") or {}
            changed = [f"{k}: {before.get(k)} → {after.get(k)}" for k in after if before and before.get(k) != after.get(k)]
            return "; ".join(changed) if changed else json.dumps(after or before, default=str)[:120]

        def about(e: dict) -> str:
            state = e.get("after") or e.get("before") or {}
            return (names.get(e["target_id"]) or state.get("email") or state.get("domain") or state.get("code")
                    or state.get("name")
                    or e["target_id"] or "")

        st.dataframe(pd.DataFrame([{"When": e["at"][:19].replace("T", " "), "Who": e["actor"],
                                    "What": ACTIONS.get(e["action"], e["action"]),
                                    "About": about(e),
                                    "Details": detail(e)} for e in events]),
                     hide_index=True, width="stretch")
        st.caption("The log is append-only: in the API's database a trigger refuses to change or delete entries. "
                   "Times are UTC.")
