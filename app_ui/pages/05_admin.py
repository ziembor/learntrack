from __future__ import annotations

import time
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from app_ui.components.sources import manage_sources, sources_table
from app_ui.components.widgets import STATE_COLORS, badge, money, num, parse_date
from app_ui.data.jobs_view import job_status
from app_ui.data.repository import data_mode, get_repo
from app_ui.data.settings_view import DEFAULT_FEE, convert, new_cycle, next_amf_due, requirement_text
from backend.domain.cpe_rules import PROFILES
from backend.domain.enums import Currency
from backend.domain.team import ROLE_LABELS

repo = get_repo()
profile = repo.get_profile()
today = repo.today
CCYS = [c.value for c in Currency]

st.title("Settings")
st.caption("Your profile, the CPE cycles you track, your learning sources, currencies, and your data.")

profile_tab, cycles_tab, sources_tab, money_tab, data_tab = st.tabs(
    ["Profile", "CPE cycles", "Learning sources", "Currency & rates", "Your data"], key="settings_tabs")

# ---- profile ------------------------------------------------------------------
with profile_tab:
    left, right = st.columns([3, 2], gap="large")
    with left, st.form("profile"):
        name = st.text_input("Display name", value=profile["display_name"], max_chars=200)
        headline = st.text_input("Role or headline", value=profile.get("headline") or "", max_chars=200,
                                 placeholder="e.g. Security engineer, cloud and identity")
        corporate = profile.get("tenant_kind") == "corporate"
        base = st.radio("Base currency", CCYS, index=CCYS.index(profile["base_currency"]), horizontal=True,
                        disabled=corporate,
                        help=(f"Set for everyone at {profile.get('tenant_name')} by its Tenant Admin."
                              if corporate else
                              "Every cost keeps its original currency. Totals are shown in this one."))
        if st.form_submit_button("Save profile", type="primary"):
            if not name.strip():
                st.error("The display name cannot be empty.")
            else:
                repo.update_profile(display_name=name.strip(), headline=headline.strip(), base_currency=base)
                st.toast("Profile saved", icon="💾")
                st.rerun()
    with right, st.container(border=True):
        st.markdown(f"**{profile['display_name']}**")
        if profile.get("headline"):
            st.caption(profile["headline"])
        bodies = profile.get("bodies") or []
        st.markdown(f"Base currency {badge(profile['base_currency'], 'blue')}  \n"
                    f"Certifying bodies {' '.join(badge(b, 'gray') for b in bodies) if bodies else ':gray[none]'}")
        if repo.auth_mode != "oidc":
            st.caption("Demo mode: the user is picked in the sidebar. With an OIDC provider configured, people "
                       "sign in with their organisation account instead (see README).")

# ---- CPE cycles -----------------------------------------------------------------
BODY_NOTES = {
    "ISC2": "Cycle length and fee follow your membership type.",
    "ISACA": "ISACA counts calendar years: cycles start on 1 January. Fees are billed yearly, due 31 December.",
    "PMI": "PMI renews once per 3-year cycle. After the cycle ends there is a 12-month suspension period.",
}


@st.dialog("Add a CPE cycle")
def add_cycle_dialog(existing: list[dict]) -> None:
    body = st.segmented_control("Certifying body", list(PROFILES), default="ISC2", key="nc_body")
    body = body or "ISC2"
    p = PROFILES[body]
    st.caption(BODY_NOTES[body])
    cert = st.selectbox("Certification", list(p.certifications), key=f"nc_cert_{body}")
    ends = [parse_date(c["end"]) for c in existing if c["credential"] == cert]
    follows_on = max(ends) + timedelta(days=1) if ends else None
    if follows_on:
        st.caption(f"You already track {cert}. The next cycle starts on {follows_on:%d %b %Y}, the day after the last one "
                   "ends. Credits that roll over are carried in automatically.")
    c1, c2 = st.columns(2)
    if len(p.memberships) > 1:
        membership = c1.selectbox("Membership", list(p.memberships), key="nc_membership",
                                  format_func=lambda m: p.tier_labels.get(m, m))
    else:
        membership = p.memberships[0]
        c1.text_input("Requirement tier", value=p.tier_labels.get(p.tier(cert), ""), disabled=True,
                      help="Follows the certification.")
    start = c2.date_input("Cycle starts", value=follows_on or date(today.year, 1, 1), format="YYYY-MM-DD",
                          max_value=max(today, follows_on or today), key=f"nc_start_{cert}")
    st.markdown(f":material/rule: {requirement_text(body, cert, membership)}")
    fee_default = float(DEFAULT_FEE.get(body, {}).get(membership, 0))
    fee = st.number_input(f"{p.fee_label.capitalize()} (USD)", min_value=0.0, value=fee_default, step=5.0,
                          key=f"nc_fee_{body}_{membership}",
                          help="Suggested amount only. Check your invoice: members and non-members pay differently.")
    also_cred = st.checkbox("Also add it to my credentials, or move its expiry date to the end of this cycle", value=True,
                            key="nc_cred")
    if st.button("Add cycle", type="primary", key="nc_add"):
        cycle, credential = new_cycle(body, cert, membership, start, fee)
        try:
            repo.add_cycle(cycle)
        except ValueError as exc:
            st.error(str(exc))
            return
        if also_cred:
            have = next((c for c in repo.list_credentials() if c["cert_id"] == cert), None)
            if have is None:
                repo.add_credential(credential)
            elif not have.get("expires") or have["expires"] < cycle["end"]:
                repo.update_credential(have["id"], expires=cycle["end"])
        if body not in (profile.get("bodies") or []):
            repo.update_profile(bodies=[*(profile.get("bodies") or []), body])
        st.toast(f"Added {cert} cycle {cycle['start']} – {cycle['end']}", icon="✅")
        st.rerun()


with cycles_tab:
    cycles = repo.cycle_summary()
    top_l, top_r = st.columns([4, 1.3], vertical_alignment="center")
    top_l.caption("A CPE cycle keeps an ISC2, ISACA or PMI certification valid: earn the credits (PMI calls them "
                  "PDUs) and pay the maintenance or renewal fee.")
    if top_r.button("Add cycle", icon=":material/add:", type="primary", width="stretch"):
        add_cycle_dialog([c for c, _, _ in cycles])
    if not cycles:
        st.info("No CPE cycles yet. Add one for each certification you keep valid with CPE.", icon=":material/info:")
    for c, prog, _roll in cycles:
        key = f"{c['credential']}_{c['start']}"
        rules = PROFILES.get(c.get("body") or "ISC2", PROFILES["ISC2"])
        tier_label = c["membership"] if len(rules.memberships) > 1 else rules.tier_labels.get(rules.tier(c["credential"]), "")
        fee_name = rules.fee_label.capitalize()
        with st.container(border=True):
            head = (f"**{c['credential']}** · {c['body']} {tier_label} · "
                    f"{parse_date(c['start']):%d %b %Y} – {parse_date(c['end']):%d %b %Y}")
            head += f" {badge(prog.state, STATE_COLORS[prog.state])}"
            if c["phase"] != "current":
                head += f" {badge(c['phase'], 'gray')}"
            st.markdown(head)
            left_text = f"{prog.days_left} days left" if prog.days_left >= 0 else "ended"
            carried = f" · {num(prog.carried_in)} carried over" if prog.carried_in else ""
            st.progress(prog.pct, text=f"{num(prog.counted_total)} of {num(prog.required_total)} {rules.unit} · "
                                       f"{left_text}{carried}")
            due = parse_date(c.get("amf_due"))
            fee = money(c["amf_amount"], c["amf_currency"])
            a1, a2 = st.columns([3, 2], vertical_alignment="center")
            if c.get("amf_paid"):
                a1.markdown(f":green[:material/check_circle:] {fee_name} {fee} paid"
                            + (f" (was due {due:%d %b %Y})" if due else ""))
                if a2.button("Undo", key=f"amf_undo_{key}", type="tertiary"):
                    repo.update_cycle(c["credential"], start=c["start"], amf_paid=False)
                    st.rerun()
            elif due:
                days = (due - today).days
                tone = "red" if days < 0 or days <= 30 else ("orange" if days <= 90 else "gray")
                when = f"overdue by {-days} days" if days < 0 else f"due in {days} days"
                a1.markdown(f":{tone}[:material/payments:] {fee_name} **{fee}** {when} "
                            f"({due:%d %b %Y})")
                nxt = next_amf_due(c)
                if a2.button("Mark as paid", key=f"amf_pay_{key}", icon=":material/done:",
                             width="stretch",
                             help=f"Next fee will be due {nxt}." if nxt else "This was the last fee of the cycle."):
                    if nxt:
                        # Paying rolls the reminder forward: the next year's fee becomes the open one.
                        repo.update_cycle(c["credential"], start=c["start"], amf_due=nxt, amf_paid=False)
                        st.toast(f"{c['credential']} fee paid. Next one due {nxt}.", icon="✅")
                    else:
                        repo.update_cycle(c["credential"], start=c["start"], amf_paid=True)
                        st.toast(f"{c['credential']} fee paid.", icon="✅")
                    st.rerun()
            else:
                a1.caption("No maintenance fee date set.")

# ---- currency & rates -------------------------------------------------------------
# ---- learning sources (ADR-20) ----------------------------------------------------
with sources_tab:
    st.caption("Where you learn: pick one for each activity on the roadmap. Your own list is yours to change. "
               "The platform list and your organisation's list are read-only here.")
    manage_sources("own_src", repo.list_own_providers(), repo.save_own_provider, repo.delete_own_provider,
                   empty="You have no learning sources of your own yet.")
    shared = repo.list_providers()
    org_list = [p for p in shared if p["scope"] == "tenant"]
    if org_list:
        st.markdown(f"**{profile.get('tenant_name') or 'Organisation'} list** (read-only)")
        sources_table(org_list)
    st.markdown("**Platform list** (read-only)")
    sources_table([p for p in shared if p["scope"] == "platform"])

with money_tab:
    fx = repo.fx_info()
    rates = fx["rates"]
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.markdown("**Exchange rates**")
        st.caption(f"{fx['source']}, as of {fx['as_of']}. "
                   + ("Demo rates: they are not fetched in the prototype." if data_mode() == "mock" else
                      "Refreshed automatically every working day after the ECB publishes (about 16:00 CET)."))
        st.dataframe(pd.DataFrame([{"Currency": k, "Per 1 EUR": float(v)} for k, v in rates.items()]),
                     hide_index=True, width="stretch",
                     column_config={"Per 1 EUR": st.column_config.NumberColumn(format="%.4f")})
        colour, line = job_status(repo.last_fx_sync())
        st.markdown(f":{colour}[:material/sync:] {line}")
        if st.button("Refresh rates now", icon=":material/refresh:",
                     help="Queues a background job that fetches today's ECB reference rates."):
            job = repo.refresh_fx()
            with st.spinner("Waiting for the background worker…"):
                deadline = time.monotonic() + 15
                while job["status"] in ("queued", "running") and time.monotonic() < deadline:
                    time.sleep(0.5)
                    job = repo.get_job(job["id"])
            if job["status"] in ("queued", "running"):
                st.toast("Refresh queued. Is the worker running? (uv run python -m backend.worker)", icon="⏳")
            elif job["status"] == "done":
                st.toast("Exchange rates refreshed", icon="💱")
            st.rerun()
    with right, st.container(border=True):
        st.markdown("**Quick converter**")
        c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
        amount = c1.number_input("Amount", min_value=0.0, value=100.0, step=10.0)
        src = c2.selectbox("From", CCYS, index=CCYS.index("USD") if "USD" in CCYS else 0)
        dst = c3.selectbox("To", CCYS, index=CCYS.index(profile["base_currency"]))
        st.markdown(f"### {money(float(convert(amount, src, dst, rates)), dst)}")
        st.caption(f"{amount:,.2f} {src} at {fx['as_of']} rates. Your base currency is "
                   f"{profile['base_currency']}; change it on the Profile tab.")

# ---- your data ----------------------------------------------------------------------
with data_tab:
    counts = {
        "Roadmap items": len(repo.list_activities()),
        "Credentials": len(repo.list_credentials()),
        "CPE claims": len(repo.list_cpe_entries()),
        "Evidence files": len(repo.list_evidence()),
    }
    cols = st.columns(len(counts))
    for col, (label, n) in zip(cols, counts.items(), strict=True):
        col.metric(label, n, border=True)

    mode = data_mode()
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        st.markdown("**Export**")
        st.caption("Everything in your workspace as one JSON file: profile, roadmap, credentials, cycles, CPE claims "
                   "and the list of evidence files (file contents are in the CPE audit pack).")
        st.download_button("Download my data (.json)", repo.export_json,
                           file_name=f"learntrack_{repo.persona_id}_{today:%Y%m%d}.json", mime="application/json",
                           icon=":material/download:", type="primary")
    if repo.auth_mode == "oidc":
        with right, st.container(border=True):
            st.markdown("**Account**")
            st.caption(f"Signed in as **{profile.get('email') or profile.get('display_name') or 'you'}**. "
                       "Your workspace is saved in PostgreSQL. Deleting an account is not available yet.")
    else:
        with right, st.container(border=True):
            st.markdown("**Start over**")
            st.caption("Discard your changes and reload this demo user's sample data."
                       + (" Your edits only live in this browser session." if mode == "mock"
                          else " This rewrites the demo user's data in PostgreSQL."))
            with st.popover("Reset demo data…", icon=":material/restart_alt:"):
                st.markdown("**Discard all your changes?** This cannot be undone.")
                confirmed = st.button("Yes, reset", type="primary", icon=":material/restart_alt:")
            if confirmed:
                repo.reset()
                st.toast("Demo data reloaded", icon="🔄")
                st.rerun()
    st.caption(f"Data source: **{'demo fixtures in this browser session' if mode == 'mock' else 'LearnTrack API'}** "
               f"(`LEARNTRACK_DATA={mode}`).")

    if profile.get("tenant_kind") == "corporate":
        st.divider()
        st.caption(f"You are a **{ROLE_LABELS.get(profile.get('role'), profile.get('role'))}** at "
                   f"**{profile.get('tenant_name')}**. Your learning data is visible to your organisation's Managers "
                   "and Auditors (skill matrix, budgets, CPE audit packs); every audit export is logged.")
