from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app_ui.components.widgets import badge, empty_state, money, priority_badge, status_badge
from app_ui.data.grid import (
    LABEL_TO_PRIORITY,
    GridChanges,
    activities_to_frame,
    describe_change,
    grid_changes,
    grid_fingerprint,
)
from app_ui.data.repository import get_repo
from app_ui.data.roadmap_io import (
    UploadError,
    export_frame,
    plan_import,
    read_upload,
    to_csv_bytes,
    to_xlsx_bytes,
)
from app_ui.data.roadmap_view import board_key, effort_text, timeline_bars, when_label
from backend.domain.enums import (
    OPEN_STATUSES,
    PRIORITY_LABELS,
    STATUS_GROUPS,
    ActivityType,
    Currency,
    DeliveryMethod,
    FundingSource,
    KnowledgeArea,
    Level,
    Status,
    status_group,
)

repo = get_repo()
profile = repo.get_profile()
today = repo.today
base = profile["base_currency"]
activities = repo.list_activities()
providers = {p["id"]: p for p in repo.list_providers()}  # learning sources, archived ones included
source_names = {i: p["name"] + (" (archived)" if p["archived"] else "") for i, p in providers.items()}

STATUS_OPTIONS = [s.value for s in Status]
TONE = {"late": "orange", "soon": "blue", "muted": "gray", "normal": "gray"}
# Timeline colours: reference categorical palette in fixed order; finished work recedes to gray.
GROUP_FILL = {"Planned": "#2a78d6", "Booked": "#eb6834", "In progress": "#1baf7a", "On hold": "#eda100",
              "Done": "#c3c2b7"}
DONE_PREVIEW = 5


def _d(v: str | None) -> date | None:
    return date.fromisoformat(v[:10]) if v else None


def source_link(provider_id: str | None) -> str | None:
    """A Markdown link to the activity's learning source. Names are user text, so they are escaped."""
    p = providers.get(provider_id or "")
    if p is None:
        return None
    name = "".join(f"\\{ch}" if ch in "\\`*_[]<>:$~" else ch for ch in p["name"])
    url = p["url"].replace("<", "%3C").replace(">", "%3E")
    return f"[{name}](<{url}>)"


def _activity_form(existing: dict | None) -> None:
    a = existing or {}
    enum_vals = lambda e: [x.value for x in e]  # noqa: E731

    def idx(options: list[str], value: str | None, default: int = 0) -> int:
        return options.index(value) if value in options else default

    with st.form(f"activity_{a.get('id', 'new')}", border=False):
        title = st.text_input("Title *", value=a.get("title", ""),
                              placeholder="e.g. SC-200 Security Operations Analyst exam")
        c1, c2, c3 = st.columns(3)
        types = enum_vals(ActivityType)
        a_type = c1.selectbox("Type", types, index=idx(types, a.get("activity_type")))
        code = c2.text_input("Code", value=a.get("code", ""), placeholder="SC-200")
        prios = list(PRIORITY_LABELS.values())
        priority = c3.selectbox("Priority", prios, index=a.get("priority", 2) if a.get("priority") is not None else 2,
                                help="5 – Parked keeps an item open but out of “Up next”.")
        if existing:
            c1, c2 = st.columns([1, 2])
            status = c1.selectbox("Status", STATUS_OPTIONS, index=idx(STATUS_OPTIONS, a.get("status")))
            pathway = c2.text_input("Certificate pathway / badge", value=a.get("pathway") or "")
        else:
            status, pathway = "planned", None
        c1, c2, c3 = st.columns(3)
        deliveries, levels, areas_ = enum_vals(DeliveryMethod), enum_vals(Level), enum_vals(KnowledgeArea)
        delivery = c1.selectbox("Delivery", deliveries, index=idx(deliveries, a.get("delivery_method")))
        level = c2.selectbox("Level", levels, index=idx(levels, a.get("level"), 1))
        area = c3.selectbox("Knowledge area", areas_, index=idx(areas_, a.get("knowledge_area"), 4))
        c1, c2, c3 = st.columns(3)
        start = c1.date_input("Start", value=_d(a.get("start_date")), format="YYYY-MM-DD")
        end = c2.date_input("End / due", value=_d(a.get("end_date")), format="YYYY-MM-DD")
        exam = c3.date_input("Exam date", value=_d(a.get("exam_date")), format="YYYY-MM-DD")
        c1, c2, c3 = st.columns(3)
        cost = c1.number_input("Cost", min_value=0.0, step=10.0, value=float(a.get("cost_amount") or 0))
        ccys, funds = enum_vals(Currency), enum_vals(FundingSource)
        ccy = c2.selectbox("Currency", ccys, index=idx(ccys, a.get("cost_currency") or base))
        funding = c3.selectbox("Funded by", funds, index=idx(funds, a.get("funding_source")))
        current = a.get("provider_id")
        sources = [None] + [i for i, p in providers.items() if not p["archived"] or i == current]
        provider_id = st.selectbox("Learning source", sources,
                                   index=sources.index(current) if current in sources else 0,
                                   format_func=lambda i: source_names.get(i, "Not set"))
        c1, c2 = st.columns(2)
        hours = c1.number_input("Expected effort (hours)", min_value=0.0, step=0.5,
                                value=round((a.get("duration_minutes") or 0) / 60, 2),
                                help="Your estimate when planning.")
        real = c2.number_input("Real effort (hours)", min_value=0.0, step=0.25, value=(
                               None if a.get("actual_minutes") is None else round(a["actual_minutes"] / 60, 2)),
                               placeholder="Not logged yet",
                               help="Time you really spent. Used to suggest CPE credits (1 hour ≈ 1 CPE). "
                                    "Leave empty until you know it.")
        if not existing:
            pathway = st.text_input("Certificate pathway / badge (optional)")
        comment = st.text_area("Comment", value=a.get("comment") or "", height=90, max_chars=4000,
                               placeholder="Notes, links, what went well, what to revisit…")
        saved = st.form_submit_button("Save changes" if existing else "Add to roadmap", type="primary")

    if saved:
        if not title.strip():
            st.error("A title is required.")
            return
        if start and end and end < start:
            st.error("End date is before the start date.")
            return
        rec = {
            "code": code.strip() or title.strip()[:16].upper(), "title": title.strip(), "activity_type": a_type,
            "delivery_method": delivery, "level": level, "knowledge_area": area, "status": status,
            "priority": LABEL_TO_PRIORITY[priority],
            "start_date": start.isoformat() if start else None, "end_date": end.isoformat() if end else None,
            "exam_date": exam.isoformat() if exam else None, "duration_minutes": int(round(hours * 60)),
            "actual_minutes": None if real is None else int(round(real * 60)),
            "cost_amount": cost, "cost_currency": ccy, "funding_source": funding, "pathway": pathway or "",
            "provider_id": provider_id,
            "comment": comment.strip() or None,
        }
        if existing:
            rec["id"] = existing["id"]
        repo.upsert_activity(rec)
        st.toast(f"{'Saved' if existing else 'Added'} “{title.strip()}”", icon="✅")
        st.rerun()

    if existing and (link := source_link(existing.get("provider_id"))):
        st.markdown(f":material/open_in_new: Open {link}")

    if existing:
        with st.expander("Delete this activity"):
            st.caption("This removes it from your roadmap. CPE claims you already logged are kept.")
            if st.button("Delete permanently", icon=":material/delete:", key=f"del_{existing['id']}"):
                repo.delete_activity(existing["id"])
                st.toast(f"Deleted “{existing['title']}”", icon="🗑️")
                st.rerun()


@st.dialog("New activity", width="large")
def new_activity_dialog() -> None:
    _activity_form(None)


@st.dialog("Edit activity", width="large")
def edit_activity_dialog(activity: dict) -> None:
    _activity_form(activity)


def _import_export(disabled: bool, help_text: str | None) -> None:
    """Export the whole roadmap as CSV or Excel, and import a file (see app_ui/data/roadmap_io.py)."""
    gen = st.session_state.get("rm_io_gen", 0)  # a new key clears the uploader after an import
    with st.popover("Import / export", icon=":material/swap_vert:", disabled=disabled, help=help_text):
        sources = list(providers.values())
        st.markdown("**Export**")
        st.caption("Your whole roadmap, not only what the filters show.")
        out = export_frame(activities, sources)
        c1, c2 = st.columns(2)
        c1.download_button("Excel (.xlsx)", data=to_xlsx_bytes(out), file_name="learntrack-roadmap.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/table_view:", width="stretch")
        c2.download_button("CSV (.csv)", data=to_csv_bytes(out), file_name="learntrack-roadmap.csv",
                           mime="text/csv", icon=":material/description:", width="stretch")

        st.divider()
        st.markdown("**Import**")
        st.caption("Rows with an Id change that activity. Rows without an Id, or with an Id not on your roadmap, "
                   "are added as new activities. Nothing is deleted. "
                   "If any row has a problem, nothing is imported.")
        uploaded = st.file_uploader("CSV or Excel file", type=["csv", "xlsx"], key=f"rm_io_file_{gen}",
                                    label_visibility="collapsed")
        if uploaded is None:
            return
        try:
            data = read_upload(uploaded.name, uploaded.getvalue())
        except UploadError as exc:
            st.error(str(exc), icon=":material/error:")
            return
        plan = plan_import(data, activities, sources, base)
        if not plan.ok:
            st.error(f"{len(plan.errors)} problem{'s' if len(plan.errors) != 1 else ''} in the file. "
                     "Nothing was imported; fix the file and upload it again.", icon=":material/error:")
            for err in plan.errors[:15]:
                st.markdown(f"- {err}")
            if len(plan.errors) > 15:
                st.caption(f"and {len(plan.errors) - 15} more")
            return
        st.info(f"Ready to import: {plan.summary()}.", icon=":material/fact_check:")
        if st.button(f"Import {plan.summary().lower()}", type="primary", icon=":material/upload:",
                     disabled=not (plan.new or plan.updates), width="stretch"):
            for rec in plan.new:
                repo.upsert_activity({k: v for k, v in rec.items() if k != "id"})
            for original, diff in plan.updates:
                repo.upsert_activity({"id": original["id"], **diff})
            st.session_state["rm_io_gen"] = gen + 1
            st.toast(f"Imported: {plan.summary()}", icon="📥")
            st.rerun()


# ---- header ----------------------------------------------------------------
st.title("Roadmap")
st.caption("Everything you plan to learn, are learning, or have finished.")

if not activities:
    empty_state("Your roadmap is empty.", "Add the first course, exam or webinar you plan.")
    empty_cols = st.columns([5, 1.6])
    with empty_cols[1]:
        _import_export(False, None)
    if st.button("New activity", icon=":material/add:", type="primary"):
        new_activity_dialog()
    st.stop()

open_items = [a for a in activities if a["status"] in OPEN_STATUSES]
labels = {a["id"]: when_label(a, today) for a in activities}
late = [a for a in open_items if (lbl := labels[a["id"]]) and lbl.tone == "late"]
next_90 = [a for a in open_items
           if any(d and today <= d <= today + timedelta(days=90)
                  for d in (_d(a.get("start_date")), _d(a.get("exam_date")), _d(a.get("end_date"))))]
spend = pd.DataFrame(repo.spend_summary())
to_pay = float(spend[spend["open"] & ~spend["committed"]]["amount_base"].sum()) if not spend.empty else 0.0

m1, m2, m3, m4 = st.columns(4)
m1.metric("Open items", len(open_items),
          f"{sum(a['status'] == 'it-happens-now' for a in activities)} in progress", delta_color="off",
          delta_arrow="off", border=True)
m2.metric("Scheduled next 90 days", len(next_90), border=True,
          help="Open items that start, end or have an exam in the next 90 days.")
m3.metric("Need an update", len(late), border=True,
          help="Open items whose date has passed, or failed exams without a retake date.")
m4.metric("Still to pay", money(to_pay, base), border=True,
          help=f"Cost of open items not paid yet, converted to {base}.")

# ---- filters ---------------------------------------------------------------
# The grid keeps pending edits by row position, so the rows under it must not change until they are saved.
_last_grid = st.session_state.get("roadmap_grid_key")
_grid_state = st.session_state.get(_last_grid, {}) if _last_grid else {}
grid_dirty = bool(_grid_state.get("edited_rows") or _grid_state.get("added_rows") or _grid_state.get("deleted_rows"))
lock_help = "Save or discard your grid changes first." if grid_dirty else None
io_cols = st.columns([5, 1.6])
with io_cols[1]:
    _import_export(grid_dirty, lock_help)
top = st.columns([2.4, 1.7, 1.7, 1.7, 1.3], vertical_alignment="bottom")
query = top[0].text_input("Search", placeholder="Search title, code, pathway, source or comment",
                          label_visibility="collapsed", icon=":material/search:", key="rm_query", disabled=grid_dirty, help=lock_help)
areas = top[1].multiselect("Knowledge area", [k.value for k in KnowledgeArea], placeholder="All areas",
                           label_visibility="collapsed", key="rm_areas", disabled=grid_dirty, help=lock_help)
types = top[2].multiselect("Type", [t.value for t in ActivityType], placeholder="All types",
                           label_visibility="collapsed", key="rm_types", disabled=grid_dirty, help=lock_help)
used_sources = [i for i in providers if any(a.get("provider_id") == i for a in activities)]
picked_sources = top[3].multiselect("Learning source", used_sources, format_func=source_names.get,
                                    placeholder="All sources", label_visibility="collapsed", key="rm_sources",
                                    disabled=grid_dirty, help=lock_help)
if top[4].button("New activity", icon=":material/add:", type="primary", width="stretch"):
    new_activity_dialog()


def visible(a: dict) -> bool:
    hay = " ".join(str(a.get(k) or "") for k in ("title", "code", "pathway", "comment"))
    hay = f"{hay} {source_names.get(a.get('provider_id'), '')}".lower()
    if query and query.lower() not in hay:
        return False
    if picked_sources and a.get("provider_id") not in picked_sources:
        return False
    if areas and a.get("knowledge_area") not in areas:
        return False
    return not (types and a.get("activity_type") not in types)


shown = [a for a in activities if visible(a)]
if query or areas or types or picked_sources:
    st.caption(f"Showing {len(shown)} of {len(activities)} items.")

board_tab, timeline_tab, grid_tab = st.tabs(["Board", "Timeline", "Grid"])

# ---- board -----------------------------------------------------------------
with board_tab:
    o1, o2, _ = st.columns([1.2, 1.2, 4])
    show_parked = o1.toggle("Show parked", value=True, help="Priority 5 – Parked items.")
    show_closed = o2.toggle("Show closed", value=False, help="Abandoned and failed-abandon items.")
    groups = [g for g in STATUS_GROUPS if show_closed or g != "Closed"]
    cols = st.columns(len(groups), gap="small")

    def move(activity_id: str) -> None:
        new = st.session_state[f"mv_{activity_id}"]
        repo.upsert_activity({"id": activity_id, "status": new})
        st.toast(f"Moved to {status_group(new)} ({new})", icon=":material/swap_horiz:")

    def card(a: dict) -> None:
        with st.container(border=True):
            parked = a.get("priority") == 5
            title = f":gray[{a['title']}]" if parked else f"**{a['title']}**"
            st.markdown(f"{title}  \n{badge(a['activity_type'], 'gray')} {priority_badge(a.get('priority'))}")
            lbl = labels[a["id"]]
            if lbl:
                icon = ":material/schedule:" if lbl.tone != "late" else ":material/warning:"
                st.markdown(f":{TONE[lbl.tone]}[{icon} {lbl.text}]")
            meta = [a.get("code") or ""]
            if effort := effort_text(a):
                meta.append(effort)
            if a.get("cost_amount"):
                meta.append(money(a["cost_amount"], a.get("cost_currency") or base))
            if link := source_link(a.get("provider_id")):
                st.caption(f":material/school: {link}")
            m_col, e_col = st.columns([4, 1], gap="small", vertical_alignment="center")
            m_col.caption(" · ".join(m for m in meta if m))
            if a.get("comment"):
                st.caption(f":material/chat_bubble: {a['comment'] if len(a['comment']) <= 60 else a['comment'][:58] + '…'}",
                           help=a["comment"] if len(a["comment"]) > 60 else None)
            if e_col.button(":material/edit:", key=f"ed_{a['id']}", help="Edit details", type="tertiary"):
                edit_activity_dialog(a)
            st.selectbox("Status", STATUS_OPTIONS, index=STATUS_OPTIONS.index(a["status"]),
                         key=f"mv_{a['id']}", on_change=move, args=(a["id"],), label_visibility="collapsed")

    for col, group in zip(cols, groups, strict=True):
        items = sorted((a for a in shown if status_group(a["status"]) == group
                        and (show_parked or a.get("priority") != 5)), key=board_key)
        with col:
            st.markdown(f"**{group}** {badge(str(len(items)), 'gray')}")
            if not items:
                st.caption("Nothing here.")
            preview = items[:DONE_PREVIEW] if group in ("Done", "Closed") else items
            for a in preview:
                card(a)
            if len(items) > len(preview):
                with st.expander(f"{len(items) - len(preview)} older"):
                    for a in items[len(preview):]:
                        card(a)
    st.caption(f"Change the status on a card to move it. Priority 5 items are **parked**: still open, but kept out "
               f"of “Up next”. Status {status_badge('abandon')} closes an item for good.")

# ---- timeline --------------------------------------------------------------
with timeline_tab:
    t1, _ = st.columns([2, 4])
    with_done = t1.toggle(f"Include work finished in {today.year}", value=False)
    window_start = date(today.year, 1, 1) if with_done else today - timedelta(days=60)
    all_bars = timeline_bars(shown, today, include_done_since=date(today.year, 1, 1) if with_done else None)
    bars = [b for b in all_bars if b.end > window_start]  # older open items show up as "Need an update" instead
    undated = [a for a in shown if a["status"] in OPEN_STATUSES and not any(
        a.get(k) for k in ("start_date", "end_date", "exam_date"))]
    if not bars:
        empty_state("Nothing to draw yet.", "Give roadmap items a start, end or exam date to see them here.")
    else:
        fig = go.Figure()
        for group, color in GROUP_FILL.items():
            mine = [b for b in bars if b.group == group]
            if not mine:
                continue
            fig.add_trace(go.Bar(
                name=group, orientation="h", y=[b.title for b in mine],
                base=[b.start.isoformat() for b in mine],
                x=[(b.end - b.start).days * 86_400_000 for b in mine],
                marker=dict(color=color, line=dict(color="white", width=2), cornerradius=4),
                customdata=[[f"{b.start:%d %b %Y}", f"{b.last:%d %b %Y}"] for b in mine],
                hovertemplate="<b>%{y}</b><br>%{customdata[0]} – %{customdata[1]}<extra>" + group + "</extra>",
            ))
        exams = [b for b in bars if b.exam]
        if exams:
            fig.add_trace(go.Scatter(
                name="Exam", mode="markers", y=[b.title for b in exams], x=[b.exam.isoformat() for b in exams],
                marker=dict(symbol="diamond", size=11, color="#0b0b0b", line=dict(color="white", width=2)),
                hovertemplate="<b>%{y}</b><br>Exam %{x|%d %b %Y}<extra></extra>",
            ))
        fig.add_vline(x=today.isoformat(), line_color="#8a8984", line_width=1, line_dash="dot")
        fig.add_annotation(x=today.isoformat(), y=1, yref="paper", text="Today", showarrow=False, xanchor="left",
                           xshift=4, yanchor="top", font=dict(size=11))
        fig.update_layout(
            barmode="overlay", height=90 + 30 * len({b.title for b in bars}), margin=dict(l=10, r=10, t=40, b=10),
            legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, xanchor="left"), bargap=0.3,
            xaxis=dict(type="date", range=[window_start.isoformat(),
                                           (today + timedelta(days=300)).isoformat()],
                       gridcolor="rgba(128,128,128,0.15)"),
            yaxis=dict(autorange="reversed", categoryorder="array",
                       categoryarray=list(dict.fromkeys(b.title for b in bars))),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        st.caption("Drag to pan, scroll to zoom, double-click to reset. Diamonds mark exam dates.")
    if undated:
        st.markdown(f"**Not scheduled yet** {badge(str(len(undated)), 'gray')}")
        st.markdown("  ".join(f"{badge(a['title'], 'gray')}" for a in undated))

# ---- grid ------------------------------------------------------------------
with grid_tab:
    df = activities_to_frame(shown)
    # A new key clears the editor: after save/discard (gen) and whenever the rows behind it change (fingerprint).
    gen = st.session_state.setdefault("roadmap_grid_gen", 0)
    grid_key = f"roadmap_grid_{gen}_{grid_fingerprint(shown)}"
    st.session_state["roadmap_grid_key"] = grid_key

    edited = st.data_editor(
        df,
        key=grid_key,
        hide_index=True,
        num_rows="dynamic",
        width="stretch",
        height=520,
        column_order=[c for c in df.columns if c != "id"],
        column_config={
            "code": st.column_config.TextColumn("Code", width="small", pinned=True),
            "title": st.column_config.TextColumn("Title", required=True, width="large", pinned=True),
            "activity_type": st.column_config.SelectboxColumn("Type", options=[t.value for t in ActivityType],
                                                              required=True, default="course"),
            "status": st.column_config.SelectboxColumn("Status", options=STATUS_OPTIONS, required=True,
                                                       default="planned"),
            "priority": st.column_config.SelectboxColumn("Priority", options=list(PRIORITY_LABELS.values()),
                                                         required=True, default=PRIORITY_LABELS[2]),
            "delivery_method": st.column_config.SelectboxColumn("Delivery", options=[d.value for d in DeliveryMethod]),
            "level": st.column_config.SelectboxColumn("Level", options=[lv.value for lv in Level]),
            "knowledge_area": st.column_config.SelectboxColumn("Area", options=[k.value for k in KnowledgeArea]),
            "start_date": st.column_config.DateColumn("Start", format="YYYY-MM-DD"),
            "end_date": st.column_config.DateColumn("End", format="YYYY-MM-DD"),
            "exam_date": st.column_config.DateColumn("Exam", format="YYYY-MM-DD"),
            "hours": st.column_config.NumberColumn("Expected h", min_value=0, step=0.25,
                                                   help="Expected effort in hours"),
            "real_hours": st.column_config.NumberColumn("Real h", min_value=0, step=0.25,
                                                        help="Real effort in hours; leave empty until logged"),
            "cost_amount": st.column_config.NumberColumn("Cost", min_value=0, step=1, format="%.2f"),
            "cost_currency": st.column_config.SelectboxColumn("Ccy", options=[c.value for c in Currency],
                                                              default=base),
            "funding_source": st.column_config.SelectboxColumn("Funded by", options=[f.value for f in FundingSource]),
            "provider_id": st.column_config.SelectboxColumn("Source", options=list(providers),
                                                            format_func=lambda i: source_names.get(i, i)),
            "pathway": st.column_config.TextColumn("Pathway"),
            "comment": st.column_config.TextColumn("Comment", width="large", max_chars=4000),
        },
    )

    state = st.session_state.get(grid_key, {})
    touched = bool(state.get("edited_rows") or state.get("added_rows") or state.get("deleted_rows"))
    archived = frozenset(i for i, p in providers.items() if p["archived"])
    changes = grid_changes(shown, edited, archived) if touched else GridChanges()
    has_work = bool(changes.added or changes.changed or changes.deleted)

    if not changes.dirty:
        st.caption("Edit cells, add rows at the bottom, or select rows and press Delete. Nothing is saved until you "
                   "press Save. Search and filters above also apply here.")
        if touched:
            st.caption(":gray[Your edits put the values back as they were: nothing to save.]")
    else:
        with st.container(border=True):
            st.markdown(f"**Unsaved changes** · {changes.summary()}")
            lines = [f":blue[:material/edit:] **{o['title']}**: {describe_change(o, f, source_names)}"
                     for o, f in changes.changed]
            lines += [f":green[:material/add_circle:] New: **{r['title']}**" for r in changes.added]
            lines += [f":red[:material/delete:] Delete: **{d['title']}**" for d in changes.deleted]
            if lines:
                st.markdown("  \n".join(lines[:12]))
                if len(lines) > 12:
                    with st.expander(f"{len(lines) - 12} more"):
                        st.markdown("  \n".join(lines[12:]))
            for err in changes.errors:
                st.error(err, icon=":material/error:")
            confirmed = True
            if changes.deleted:
                n = len(changes.deleted)
                confirmed = st.checkbox(f"Yes, delete {n} item{'s' if n != 1 else ''} for good",
                                        key=f"grid_del_ok_{gen}")
            c1, c2, c3 = st.columns([1.2, 1, 3.8], vertical_alignment="center")
            can_save = has_work and not changes.errors and confirmed
            if c1.button("Save changes", type="primary", icon=":material/save:", disabled=not can_save,
                         width="stretch"):
                for orig, fields in changes.changed:
                    repo.upsert_activity({"id": orig["id"], **fields})
                for rec in changes.added:
                    rec.pop("id", None)
                    rec["cost_currency"] = rec.get("cost_currency") or base
                    repo.upsert_activity(rec)
                for d in changes.deleted:
                    repo.delete_activity(d["id"])
                st.session_state["roadmap_grid_gen"] += 1
                st.session_state.pop("roadmap_grid_key", None)  # unlock the filters on this rerun
                st.toast(f"Roadmap saved: {changes.summary()}", icon="💾")
                st.rerun()
            if c2.button("Discard", icon=":material/undo:", width="stretch"):
                st.session_state["roadmap_grid_gen"] += 1
                st.session_state.pop("roadmap_grid_key", None)  # unlock the filters on this rerun
                st.rerun()
            hint = ("Fix the problems above to save." if changes.errors else
                    "Tick the box to confirm the deletion." if not confirmed else
                    "Search and filters are locked until you save or discard.")
            c3.caption(hint)
