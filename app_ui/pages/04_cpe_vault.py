from __future__ import annotations

from functools import partial

import pandas as pd
import streamlit as st

from app_ui.components.widgets import STATE_COLORS, badge, empty_state, num, parse_date
from app_ui.data.cpe_view import audit_pack, claim_changes, unclaimed_activities
from app_ui.data.repository import get_repo
from backend.domain.cpe_rules import (
    CATEGORIES,
    ISC2_PROFILE,
    PROFILES,
    add_months,
    round_increment,
    word_count,
)
from backend.domain.workspace import cycle_on, entries_for_cycle

repo = get_repo()
today = repo.today
cycles = repo.cycle_summary()

st.title("CPE & evidence")
st.caption("Log continuing-education credits, keep the proof next to each claim, and watch your cycle progress.")

if not cycles:
    empty_state("No CPE cycle is set up.", "CPE tracking starts once you add an ISC2, ISACA or PMI certification "
                "cycle (Settings).")
    st.stop()

# ---- cycle progress -----------------------------------------------------------
labels = [f"{r['credential']} · {r['start']} → {r['end']}" for r, _, _ in cycles]
idx = st.selectbox("Cycle", range(len(cycles)), format_func=labels.__getitem__) if len(cycles) > 1 else 0
rec, prog, roll = cycles[idx]
profile = PROFILES.get(rec.get("body", "ISC2"), ISC2_PROFILE)
UNIT = profile.unit
GA, GB = profile.group_labels["A"], profile.group_labels["B"]
tier = profile.tier(rec["credential"], rec["membership"])
tier_label = rec["membership"] if len(profile.memberships) > 1 else profile.tier_labels.get(tier, "")

all_entries = repo.list_cpe_entries()
cycle_recs = [r for r, _, _ in cycles]
entries = entries_for_cycle(all_entries, cycle_recs, rec)
evidence = repo.list_evidence()
files_per_entry: dict[str, int] = {}
for f in evidence:
    files_per_entry[f["entry_id"]] = files_per_entry.get(f["entry_id"], 0) + 1
with_proof = sum(1 for e in entries if files_per_entry.get(e["id"]))
keep_until = add_months(parse_date(rec["end"]), profile.retention_months_after_cycle)
req_b = prog.required_total - prog.required_group_a

with st.container(border=True):
    left_text = f"{prog.days_left} days left" if prog.days_left >= 0 else f"ended {-prog.days_left} days ago"
    after = (f"{profile.grace_label} until {prog.grace_end:%d %b %Y}" if profile.grace_days
             else profile.grace_label)
    st.markdown(f"**{rec['credential']}** · {rec.get('body', 'ISC2')} {tier_label} · cycle "
                f"{parse_date(rec['start']):%d %b %Y} – {parse_date(rec['end']):%d %b %Y} "
                f"{badge(prog.state, STATE_COLORS[prog.state])} · {left_text} · {after}")
    bars = st.columns(3, gap="large")
    meters = (
        (bars[0], "Total counted", prog.counted_total, prog.required_total, f"{num(prog.remaining_total)} to go"),
        (bars[1], f"{GA} (minimum)", prog.group_a, prog.required_group_a,
         f"{num(prog.remaining_group_a)} still needed" if prog.remaining_group_a else "minimum met"),
        (bars[2], f"{GB} (counted)", min(prog.group_b, req_b), req_b,
         f"{num(prog.group_b)} earned, up to {num(req_b)} count"),
    )
    for col, label, have, need, hint in meters:
        with col:
            st.progress(float(min(have / need, 1)) if need else 1.0, text=f"**{label}:** {num(have)} / {num(need)}")
            st.caption(hint)
    if prog.annual_minimum:
        year_left = max(prog.annual_minimum - prog.year_earned, 0)
        line = (f":material/calendar_month: **{today.year}:** {num(prog.year_earned)} of the "
                f"{num(prog.annual_minimum)} {UNIT} required every calendar year"
                + (f", {num(year_left)} to go by 31 Dec." if year_left else ", minimum met."))
        if prog.missed_years:
            st.warning(f"{line} {prog.missed_years} earlier year{'s' if prog.missed_years != 1 else ''} of this "
                       f"cycle fell short of the annual minimum. Log any missing claims, or check with "
                       f"{rec['body']}.", icon=":material/warning:")
        else:
            st.markdown(line)
    if prog.carried_in:
        st.markdown(f":material/redo: Includes **{num(prog.carried_in)} {UNIT}** carried over from the previous cycle.")
    m = st.columns(4)
    ahead = float(prog.counted_total - prog.expected_by_now)
    m[0].metric("Versus even pace", f"{ahead:+.1f} {UNIT}", f"{float(prog.expected_by_now):.0f} expected by today",
                delta_color="off", delta_arrow="off", border=True)
    m[1].metric("Claims with evidence", f"{with_proof} / {len(entries)}",
                f"{len(entries) - with_proof} need proof" if len(entries) > with_proof else "audit-ready",
                delta_color="off", delta_arrow="off", border=True)
    if profile.rollover_window_months:
        cap = profile.rollover_cap.get(tier)
        m[2].metric("Projected rollover", f"{num(roll)} {UNIT}",
                    f"earned in last {profile.rollover_window_months} months" + (f", max {num(cap)}" if cap else ""),
                    delta_color="off", delta_arrow="off", border=True,
                    help="Credits above the requirement, earned near the end of the cycle, that carry over to the "
                         "next one.")
    else:
        m[2].metric("Projected rollover", "none", f"{rec['body']} has no carry-over", delta_color="off",
                    delta_arrow="off", border=True)
    m[3].metric("Keep evidence until", f"{keep_until:%b %Y}",
                f"{profile.retention_months_after_cycle} months after cycle", delta_color="off", delta_arrow="off",
                border=True)

# Fixed labels and a key: the open tab survives edits that change the number of claims.
log_tab, entries_tab, audit_tab = st.tabs(["Log a claim", "Claims & evidence", "Audit pack"], key="cpe_tabs")

# ---- log a claim --------------------------------------------------------------
CATEGORY_FROM_TYPE = {"webinar": "webinar", "conference": "conference", "book": "book", "exam": "exam"}
finished = unclaimed_activities(repo.list_activities(), all_entries)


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
            n = len(finished)
            st.markdown(f":blue[:material/lightbulb:] **{n} finished roadmap item{'s' if n != 1 else ''} not claimed "
                        "yet.** Pick one to pre-fill the title, date and credits from its real hours.")
            st.selectbox("Claim a finished roadmap activity (optional)", [a["id"] for a in finished], index=None,
                         format_func=lambda i: next(a["title"] for a in finished if a["id"] == i),
                         key="cpe_from", on_change=prefill, placeholder="Pick one to pre-fill the form…")
        st.text_input("What did you do? *", key="cpe_title", placeholder="e.g. ISC2 Think Tank: zero trust")
        c1, c2, c3 = st.columns([2, 1, 1])
        category = c1.selectbox("Category", list(CATEGORIES), format_func=CATEGORIES.get, key="cpe_category")
        c2.radio("Group", ["A", "B"], key="cpe_group", horizontal=True, format_func=profile.group_labels.get,
                 help=profile.group_help)
        c3.date_input("Date", key="cpe_date", max_value=today, format="YYYY-MM-DD")
        c1, c2 = st.columns([1, 2])
        c1.number_input("Credits", min_value=0.0, step=float(profile.increment), key="cpe_credits",
                        help=f"1 hour of learning ≈ 1 {UNIT}, in {profile.increment} steps.")
        if category == "exam":
            c2.text_input("Exam code *", key="cpe_exam", placeholder="e.g. SC-200", max_chars=64)
        need_summary = category in profile.summary_required
        summary = st.text_area(
            "Project summary" + (" *" if need_summary else " (optional)"), key="cpe_summary", height=110,
            placeholder="What you did, your role, and what it taught you." if need_summary else "",
        )
        st.caption(f"{word_count(summary)} / {profile.summary_max_words} words")
        gen = st.session_state.get("cpe_upload_gen", 0)
        st.file_uploader("Evidence (certificate, receipt, transcript)", type=["pdf", "png", "jpg", "jpeg"],
                         accept_multiple_files=True, key=f"cpe_files_{gen}",
                         help="Stored with the claim for audits, up to 15 MB per file. Identical files are stored once.")

    entry = current_entry()
    result = repo.validate_cpe(entry) if entry["title"].strip() else None
    with right:
        with st.container(border=True):
            st.markdown("**Rule check**")
            rules = [f"{UNIT} in {profile.increment} steps"
                     + (f", max {num(profile.single_activity_max)} per activity"
                        if profile.single_activity_max is not None else "")]
            if (cap := profile.caps_for(tier).get(category)) is not None:
                rules.append(f"{CATEGORIES[category]}: max {num(cap)} {UNIT} each")
            if need_summary:
                rules.append(f"Summary required, up to {profile.summary_max_words} words")
            if category == "exam":
                rules.append("Exams you already passed cannot be claimed again")
            for r in rules:
                st.caption(f"• {r}")
            if result is None:
                st.info("Fill in the form to see if the claim is valid.")
            else:
                for err in result.errors:
                    st.error(err)
                for w in result.warnings:
                    st.warning(w)
                counts_in = cycle_on(cycle_recs, rec["credential"], entry["activity_date"])
                if result.ok and counts_in and counts_in is not rec:
                    st.info(f"This date falls in your {counts_in['start']} – {counts_in['end']} cycle, so the claim "
                            "counts there.", icon=":material/info:")
                if result.ok and counts_in:
                    st.success(f"Looks good: {num(result.credits)} {UNIT} ({profile.group_labels[entry['group']]}) "
                               f"towards {rec['credential']}.")
                    if not st.session_state.get(f"cpe_files_{gen}"):
                        st.caption(":orange[Tip: attach evidence now so you are audit-ready.]")
            st.button("Save claim", type="primary", disabled=not (result and result.ok), on_click=save,
                      width="stretch")

# ---- existing claims --------------------------------------------------------------
@st.dialog("Edit CPE claim", width="large")
def edit_claim_dialog(original: dict, n_files: int) -> None:
    k = f"ed_{original['id']}_"
    credentials = list(dict.fromkeys(r["credential"] for r in cycle_recs))
    left, right = st.columns([3, 2], gap="large")
    with left:
        title = st.text_input("What did you do? *", value=original["title"], key=k + "title", max_chars=500)
        c1, c2, c3 = st.columns([2, 1, 1.2])
        cats = list(CATEGORIES)
        category = c1.selectbox("Category", cats, index=cats.index(original["category"]) if original["category"]
                                in cats else 0, format_func=CATEGORIES.get, key=k + "category")
        group = c2.radio("Group", ["A", "B"], index=0 if original.get("group", "A") == "A" else 1, horizontal=True,
                         key=k + "group", format_func=profile.group_labels.get, help=profile.group_help)
        when = c3.date_input("Date", value=parse_date(original["activity_date"]), max_value=today,
                             format="YYYY-MM-DD", key=k + "date")
        c1, c2, c3 = st.columns([1, 1, 1.4])
        credits = c1.number_input("Credits", min_value=0.0, step=float(profile.increment),
                                  value=float(original["credits"]), key=k + "credits")
        exam_code = (c2.text_input("Exam code *", value=original.get("exam_code") or "", key=k + "exam", max_chars=64)
                     if category == "exam" else None)
        credential = original["credential"]
        if len(credentials) > 1:
            credential = c3.selectbox("Counts towards", credentials, index=credentials.index(original["credential"])
                                      if original["credential"] in credentials else 0, key=k + "cred",
                                      help="Move the claim to another certification's cycle.")
        need_summary = category in profile.summary_required
        summary = st.text_area("Project summary" + (" *" if need_summary else " (optional)"),
                               value=original.get("summary") or "", height=110, key=k + "summary")
        st.caption(f"{word_count(summary)} / {profile.summary_max_words} words")

    edited = {"title": title, "category": category, "group": group, "credits": credits,
              "activity_date": when.isoformat() if when else None, "credential": credential,
              "exam_code": (exam_code or "").strip() or None, "summary": summary,
              "activity_id": original.get("activity_id")}
    changes = claim_changes(original, edited)
    result = repo.validate_cpe_edit(original["id"], edited) if title.strip() and when else None
    with right, st.container(border=True):
        st.markdown("**Rule check**")
        if result is None:
            st.info("The activity and date are required.")
        else:
            for err in result.errors:
                st.error(err)
            for w in result.warnings:
                st.warning(w)
            if result.ok and cycle_on(cycle_recs, credential, edited["activity_date"]):
                st.success(f"Valid: {num(result.credits)} {UNIT} ({profile.group_labels[group]}) towards {credential}.")
        st.markdown("**Changes**")
        if changes:
            st.markdown("\n".join(f"- {c}" for c in changes))
        else:
            st.caption("Nothing changed yet.")

    b1, _, b2 = st.columns([1.2, 2.3, 1.3])
    if b1.button("Cancel", width="stretch"):
        st.rerun()
    if b2.button("Save changes", type="primary", icon=":material/save:", width="stretch",
                 disabled=not (result and result.ok and changes)):
        repo.update_cpe_entry(original["id"], edited)
        st.session_state.claims_gen = st.session_state.get("claims_gen", 0) + 1  # stale row index → new table
        st.session_state.cpe_sel_from_table = False
        st.toast(f"Updated “{title.strip()}”", icon="✅")
        st.rerun()

    with st.expander("Delete this claim", icon=":material/delete:"):
        files_note = f" and its {n_files} evidence file{'s' if n_files != 1 else ''}" if n_files else ""
        st.markdown(f"This removes the claim{files_note} and takes **{num(original['credits'])} CPE** off your "
                    f"{original['credential']} total. It cannot be undone.")
        if st.button("Delete claim", type="primary", icon=":material/delete_forever:", key=k + "delete"):
            repo.delete_cpe_entry(original["id"])
            st.session_state.cpe_sel = None
            st.session_state.claims_gen = st.session_state.get("claims_gen", 0) + 1
            st.toast(f"Deleted “{original['title']}”", icon="🗑️")
            st.rerun()


def evidence_bytes(evidence_id: str) -> bytes:
    """Fetched when the learner clicks Download, not on every rerun."""
    payload = repo.get_evidence_payload(evidence_id)
    if payload is None:
        raise KeyError(evidence_id)  # removed in another tab: a failed download, not an empty file
    return payload


with entries_tab:
    if not entries:
        empty_state("No claims yet.", "Log your first CPE credit on the “Log a claim” tab.")
    else:
        left, right = st.columns([3.3, 1.7], gap="large")
        with left:
            f1, f2, f3 = st.columns([2.2, 1.4, 1.9], vertical_alignment="center")
            q = f1.text_input("Search claims", placeholder="Search claims", label_visibility="collapsed",
                              icon=":material/search:")
            grp = f2.segmented_control("Group", ["All", "A", "B"], default="All", label_visibility="collapsed")
            only_missing = f3.toggle("No evidence", help="Show only claims without evidence")
        df = pd.DataFrame(entries)
        df["files"] = df["id"].map(files_per_entry).fillna(0).astype(int)
        df["date"] = df["activity_date"].map(parse_date)
        df["proof"] = df["files"].map(lambda n: f"✅ {n}" if n else "⚠️ none")
        df = df.sort_values("date", ascending=False)
        view = df
        if q:
            view = view[view["title"].str.contains(q, case=False, regex=False)]
        if grp in ("A", "B"):
            view = view[view["group"] == grp]
        if only_missing:
            view = view[view["files"] == 0]

        with left:
            event = st.dataframe(
                view[["date", "title", "group", "credits", "proof"]],
                hide_index=True, width="stretch", height=min(38 + 35 * max(len(view), 1), 460),
                on_select="rerun", selection_mode="single-row",
                key=f"claims_table_{st.session_state.get('claims_gen', 0)}",
                column_config={
                    "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD", width="small"),
                    "title": st.column_config.TextColumn("Activity", width="medium"),
                    "group": st.column_config.TextColumn("Group", width="small"),
                    "credits": st.column_config.NumberColumn("CPE", format="%g", width="small"),
                    "proof": st.column_config.TextColumn("Files", width="small", help="Evidence files attached"),
                },
            )
            st.caption(f"{len(view)} of {len(df)} claims · {num(view['credits'].sum())} CPE shown. "
                       "Select a row to see, edit or add evidence.")

        # Remember the selected claim by id: after an edit the table re-sorts and row numbers move.
        rows = event.selection.rows if event else []
        if rows:
            st.session_state.cpe_sel = view.iloc[rows[0]]["id"]
            st.session_state.cpe_sel_from_table = True
        elif st.session_state.get("cpe_sel_from_table"):  # the user cleared the row selection
            st.session_state.cpe_sel = None
        sel_id = st.session_state.get("cpe_sel")
        claim = next((x for x in entries if x["id"] == sel_id), None)

        with right:
            if claim is None:
                with st.container(border=True):
                    st.markdown("**Select a claim**")
                    st.caption("Its details and evidence files show here, and you can edit or delete it. "
                               "Claims marked ⚠️ have no proof yet.")
            else:
                files = repo.list_evidence(claim["id"])
                with st.container(border=True):
                    st.markdown(f"**{claim['title']}**")
                    st.markdown(f"{badge(CATEGORIES.get(claim['category'], claim['category']), 'gray')} "
                                f"{badge('Group ' + claim['group'], 'blue')} "
                                f"{badge(num(claim['credits']) + ' CPE', 'green')} · "
                                f"{parse_date(claim['activity_date']):%d %b %Y}")
                    if claim.get("exam_code"):
                        st.caption(f"Exam code: {claim['exam_code']}")
                    if claim.get("summary"):
                        st.caption(claim["summary"])
                    if st.button("Edit or delete", icon=":material/edit:", key=f"edit_{claim['id']}",
                                 width="stretch"):
                        edit_claim_dialog(claim, len(files))
                    if not rows:
                        st.caption(":gray[:material/info: Kept selected after your last change.]")
                    st.markdown("**Evidence**")
                    if not files:
                        st.markdown(":orange[:material/warning: No proof attached. Add a certificate, receipt or "
                                    "transcript.]")
                    for f in files:
                        stored = f.get("has_payload")
                        st.markdown(f":material/description: **{f['filename']}**  \n"
                                    f":gray[{f['size'] / 1024:,.0f} KB · uploaded {f['uploaded_at']}"
                                    + (" · demo file, no content]" if not stored else "]"))
                        d1, d2 = st.columns(2)
                        if stored:
                            d1.download_button("Download", partial(evidence_bytes, f["id"]), file_name=f["filename"], mime=f["mime"],
                                               key=f"dl_{f['id']}", icon=":material/download:", type="tertiary")
                        with d2.popover("Remove", icon=":material/delete:", type="tertiary"):
                            st.markdown(f"Remove **{f['filename']}** from this claim?")
                            if st.button("Remove file", key=f"rm_{f['id']}", type="primary"):
                                repo.delete_evidence(f["id"])
                                st.toast(f"Removed {f['filename']}", icon="🗑️")
                                st.rerun()
                    up = st.file_uploader("Add evidence", type=["pdf", "png", "jpg", "jpeg"],
                                          key=f"add_ev_{claim['id']}",
                                          help="Up to 15 MB. Identical files are stored once.")
                    if up is not None and st.button("Attach", key=f"attach_{claim['id']}", type="primary",
                                                    icon=":material/attach_file:"):
                        before = {f["id"] for f in files}
                        res = repo.attach_evidence(claim["id"], up.name, up.type, up.getvalue())
                        st.toast("This file is already attached to the claim." if res["id"] in before
                                 else f"Attached {up.name}", icon="📎")
                        st.rerun()

# ---- audit pack -------------------------------------------------------------------
with audit_tab:
    st.markdown(f"If {rec.get('body', 'ISC2')} audits your {rec['credential']} cycle, send this pack: a spreadsheet "
                "of every claim plus the evidence files, one folder per claim.")
    missing = len(entries) - with_proof
    if missing:
        st.warning(f"{missing} claim{'s have' if missing != 1 else ' has'} no evidence yet. They are listed in the "
                   "pack's README so you can see the gaps.", icon=":material/warning:")
    elif entries:
        st.success("Every claim has evidence attached.", icon=":material/verified:")
    st.caption(f"Keep this evidence until {keep_until:%B %Y} ({profile.retention_months_after_cycle} months after "
               "the cycle ends).")
    if entries:
        # A function: the evidence is read and zipped only on click.
        pack = partial(audit_pack, rec["credential"], entries, evidence, repo.get_evidence_payload)
        st.download_button(f"Download {rec['credential']} audit pack (.zip)", pack,
                           file_name=f"{rec['credential']}_cpe_audit_{today:%Y%m%d}.zip", mime="application/zip",
                           type="primary", icon=":material/folder_zip:")
