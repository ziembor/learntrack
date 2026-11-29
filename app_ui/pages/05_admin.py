from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from app_ui.components.widgets import STATE_COLORS, badge, money, num, parse_date
from app_ui.data.repository import data_mode, get_repo
from app_ui.data.settings_view import ISC2_CERTS, convert, new_isc2_cycle, next_amf_due
from backend.domain.enums import Currency

repo = get_repo()
profile = repo.get_profile()
today = repo.today
CCYS = [c.value for c in Currency]

st.title("Settings")
st.caption("Your profile, the CPE cycles you track, currencies, and your data.")

profile_tab, cycles_tab, money_tab, data_tab = st.tabs(["Profile", "CPE cycles", "Currency & rates", "Your data"])

# ---- profile ------------------------------------------------------------------
with profile_tab:
    left, right = st.columns([3, 2], gap="large")
    with left, st.form("profile"):
        name = st.text_input("Display name", value=profile["display_name"], max_chars=200)
        headline = st.text_input("Role or headline", value=profile.get("headline") or "", max_chars=200,
                                 placeholder="e.g. Security engineer, cloud and identity")
        base = st.radio("Base currency", CCYS, index=CCYS.index(profile["base_currency"]), horizontal=True,
                        help="Every cost keeps its original currency. Totals are shown in this one.")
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
        st.caption("Sign-in with your organisation account (Microsoft Entra and others) arrives in a later phase. "
                   "Until then the demo user is picked in the sidebar.")

# ---- CPE cycles -----------------------------------------------------------------
@st.dialog("Add a CPE cycle")
def add_cycle_dialog(existing: set[str]) -> None:
    st.caption("For an ISC2 certification. The cycle length, CPE requirement and maintenance fee follow the "
               "membership type.")
    with st.form("new_cycle", border=False):
        free = [c for c in ISC2_CERTS if c not in existing]
        cert = st.selectbox("Certification", free)
        c1, c2 = st.columns(2)
        membership = c1.selectbox("Membership", ["member", "associate"],
                                  help="Members: 3-year cycle. Associates: 1-year cycle.")
        start = c2.date_input("Current cycle started", value=date(today.year, 1, 1), format="YYYY-MM-DD",
                              max_value=today)
        also_cred = st.checkbox("Also add it to my credentials", value=True)
        if st.form_submit_button("Add cycle", type="primary"):
            cycle, credential = new_isc2_cycle(cert, membership, start)
            repo.add_cycle(cycle)
            if also_cred and not any(c["cert_id"] == cert for c in repo.list_credentials()):
                repo.add_credential(credential)
            if "ISC2" not in (profile.get("bodies") or []):
                repo.update_profile(bodies=[*(profile.get("bodies") or []), "ISC2"])
            st.toast(f"Added {cert} cycle {cycle['start']} – {cycle['end']}", icon="✅")
            st.rerun()


with cycles_tab:
    summary = {rec["credential"]: (prog, roll) for rec, prog, roll in repo.cycle_summary()}
    cycles = repo.list_cycles()
    top_l, top_r = st.columns([4, 1.3], vertical_alignment="center")
    top_l.caption("A CPE cycle keeps an ISC2 certification valid: earn the credits and pay the annual maintenance "
                  "fee (AMF) each year.")
    if top_r.button("Add cycle", icon=":material/add:", type="primary", width="stretch"):
        add_cycle_dialog({c["credential"] for c in cycles})
    if not cycles:
        st.info("No CPE cycles yet. Add one for each ISC2 certification you hold.", icon=":material/info:")
    for c in cycles:
        prog, _roll = summary.get(c["credential"], (None, None))
        with st.container(border=True):
            head = (f"**{c['credential']}** · {c['body']} {c['membership']} · "
                    f"{parse_date(c['start']):%d %b %Y} – {parse_date(c['end']):%d %b %Y}")
            if prog:
                head += f" {badge(prog.state, STATE_COLORS[prog.state])}"
            st.markdown(head)
            if prog:
                st.progress(prog.pct, text=f"{num(prog.counted_total)} of {num(prog.required_total)} CPE · "
                                           f"{prog.days_left} days left")
            due = parse_date(c.get("amf_due"))
            fee = money(c["amf_amount"], c["amf_currency"])
            a1, a2 = st.columns([3, 2], vertical_alignment="center")
            if c.get("amf_paid"):
                a1.markdown(f":green[:material/check_circle:] Annual maintenance fee {fee} paid"
                            + (f" (was due {due:%d %b %Y})" if due else ""))
                if a2.button("Undo", key=f"amf_undo_{c['credential']}", type="tertiary"):
                    repo.update_cycle(c["credential"], amf_paid=False)
                    st.rerun()
            elif due:
                days = (due - today).days
                tone = "red" if days < 0 or days <= 30 else ("orange" if days <= 90 else "gray")
                when = f"overdue by {-days} days" if days < 0 else f"due in {days} days"
                a1.markdown(f":{tone}[:material/payments:] Annual maintenance fee **{fee}** {when} "
                            f"({due:%d %b %Y})")
                nxt = next_amf_due(c)
                if a2.button("Mark as paid", key=f"amf_pay_{c['credential']}", icon=":material/done:",
                             width="stretch",
                             help=f"Next fee will be due {nxt}." if nxt else "This was the last fee of the cycle."):
                    if nxt:
                        # Paying rolls the reminder forward: the next year's fee becomes the open one.
                        repo.update_cycle(c["credential"], amf_due=nxt, amf_paid=False)
                        st.toast(f"{c['credential']} fee paid. Next one due {nxt}.", icon="✅")
                    else:
                        repo.update_cycle(c["credential"], amf_paid=True)
                        st.toast(f"{c['credential']} fee paid.", icon="✅")
                    st.rerun()
            else:
                a1.caption("No maintenance fee date set.")

# ---- currency & rates -------------------------------------------------------------
with money_tab:
    fx = repo.fx_info()
    rates = fx["rates"]
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.markdown("**Exchange rates**")
        st.caption(f"{fx['source']}, as of {fx['as_of']}. A daily ECB/NBP sync replaces these in a later phase.")
        st.dataframe(pd.DataFrame([{"Currency": k, "Per 1 EUR": float(v)} for k, v in rates.items()]),
                     hide_index=True, width="stretch",
                     column_config={"Per 1 EUR": st.column_config.NumberColumn(format="%.4f")})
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
        st.download_button("Download my data (.json)", repo.export_json(),
                           file_name=f"learntrack_{repo.persona_id}_{today:%Y%m%d}.json", mime="application/json",
                           icon=":material/download:", type="primary")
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

    st.divider()
    st.caption(":material/construction: Team and organisation settings (sign-in domains, members and roles, cost "
               "centres, team skill matrix, budgets and audit exports) are planned for a later milestone.")
