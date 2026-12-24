from __future__ import annotations

from datetime import date, timedelta

import plotly.graph_objects as go
import streamlit as st

from app_ui.components.widgets import STATE_COLORS, badge, empty_state, num, parse_date
from app_ui.data.credentials_view import (
    STATE_LABEL,
    credential_state,
    planned_renewal,
    renewal_window_opens,
    suggested_renewal,
    validity_used,
)
from app_ui.data.repository import get_repo
from backend.domain.mslearn_transcript import MAX_CHARS

repo = get_repo()
today = repo.today

# Status colours (reference status palette): shown with a label, never colour alone.
STATE_FILL = {"active": "#0ca30c", "renew-soon": "#fab219", "renew-now": "#ec835a", "expired": "#d03b3b"}
STATE_BADGE = {"active": "green", "renew-soon": "orange", "renew-now": "red", "expired": "red", "no-expiry": "gray"}
STATE_ICON = {"active": ":material/verified:", "renew-soon": ":material/schedule:", "renew-now": ":material/warning:",
              "expired": ":material/error:", "no-expiry": ":material/all_inclusive:"}
ISSUERS = ["ISC2", "ISACA", "PMI", "Microsoft", "CompTIA", "Other"]


def _d(v: str | None) -> date | None:
    return date.fromisoformat(v[:10]) if v else None


# ---- dialogs ------------------------------------------------------------------
@st.dialog("Import from Microsoft Learn", width="large")
def import_dialog() -> None:
    st.markdown("1. Open your transcript on [Microsoft Learn](https://learn.microsoft.com/users/me/transcript) "
                "in English.\n2. Choose **Show more** under any shortened table.\n"
                "3. Select all (Ctrl+A), copy (Ctrl+C) and paste below.")
    text = st.text_area("Transcript text", height=200, max_chars=MAX_CHARS, key="ms_transcript",
                        help="Only the “Active certifications” and “Passed exams” tables are read.")
    st.button("Preview", icon=":material/search:")  # leaving the text box is what submits it
    if not text.strip():
        return
    try:
        preview = repo.preview_transcript_import(text)
    except ValueError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    new, upd, same = (preview["new_credentials"], preview["updated_credentials"], preview["unchanged_credentials"])
    exams, unmatched = preview["new_exams"], preview["unmatched_exams"]
    m = st.columns(4)
    m[0].metric("New", len(new))
    m[1].metric("Updated", len(upd))
    m[2].metric("Unchanged", len(same))
    m[3].metric("New passed exams", len(exams))
    if new:
        st.markdown("**Will be added**")
        for c in new:
            codes = ", ".join(e["code"] for e in c["exams"])
            st.markdown(f"- **{c['name']}** · earned {c['earned']}"
                        + (f" · expires {c['expires']}" if c.get("expires") else "")
                        + (f" · exam {codes}" if codes else ""))
    if upd:
        st.markdown("**Will be updated**")
        for c in upd:
            diffs = ", ".join(
                f"exams: **{', '.join(e['code'] for e in value)}**" if k == "exams"
                else f"{k}: {old or '—'} → **{value or '—'}**"
                for k, (old, value) in c["changes"].items()
            )
            st.markdown(f"- **{c['name']}** — {diffs}")
    if unmatched:
        with st.expander(f"{len(unmatched)} passed exams belong to no active certification (kept as passed exams)"):
            for e in unmatched:
                st.markdown(f"- **{e['code']}** {e['title']} · passed {e['passed']}")
    if dated := preview["dated_exams"]:
        st.caption("Pass dates will be added to exams you already have: " + ", ".join(e["code"] for e in dated))
    if not (new or upd or exams or dated):
        st.success("Everything is already up to date.")
        return
    if st.button("Import", type="primary"):
        result = repo.apply_import(text)
        st.toast(f"Imported: {result['added']} new, {result['updated']} updated, {result['exams']} passed exams",
                 icon="✅")
        st.rerun()


def _credential_form(existing: dict | None) -> None:
    c = existing or {}
    with st.form(f"cred_{c.get('id', 'new')}", border=False):
        c1, c2 = st.columns([1, 2])
        cert_id = c1.text_input("Short name / code *", value=c.get("cert_id", ""), placeholder="e.g. CISSP, AZ-500",
                                max_chars=64)
        name = c2.text_input("Full name *", value=c.get("name", ""),
                             placeholder="e.g. Certified Information Systems Security Professional")
        c1, c2, c3 = st.columns(3)
        issuer_opts = ISSUERS if c.get("issuer") in ISSUERS or not c else [*ISSUERS, c["issuer"]]
        issuer = c1.selectbox("Issuer", issuer_opts, index=issuer_opts.index(c.get("issuer", "ISC2")))
        kinds = ["certification", "applied-skill"]
        kind = c2.selectbox("Kind", kinds, index=kinds.index(c.get("kind", "certification")))
        number = c3.text_input("Credential number", value=c.get("credential_number") or "", max_chars=128)
        c1, c2 = st.columns(2)
        earned = c1.date_input("Earned", value=_d(c.get("earned")), format="YYYY-MM-DD")
        expires = c2.date_input("Expires", value=_d(c.get("expires")), format="YYYY-MM-DD",
                                help="Leave empty if it does not expire.")
        badge_url = st.text_input("Badge or verification link", value=c.get("badge_url") or "",
                                  placeholder="https://www.credly.com/badges/…")
        saved = st.form_submit_button("Save changes" if existing else "Add credential", type="primary")
    if saved:
        if not cert_id.strip() or not name.strip():
            st.error("Short name and full name are required.")
            return
        if earned and expires and expires <= earned:
            st.error("The expiry date must be after the date earned.")
            return
        if badge_url.strip() and not badge_url.strip().startswith(("https://", "http://")):
            st.error("The badge link must start with https://")
            return
        fields = {"cert_id": cert_id.strip(), "name": name.strip(), "issuer": issuer, "kind": kind,
                  "credential_number": number.strip(), "earned": earned.isoformat() if earned else None,
                  "expires": expires.isoformat() if expires else None, "badge_url": badge_url.strip()}
        try:
            if existing:
                repo.update_credential(existing["id"], **fields)
            else:
                repo.add_credential(fields | {"source": "manual"})
        except ValueError as exc:  # e.g. the short name is already used
            st.error(str(exc))
            return
        st.toast(f"{'Saved' if existing else 'Added'} {cert_id.strip()}", icon="✅")
        st.rerun()
    if existing:
        with st.expander("Remove this credential"):
            st.caption("Removes it from your list. Roadmap items and CPE claims are kept."
                       + (" It will come back on the next MS Learn import." if c.get("source") == "mslearn" else ""))
            if st.button("Remove", icon=":material/delete:", key=f"cdel_{existing['id']}"):
                repo.delete_credential(existing["id"])
                st.toast(f"Removed {existing['cert_id']}", icon="🗑️")
                st.rerun()


@st.dialog("Add credential", width="large")
def add_dialog() -> None:
    _credential_form(None)


@st.dialog("Edit credential", width="large")
def edit_dialog(c: dict) -> None:
    _credential_form(c)


# ---- data ---------------------------------------------------------------------
creds = repo.list_credentials()
activities = repo.list_activities()
# The summary puts the current cycle first; reversed, it is the one that stays.
cycles = {rec["credential"]: (rec, prog) for rec, prog, _ in reversed(repo.cycle_summary())}
states = {c["id"]: credential_state(c, today) for c in creds}
renewals = {c["id"]: planned_renewal(c, activities) for c in creds}


def needs_plan(c: dict) -> bool:
    """Expiring, not kept valid by CPE, no renewal on the roadmap, and the renewal window is open or near."""
    if states[c["id"]] in ("no-expiry", "expired") or c["cert_id"] in cycles or renewals[c["id"]]:
        return False
    opens = renewal_window_opens(c)
    return bool(opens and opens <= today + timedelta(days=30))


# ---- header -------------------------------------------------------------------
st.title("Credentials")
st.caption("Certifications and applied skills you hold, and what keeps each one valid.")

b1, b2, _ = st.columns([1.2, 2, 3.4])
if b1.button("Add credential", icon=":material/add:", type="primary", width="stretch"):
    add_dialog()
if b2.button("Import MS Learn transcript", icon=":material/content_paste:", width="stretch"):
    import_dialog()

if not creds:
    empty_state("No credentials yet.", "Add one by hand, or import your Microsoft Learn transcript.")
    st.stop()

valid = [c for c in creds if states[c["id"]] != "expired"]
soon = [c for c in creds if states[c["id"]] in ("renew-now", "renew-soon")]
unplanned = [c for c in creds if needs_plan(c)]
m = st.columns(4)
m[0].metric("Valid", len(valid), f"{sum(c['kind'] == 'applied-skill' for c in valid)} applied skills",
            delta_color="off", delta_arrow="off", border=True)
m[1].metric("Renew within 90 days", len(soon), border=True)
m[2].metric("Renewal not planned", len(unplanned), border=True,
            help="Renewal window is open (or opens within 30 days) and there is no renewal item on your roadmap.")
m[3].metric("Kept valid by CPE", len([c for c in creds if c["cert_id"] in cycles]), border=True,
            help="Credentials renewed through a CPE cycle instead of an exam or assessment.")

# ---- renewal timeline -----------------------------------------------------------
dated = sorted((c for c in creds if parse_date(c.get("expires")) and parse_date(c.get("earned"))),
               key=lambda c: c["expires"])
if dated:
    st.subheader("Renewal timeline", anchor=False)
    fig = go.Figure()
    for state in ("active", "renew-soon", "renew-now", "expired"):
        mine = [c for c in dated if states[c["id"]] == state]
        if not mine:
            continue
        fig.add_trace(go.Bar(
            name=STATE_LABEL[state], orientation="h", y=[c["cert_id"] for c in mine],
            base=[c["earned"] for c in mine],
            x=[(parse_date(c["expires"]) - parse_date(c["earned"])).days * 86_400_000 for c in mine],
            marker=dict(color=STATE_FILL[state], line=dict(color="white", width=2), cornerradius=4),
            customdata=[[c["name"], f"{parse_date(c['earned']):%d %b %Y}", f"{parse_date(c['expires']):%d %b %Y}"]
                        for c in mine],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]} – %{customdata[2]}<extra></extra>",
        ))
    windows = [(c, renewal_window_opens(c)) for c in dated if c["cert_id"] not in cycles]
    if windows:
        fig.add_trace(go.Scatter(
            name="Renewal window opens", mode="markers", y=[c["cert_id"] for c, _ in windows],
            x=[w.isoformat() for _, w in windows],
            marker=dict(symbol="line-ns", size=16, line=dict(color="#0b0b0b", width=2)),
            hovertemplate="%{y}: renewal window opens %{x|%d %b %Y}<extra></extra>",
        ))
    fig.add_vline(x=today.isoformat(), line_color="#8a8984", line_width=1, line_dash="dot")
    fig.add_annotation(x=today.isoformat(), y=1, yref="paper", text="Today", showarrow=False, xanchor="left",
                       xshift=4, yanchor="top", font=dict(size=11))
    fig.update_layout(
        barmode="overlay", height=100 + 40 * len(dated), margin=dict(l=10, r=10, t=40, b=10), bargap=0.35,
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, xanchor="left"),
        yaxis=dict(categoryorder="array", categoryarray=[c["cert_id"] for c in dated], autorange="reversed"),
        xaxis=dict(type="date", gridcolor="rgba(128,128,128,0.15)"),
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ---- filters --------------------------------------------------------------------
st.subheader("Your credentials", anchor=False)
f1, f2, f3 = st.columns([2.5, 2, 2], vertical_alignment="bottom")
query = f1.text_input("Search", placeholder="Search name, code or number", label_visibility="collapsed",
                      icon=":material/search:")
issuers = f2.multiselect("Issuer", sorted({c["issuer"] for c in creds}), placeholder="All issuers",
                         label_visibility="collapsed")
kind = f3.segmented_control("Kind", ["All", "Certifications", "Applied skills"], default="All",
                            label_visibility="collapsed")


def visible(c: dict) -> bool:
    hay = " ".join(str(c.get(k) or "") for k in ("cert_id", "name", "credential_number")).lower()
    if query and query.lower() not in hay:
        return False
    if issuers and c["issuer"] not in issuers:
        return False
    if kind == "Certifications" and c["kind"] != "certification":
        return False
    return not (kind == "Applied skills" and c["kind"] != "applied-skill")


shown = [c for c in creds if visible(c)]
if not shown:
    st.caption("No credentials match the filters.")


# ---- cards ----------------------------------------------------------------------
def card(c: dict) -> None:
    state = states[c["id"]]
    exp, earned = parse_date(c.get("expires")), parse_date(c.get("earned"))
    with st.container(border=True):
        t_col, a_col = st.columns([6, 1], vertical_alignment="top")
        t_col.markdown(f"**{c['cert_id']}** · {c['name']}")
        if a_col.button(":material/edit:", key=f"ced_{c['id']}", help="Edit credential", type="tertiary"):
            edit_dialog(c)
        badges = [badge(f"{STATE_ICON[state]} {STATE_LABEL[state]}", STATE_BADGE[state]), badge(c["issuer"], "blue"),
                  badge(c["kind"], "gray")]
        if c.get("source") == "mslearn":
            badges.append(badge("MS Learn", "violet"))
        st.markdown(" ".join(badges))

        if exp:
            days = (exp - today).days
            when = f"expired {-days} days ago" if days < 0 else f"{days} days left"
            st.caption(f"Earned {earned:%d %b %Y} · expires **{exp:%d %b %Y}** ({when})" if earned
                       else f"Expires **{exp:%d %b %Y}** ({when})")
            used = validity_used(c, today)
            if used is not None:
                st.progress(used)
        else:
            st.caption(f"Earned {earned:%d %b %Y} · does not expire" if earned else "Does not expire")

        # What keeps it valid
        if c["cert_id"] in cycles:
            rec, prog = cycles[c["cert_id"]]
            amf = "" if rec.get("amf_paid") else f" · AMF due {parse_date(rec['amf_due']):%d %b %Y}"
            st.markdown(f":material/school: Kept valid by CPE: **{num(prog.counted_total)} / "
                        f"{num(prog.required_total)}** {badge(prog.state, STATE_COLORS[prog.state])}{amf}")
            st.page_link("pages/04_cpe_vault.py", label="Log CPE", icon=":material/arrow_forward:")
        elif exp and state != "expired":
            r = renewals[c["id"]]
            if r:
                when_r = parse_date(r.get("start_date")) or parse_date(r.get("end_date"))
                st.markdown(f":green[:material/event_available:] Renewal planned: **{r['title']}** "
                            f"{badge(r['status'], 'gray')}" + (f" · {when_r:%d %b %Y}" if when_r else ""))
                st.page_link("pages/02_roadmap.py", label="Open roadmap", icon=":material/arrow_forward:")
            else:
                opens = renewal_window_opens(c)
                note = ("renewal window is open" if opens <= today
                        else f"renewal window opens {opens:%d %b %Y}")
                st.markdown(f":orange[:material/event_busy:] No renewal planned · {note}")
                if st.button("Add renewal to roadmap", key=f"ren_{c['id']}", icon=":material/add_task:"):
                    item = repo.upsert_activity(suggested_renewal(c, today, activities))
                    st.toast(f"Added “{item['title']}” to your roadmap", icon="✅")
                    st.rerun()
        elif state == "expired":
            st.markdown(":red[:material/error:] Expired. Plan a retake on the roadmap or remove it.")

        if c.get("exams"):
            st.caption("Exams: " + " · ".join(
                f"**{e['code']}** {e['title']} ({_d(e['passed']):%d %b %Y})" for e in c["exams"]))

        meta = []
        if c.get("credential_number"):
            meta.append(f"No. `{c['credential_number']}`")
        if c.get("badge_url"):
            meta.append(f"[View badge]({c['badge_url']})")
        if meta:
            st.caption(" · ".join(meta))


sections = [
    ("Needs attention", [c for c in shown if states[c["id"]] in ("expired", "renew-now", "renew-soon") or needs_plan(c)]),
    ("Valid", [c for c in shown if states[c["id"]] == "active" and not needs_plan(c)]),
    ("Does not expire", [c for c in shown if states[c["id"]] == "no-expiry"]),
]
for title, items in sections:
    if not items:
        continue
    st.markdown(f"**{title}** {badge(str(len(items)), 'gray')}")
    items = sorted(items, key=lambda c: (parse_date(c.get("expires")) or date.max, c["cert_id"]))
    cols = st.columns(2, gap="medium")
    for i, c in enumerate(items):
        with cols[i % 2]:
            card(c)
