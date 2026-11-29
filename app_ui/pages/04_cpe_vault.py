from __future__ import annotations

import pandas as pd
import streamlit as st

from app_ui.components.widgets import num, STATE_COLORS, badge, empty_state, parse_date
from app_ui.data.repository import get_repo
from backend.domain.cpe_rules import (
    CATEGORIES,
    ISC2_PROFILE,
    PROFILES,
    add_months,
    round_increment,
    word_count,
)

repo = get_repo()
today = repo.today
cycles = repo.cycle_summary()

st.title("CPE & evidence")
st.caption("Log continuing-education credits, keep the proof next to each claim, and watch your cycle progress.")

if not cycles:
    empty_state("No CPE cycle is set up.", "CPE tracking starts once you add an ISC2 certification cycle (Settings).")
    st.stop()

# ---- cycle progress -----------------------------------------------------------
labels = [f"{r['credential']} · {r['start']} → {r['end']}" for r, _, _ in cycles]
idx = st.selectbox("Cycle", range(len(cycles)), format_func=labels.__getitem__) if len(cycles) > 1 else 0
rec, prog, roll = cycles[idx]
profile = PROFILES.get(rec.get("body", "ISC2"), ISC2_PROFILE)

with st.container(border=True):
    st.markdown(f"**{rec['credential']}** ({rec['membership']}) {badge(prog.state, STATE_COLORS[prog.state])} "
                f"· {prog.days_left} days left · grace until {prog.grace_end:%d %b %Y}")
    st.progress(prog.pct, text=f"{num(prog.counted_total)} of {num(prog.required_total)} CPE counted ({prog.pct:.0%})")
    m = st.columns(5)
    m[0].metric("Group A", f"{num(prog.group_a)}", f"{num(prog.remaining_group_a)} still needed", delta_color="off", delta_arrow="off")
    m[1].metric("Group B", f"{num(prog.group_b)}", f"max {num(prog.required_total - prog.required_group_a)} count",
                delta_color="off", delta_arrow="off")
    m[2].metric("Pace", f"{num(prog.expected_by_now)}", "expected by today", delta_color="off", delta_arrow="off")
    m[3].metric("Projected rollover", f"{num(roll)}", f"Group A in last {profile.rollover_window_months} months",
                delta_color="off", delta_arrow="off")
    keep_until = add_months(parse_date(rec["end"]), profile.retention_months_after_cycle)
    m[4].metric("Keep evidence until", f"{keep_until:%b %Y}",
                f"{profile.retention_months_after_cycle} months after cycle", delta_color="off", delta_arrow="off")

log_tab, entries_tab = st.tabs(["Log CPE", "My claims"])

# ---- log a claim --------------------------------------------------------------
CATEGORY_FROM_TYPE = {"webinar": "webinar", "conference": "conference", "book": "book", "exam": "exam"}
claimed_titles = {e["title"].strip().lower() for e in repo.list_cpe_entries()}
finished = [a for a in repo.list_activities() if a["status"] == "done" and a["title"].strip().lower() not in claimed_titles]


def prefill() -> None:
    a = next((x for x in finished if x["id"] == st.session_state.cpe_from), None)
    if not a:
        return
    st.session_state.cpe_title = a["title"]
    st.session_state.cpe_category = CATEGORY_FROM_TYPE.get(a["activity_type"], "course")
    st.session_state.cpe_date = parse_date(a.get("end_date") or a.get("start_date")) or today
    # CPE follow the time really spent; fall back to the planned effort when none was logged.
    minutes = a.get("actual_minutes") if a.get("actual_minutes") is not None else a.get("duration_minutes")
    hours = (minutes or 0) / 60
    st.session_state.cpe_credits = float(round_increment(hours, profile.increment))
    st.session_state.cpe_exam = a.get("code", "") if a["activity_type"] == "exam" else ""


def current_entry() -> dict:
    return {
        "title": st.session_state.get("cpe_title", ""),
        "category": st.session_state.get("cpe_category", "course"),
        "group": st.session_state.get("cpe_group", "A"),
        "credits": st.session_state.get("cpe_credits", 1.0),
        "activity_date": (st.session_state.get("cpe_date") or today).isoformat(),
        "credential": rec["credential"],
        "exam_code": st.session_state.get("cpe_exam") or None,
        "summary": st.session_state.get("cpe_summary", ""),
        "activity_id": st.session_state.get("cpe_from"),
    }


def save() -> None:
    try:
        saved = repo.add_cpe_entry(current_entry())
    except ValueError:
        return
    files = st.session_state.get(f"cpe_files_{st.session_state.get('cpe_upload_gen', 0)}") or []
    for f in files:
        repo.attach_evidence(saved["id"], f.name, f.type, f.getvalue())
    st.session_state.cpe_flash = f"Saved {num(saved['credits'])} CPE for “{saved['title']}” with {len(files)} file(s)."
    for k in ("cpe_title", "cpe_summary", "cpe_exam"):
        st.session_state[k] = ""
    st.session_state.cpe_from = None
    st.session_state.cpe_date = today
    st.session_state.cpe_credits = 1.0
    st.session_state.cpe_upload_gen = st.session_state.get("cpe_upload_gen", 0) + 1  # resets the uploader


st.session_state.setdefault("cpe_date", today)
st.session_state.setdefault("cpe_credits", 1.0)

with log_tab:
    if msg := st.session_state.pop("cpe_flash", None):
        st.success(msg, icon="✅")
    left, right = st.columns([3, 2], gap="large")
    with left:
        if finished:
            st.selectbox("Claim a finished roadmap activity (optional)", [a["id"] for a in finished], index=None,
                         format_func=lambda i: next(a["title"] for a in finished if a["id"] == i),
                         key="cpe_from", on_change=prefill, placeholder="Pick one to pre-fill the form…")
        st.text_input("What did you do? *", key="cpe_title", placeholder="e.g. ISC2 Think Tank: zero trust")
        c1, c2, c3 = st.columns([2, 1, 1])
        category = c1.selectbox("Category", list(CATEGORIES), format_func=CATEGORIES.get, key="cpe_category")
        c2.radio("Group", ["A", "B"], key="cpe_group", horizontal=True,
                 help="Group A: directly related to the certification domains. Group B: professional development.")
        c3.date_input("Date", key="cpe_date", max_value=today, format="YYYY-MM-DD")
        c1, c2 = st.columns([1, 2])
        c1.number_input("Credits", min_value=0.0, step=float(profile.increment), key="cpe_credits",
                        help=f"1 hour of learning ≈ 1 CPE, in {profile.increment} steps.")
        if category == "exam":
            c2.text_input("Exam code *", key="cpe_exam", placeholder="e.g. SC-200")
        need_summary = category in profile.summary_required
        summary = st.text_area(
            "Project summary" + (" *" if need_summary else " (optional)"), key="cpe_summary", height=110,
            placeholder="What you did, your role, and what it taught you." if need_summary else "",
        )
        st.caption(f"{word_count(summary)} / {profile.summary_max_words} words")
        gen = st.session_state.get("cpe_upload_gen", 0)
        st.file_uploader("Evidence (certificate, receipt, transcript)", type=["pdf", "png", "jpg", "jpeg"],
                         accept_multiple_files=True, key=f"cpe_files_{gen}",
                         help="Stored with the claim for audits. Identical files are stored once.")

    entry = current_entry()
    result = repo.validate_cpe(entry) if entry["title"].strip() else None
    with right:
        st.markdown("**Rule check**")
        rules = [f"Credits in {profile.increment} steps, max {num(profile.single_activity_max)} per activity"]
        if (cap := profile.category_caps.get(category)) is not None:
            rules.append(f"{CATEGORIES[category]}: max {num(cap)} CPE each")
        if need_summary:
            rules.append(f"Summary required, up to {profile.summary_max_words} words")
        if category == "exam":
            rules.append("Exams you already passed cannot be claimed again")
        for r in rules:
            st.caption(f"• {r}")
        if result is None:
            st.info("Fill in the form to see if the claim is valid.")
        else:
            for e in result.errors:
                st.error(e)
            for w in result.warnings:
                st.warning(w)
            if result.ok:
                st.success(f"Looks good: {num(result.credits)} CPE ({entry['group']}) towards {rec['credential']}.")
                if not st.session_state.get(f"cpe_files_{gen}"):
                    st.caption(":orange[Tip: attach evidence now so you are audit-ready.]")
        st.button("Save claim", type="primary", disabled=not (result and result.ok), on_click=save,
                  width="stretch")

# ---- existing claims --------------------------------------------------------------
with entries_tab:
    entries = [e for e in repo.list_cpe_entries() if e["credential"] == rec["credential"]]
    if not entries:
        empty_state("No claims yet.", "Log your first CPE credit on the “Log CPE” tab.")
        st.stop()
    evidence = repo.list_evidence()
    counts = pd.Series([e["entry_id"] for e in evidence]).value_counts() if evidence else pd.Series(dtype=int)
    df = pd.DataFrame(entries)
    df["evidence"] = df["id"].map(counts).fillna(0).astype(int)
    df["date"] = df["activity_date"].map(parse_date)
    df["category"] = df["category"].map(CATEGORIES)
    df = df.sort_values("date", ascending=False)
    only_missing = st.toggle("Only claims without evidence")
    view = df[df["evidence"] == 0] if only_missing else df
    st.dataframe(
        view[["date", "title", "category", "group", "credits", "evidence"]],
        hide_index=True, width="stretch",
        column_config={
            "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD"),
            "title": st.column_config.TextColumn("Activity", width="large"),
            "category": st.column_config.TextColumn("Category"),
            "group": st.column_config.TextColumn("Group", width="small"),
            "credits": st.column_config.NumberColumn("CPE", format="%.2f"),
            "evidence": st.column_config.NumberColumn("Files", help="0 = no proof attached yet"),
        },
    )
    st.caption(f"Total claimed: {num(df['credits'].sum())} CPE · {int((df['evidence'] == 0).sum())} without evidence")

    st.markdown("**Evidence for a claim**")
    pick = st.selectbox("Claim", df["id"].tolist(), label_visibility="collapsed",
                        format_func=lambda i: f"{df.loc[df['id'] == i, 'date'].iloc[0]} · {df.loc[df['id'] == i, 'title'].iloc[0]}")
    files = repo.list_evidence(pick)
    if not files:
        st.warning("No evidence attached to this claim.")
    for f in files:
        c1, c2 = st.columns([4, 1])
        c1.markdown(f"📄 **{f['filename']}** · {f['size'] / 1024:,.0f} KB · uploaded {f['uploaded_at']}")
        payload = repo.get_evidence_payload(f["id"])
        if payload is not None:
            c2.download_button("Download", payload, file_name=f["filename"], mime=f["mime"], key=f"dl_{f['id']}",
                               width="stretch")
        else:
            c2.caption("demo file")
    up = st.file_uploader("Add evidence to this claim", type=["pdf", "png", "jpg", "jpeg"], key=f"add_ev_{pick}")
    if up is not None and st.button("Attach", key=f"attach_{pick}"):
        before = {f["id"] for f in files}
        res = repo.attach_evidence(pick, up.name, up.type, up.getvalue())
        st.toast("This file is already attached to the claim." if res["id"] in before else f"Attached {up.name}",
                 icon="📎")
        st.rerun()
