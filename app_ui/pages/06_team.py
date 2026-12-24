"""Team page (Manager / Auditor and up, organisation workspaces; ADR-18): skills, development, budgets, audit packs."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app_ui.components.widgets import badge, empty_state, money, num
from app_ui.data.cpe_view import audit_pack
from app_ui.data.repository import get_repo
from backend.domain import development as dev
from backend.domain.team import ROLE_LABELS

repo = get_repo()
profile = repo.get_profile()
today = repo.today

st.title("Team")
st.caption(f"{profile.get('tenant_name')} · you are {badge(ROLE_LABELS.get(profile['role'], profile['role']), 'blue')}"
           " · what your colleagues learn, what it costs, and CPE audit packs.")

try:
    members = repo.team_members()
    cost_centers = repo.list_cost_centers()
except PermissionError as exc:
    st.error(str(exc), icon=":material/lock:")
    st.stop()
except KeyError:
    st.info("Team views are for organisation workspaces.", icon=":material/group_off:")
    st.stop()

cc_label = {c["id"]: f"{c['code']} · {c['name']}" for c in cost_centers}
skills_tab, dev_tab, budget_tab, audit_tab = st.tabs(["Skill matrix", "Development", "Budgets", "Audit packs"],
                                                     key="team_tabs")

# ---- skill matrix ------------------------------------------------------------------------------
with skills_tab:
    pick = st.segmented_control("Cost center", ["all", *cc_label], default="all", key="team_cc",
                                format_func=lambda k: "Everyone" if k == "all" else cc_label[k]) or "all"
    matrix = repo.team_skill_matrix(None if pick == "all" else pick)
    if not matrix["rows"]:
        empty_state("Nobody in this cost center yet.", "Assign people on the Organisation page.")
    else:
        rows = []
        for r in matrix["rows"]:
            m = r["member"]
            rows.append({"Member": m["display_name"], "Cost center": m.get("cost_center") or "—",
                         **{a: r["hours"].get(a) for a in matrix["areas"]},
                         "Total hours": r["total"], "Active credentials": r["credentials"]})
        top = max((r["total"] for r in matrix["rows"]), default=0) or 1
        st.dataframe(
            pd.DataFrame(rows), hide_index=True, width="stretch",
            column_config={
                **{a: st.column_config.NumberColumn(a, format="%.1f h", help=f"Finished hours in {a}")
                   for a in matrix["areas"]},
                "Total hours": st.column_config.ProgressColumn("Total hours", format="%.1f h", min_value=0,
                                                               max_value=float(top)),
                "Active credentials": st.column_config.ListColumn("Active credentials"),
            },
        )
        st.caption("Hours count finished roadmap items only: real effort when logged, otherwise the planned "
                   "duration. \"None\" means no finished work in that area.")

# ---- development (ADR-26) ------------------------------------------------------------------------
with dev_tab:
    pick = st.segmented_control("Cost center", ["all", *cc_label], default="all", key="team_dev_cc",
                                format_func=lambda k: "Everyone" if k == "all" else cc_label[k]) or "all"
    rows = []
    for m in repo.team_development(None if pick == "all" else pick):
        for i in m["items"]:
            skill = i["kind"] == "skill"
            now = "Not assessed" if skill and i["current_level"] is None else (
                dev.LEVEL_LABELS[i["current_level"]] if skill else dev.STATE_LABELS[i["practice_state"]])
            rows.append({"Member": m["member"]["display_name"], "Perspective": dev.PERSPECTIVE_LABELS[i["perspective"]],
                         "Skill or practice": i["title"], "Area": i["knowledge_area"] or "—", "Now": now,
                         "Target": dev.LEVEL_LABELS[i["target_level"]] if skill else i["frequency"] or "Regularly",
                         "Levels to go": dev.gap(i), "Achieved": i["achieved_on"]})
    if not rows:
        empty_state("Nobody has shared a development item yet.",
                    "Each person decides which of their items managers can see.")
    else:
        st.dataframe(pd.DataFrame(rows).astype({"Levels to go": "Int64"}), hide_index=True, width="stretch")
    st.caption("Only items that people chose to share. Their notes and everything else on their plan stay private.")

# ---- budgets --------------------------------------------------------------------------------------
with budget_tab:
    year = st.selectbox("Year", [today.year - 1, today.year, today.year + 1], index=1, key="team_year")
    rows = repo.team_budget(year)
    if not rows:
        empty_state("No cost centers yet.", "A Tenant Admin adds them on the Organisation page.")
    STATE = {"ok": ("On budget", "green"), "near": ("Near the limit", "orange"), "over": ("Over budget", "red")}
    cols = st.columns(min(3, max(1, len(rows))))
    for i, b in enumerate(rows):
        label, color = STATE[b["state"]]
        with cols[i % len(cols)], st.container(border=True):
            st.markdown(f"**{b['code']}** · {b['name']}  \n{badge(label, color)} "
                        f":gray[{b['members']} member{'s' if b['members'] != 1 else ''}]")
            st.metric("Spent", money(b["spent"], b["currency"]),
                      f"{money(b['remaining'], b['currency'])} left" if b["budget"] else None,
                      delta_color="normal" if b["remaining"] >= 0 else "inverse")
            st.progress(min(1.0, b["pct"]), text=f"{b['pct']:.0%} of {money(b['budget'], b['currency'])}"
                        if b["budget"] else "No budget")
    if rows:
        st.caption(f"Employer-funded costs of {year} roadmap items, converted to {rows[0]['currency']} at the "
                   "current rates. Personal and free items are not counted.")

# ---- audit packs ------------------------------------------------------------------------------------
with audit_tab:
    st.markdown("Build the CPE audit pack for a colleague: their claims as CSV plus every evidence file. "
                "**Each export is recorded in the organisation's audit log.**")
    with_cycles = [m for m in members if m["cycles"]]
    if not with_cycles:
        empty_state("Nobody tracks a CPE cycle yet.")
    else:
        c1, c2, c3 = st.columns([2, 1.2, 1], vertical_alignment="bottom")
        who = c1.selectbox("Member", with_cycles, format_func=lambda m: m["display_name"], key="audit_member")
        period = c2.selectbox("Cycle", who["cycle_periods"], key="audit_cycle",
                              format_func=lambda c: f"{c['credential']} · {c['start']} → {c['end']}")
        cred = period["credential"]
        if c3.button("Prepare pack", type="primary", icon=":material/folder_zip:"):
            try:
                bundle = repo.member_audit_bundle(who["id"], cred, period["start"])
            except KeyError:
                st.error("That cycle no longer exists.")
            else:
                pack = audit_pack(cred, bundle["entries"], bundle["evidence"],
                                  lambda fid, mid=who["id"]: repo.member_evidence_payload(mid, fid))
                st.session_state.team_pack = {"name": f"{who['display_name']}_{cred}_cpe_audit_{today:%Y%m%d}.zip",
                                              "data": pack, "claims": len(bundle["entries"]),
                                              "credits": sum(float(e["credits"]) for e in bundle["entries"]),
                                              "files": len(bundle["evidence"]), "for": (who["id"], cred, period["start"])}
        pack = st.session_state.get("team_pack")
        if pack and pack["for"] == (who["id"], cred, period["start"]):
            st.success(f"{pack['claims']} claims · {num(pack['credits'])} CPE · {pack['files']} evidence files",
                       icon=":material/task_alt:")
            st.download_button("Download audit pack (.zip)", pack["data"], file_name=pack["name"].replace(" ", "_"),
                               mime="application/zip", icon=":material/download:")
