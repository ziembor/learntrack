"""Development page (ADR-26): skills and practices in four perspectives, next to the roadmap of activities."""

from __future__ import annotations

import streamlit as st

from app_ui.components.widgets import badge, empty_state, escape_md
from app_ui.data.repository import get_repo
from backend.domain import development as dev
from backend.domain.development_catalog import STARTER_LISTS, suggestions
from backend.domain.enums import OPEN_STATUSES, ActivityType, KnowledgeArea

repo = get_repo()
profile = repo.get_profile()
today = repo.today
items = repo.list_development()
activities = {a["id"]: a for a in repo.list_activities()}
corporate = profile.get("tenant_kind") == "corporate"

PERSPECTIVES = list(dev.PERSPECTIVE_LABELS)
KIND_LABELS = {"skill": "Skill", "practice": "Practice"}
AREAS = [k.value for k in KnowledgeArea]


def level_label(level: int | None) -> str:
    return "Not assessed" if level is None else f"{level} – {dev.LEVEL_LABELS[level]}"


def save(rec: dict, message: str) -> bool:
    """Save, or show why not."""
    try:
        repo.upsert_development(rec)
    except ValueError as exc:
        st.error(str(exc), icon=":material/error:")
        return False
    except KeyError:
        st.error("This item or a linked activity no longer exists. Reload the page.", icon=":material/error:")
        return False
    st.toast(message, icon="✅")
    return True


def _item_form(existing: dict | None) -> None:
    d = existing or {}
    kind = d.get("kind") or st.radio("Type", list(KIND_LABELS), format_func=KIND_LABELS.get, horizontal=True,
                                     key="dv_new_kind", help="A skill is something you know or can do. "
                                                             "A practice is something you do regularly.")
    with st.form(f"dv_form_{d.get('id', 'new')}_{kind}", border=False):
        title = st.text_input("Title *", value=d.get("title", ""), max_chars=dev.MAX_TITLE, placeholder=(
            "e.g. Kubernetes troubleshooting" if kind == "skill" else "e.g. Read release notes"))
        c1, c2 = st.columns(2)
        perspective = c1.selectbox("Perspective", PERSPECTIVES, format_func=dev.PERSPECTIVE_LABELS.get,
                                   index=PERSPECTIVES.index(d.get("perspective", "today")),
                                   help="  \n".join(f"**{dev.PERSPECTIVE_LABELS[p]}**: {dev.PERSPECTIVE_HELP[p]}"
                                                    for p in PERSPECTIVES))
        area = c2.selectbox("Knowledge area", [None, *AREAS], format_func=lambda a: a or "Not set",
                            index=AREAS.index(d["knowledge_area"]) + 1 if d.get("knowledge_area") else 0)
        c1, c2 = st.columns(2)
        if kind == "skill":
            levels = [None, *dev.LEVEL_LABELS]
            fields = {
                "current_level": c1.selectbox("Level now", levels, format_func=level_label,
                                              index=levels.index(d.get("current_level"))),
                "target_level": c2.selectbox("Target level", levels[2:], format_func=level_label,
                                             index=d.get("target_level", 3) - 1),
            }
        else:
            states = list(dev.STATE_LABELS)
            fields = {
                "frequency": c1.text_input("How often", value=d.get("frequency", ""), max_chars=dev.MAX_FREQUENCY,
                                           placeholder="every week"),
                "practice_state": c2.selectbox("Do I do it?", states, format_func=dev.STATE_LABELS.get,
                                               index=states.index(d.get("practice_state", "not-started"))),
            }
        linked = st.multiselect("Roadmap activities that help", list(activities),
                                default=[i for i in d.get("activity_ids", []) if i in activities],
                                format_func=lambda i: activities[i]["title"], placeholder="None linked")
        note = st.text_area("Note", value=d.get("note", ""), height=90, max_chars=dev.MAX_NOTE,
                            placeholder="Where the gap shows, what to try next…",
                            help="Always private, also when you share the item." if corporate else None)
        shared = {}
        if corporate:
            shared = {"shared": st.toggle(
                "Share with my managers", value=d.get("shared", False),
                help="Managers / Auditors and Tenant Admins of your organisation see the title, perspective, level or "
                     "state. They never see your note.")}
        if st.form_submit_button("Save changes" if existing else "Add", type="primary"):
            rec = {"title": title, "perspective": perspective, "knowledge_area": area, "note": note,
                   "activity_ids": linked, **fields, **shared}
            rec |= {"id": d["id"]} if existing else {"kind": kind}
            if save(rec, f"{'Saved' if existing else 'Added'} “{title.strip()}”"):
                st.rerun()

    if existing:
        with st.expander("Delete this item"):
            st.caption("Linked roadmap activities are kept.")
            if st.button("Delete permanently", icon=":material/delete:", key=f"dv_del_{d['id']}"):
                repo.delete_development(d["id"])
                st.toast(f"Deleted “{d['title']}”", icon="🗑️")
                st.rerun()


@st.dialog("New skill or practice", width="large")
def new_dialog() -> None:
    _item_form(None)


@st.dialog("Edit", width="large")
def edit_dialog(item: dict) -> None:
    _item_form(item)


@st.dialog("Plan an activity")
def plan_dialog(item: dict) -> None:
    st.caption(f"Goes on your Roadmap, linked to **{escape_md(item['title'])}**. Add cost, exam date and other "
               "details there.")
    with st.form("dv_plan", border=False):
        title = st.text_input("Title *", placeholder="e.g. Workshop, book or course title", max_chars=500)
        a_type = st.selectbox("Type", [t.value for t in ActivityType], index=2)
        c1, c2 = st.columns(2)
        start = c1.date_input("Start", value=None, format="YYYY-MM-DD")
        end = c2.date_input("End / due", value=None, format="YYYY-MM-DD")
        if st.form_submit_button("Add to roadmap", type="primary"):
            title = title.strip()
            if not title:
                st.error("A title is required.")
            elif start and end and end < start:
                st.error("End date is before the start date.")
            else:
                created = repo.upsert_activity({
                    "code": title[:16].upper(), "title": title, "activity_type": a_type, "status": "planned",
                    "priority": 2, "knowledge_area": item.get("knowledge_area"),
                    "start_date": start.isoformat() if start else None, "end_date": end.isoformat() if end else None})
                if save({"id": item["id"], "activity_ids": [*item["activity_ids"], created["id"]]},
                        f"Added “{title}” to your roadmap"):
                    st.rerun()


@st.dialog("Starter lists", width="large")
def starter_dialog() -> None:
    st.caption("First drafts to choose from, not a standard. Tick what fits you and change the perspective if needed. "
               "You rate your own level afterwards.")
    name = st.selectbox("List", list(STARTER_LISTS), key="dv_starter_list")
    offers = suggestions(name, {i["starter_code"] for i in items if i.get("starter_code")})
    if not offers:
        st.success("You already added everything on this list.", icon=":material/check_circle:")
        return
    with st.form(f"dv_starter_{name}", border=False):
        picked = []
        for s in offers:
            c1, c2 = st.columns([4, 1.3], vertical_alignment="center")
            target = (f"skill, target: {dev.LEVEL_LABELS[s['target_level']].lower()}" if s["kind"] == "skill"
                      else f"practice, {s['frequency']}")
            ticked = c1.checkbox(f"{s['title']}  \n:gray[{target}]", key=f"dv_pick_{s['starter_code']}")
            where = c2.selectbox("Perspective", PERSPECTIVES, format_func=dev.PERSPECTIVE_LABELS.get,
                                 index=PERSPECTIVES.index(s["perspective"]), label_visibility="collapsed",
                                 key=f"dv_where_{s['starter_code']}")
            if ticked:
                picked.append(s | {"perspective": where})
        if st.form_submit_button("Add selected", type="primary", icon=":material/playlist_add:"):
            if not picked:
                st.error("Tick at least one item.")
                return
            try:
                for rec in picked:
                    repo.upsert_development(rec)
            except ValueError as exc:
                st.error(str(exc), icon=":material/error:")
                return
            st.toast(f"Added {len(picked)} item{'s' if len(picked) != 1 else ''}", icon="✅")
            st.rerun()


# ---- header ----------------------------------------------------------------
st.title("Development")
st.caption("The skills and practices you want, whether or not a certificate exists for them."
           + (" Private to you, unless you share an item." if corporate else ""))

if not items:
    empty_state("Your development plan is empty.",
                "Start from a list for your role, or add the first skill or practice yourself.")
actions = st.container(horizontal=True)
if actions.button("New item", icon=":material/add:", type="primary" if items else "secondary"):
    new_dialog()
if actions.button("Add from starter lists", icon=":material/playlist_add:",
                  type="secondary" if items else "primary"):
    starter_dialog()
if not items:
    st.stop()

open_items = [i for i in items if not i["achieved_on"]]
achieved = sorted((i for i in items if i["achieved_on"]), key=lambda i: i["achieved_on"], reverse=True)
rerate = {i["id"]: dev.to_rerate(i, activities) for i in open_items}
due = {i["id"] for i in open_items if dev.needs_review(i, today)}

m1, m2, m3, m4 = st.columns(4)
m1.metric("Gaps from yesterday", sum(i["perspective"] == "yesterday" and not dev.is_met(i) for i in open_items),
          border=True, help="Things you should already know or do, and don't yet.")
m2.metric("Not assessed", sum(i["kind"] == "skill" and i["current_level"] is None for i in open_items), border=True,
          help="Skills without a level now. Rate them to see the gap.")
m3.metric("To review", len(due | {i for i, done in rerate.items() if done}), border=True,
          help="Coming year items not reviewed for 90 days, Future items for 180 days, and items with a linked "
               "activity you finished since you last rated them.")
m4.metric("Achieved", len(achieved), border=True)

filters = st.container(horizontal=True, vertical_alignment="bottom")
kind_pick = filters.segmented_control("Show", ["all", *KIND_LABELS], default="all", key="dv_kind",
                                 label_visibility="collapsed",
                                 format_func=lambda k: {"all": "All", "skill": "Skills", "practice": "Practices"}[k])
area_pick = filters.multiselect("Knowledge area", AREAS, placeholder="All areas", label_visibility="collapsed",
                                 key="dv_areas", width=320)
shown = [i for i in open_items if kind_pick in (None, "all", i["kind"])
         and (not area_pick or i["knowledge_area"] in area_pick)]


# ---- board -----------------------------------------------------------------
def change(item: dict, field: str, key: str) -> None:
    repo.upsert_development({"id": item["id"], field: st.session_state[key]})
    st.toast(f"Updated “{item['title']}”", icon="✅")


def picker(item: dict, field: str, label: str, options: list, fmt) -> None:
    """A select box that saves at once. The value is part of the key, so an edit elsewhere is never hidden."""
    key = f"dv_{field}_{item['id']}_{item[field]}"
    st.selectbox(label, options, index=options.index(item[field]), format_func=fmt, key=key, on_change=change,
                 args=(item, field, key))


def card(i: dict) -> None:
    with st.container(border=True):
        tags = [badge(KIND_LABELS[i["kind"]], "blue" if i["kind"] == "skill" else "violet")]
        if i["knowledge_area"]:
            tags.append(badge(i["knowledge_area"], "gray"))
        if i["shared"]:
            tags.append(badge("Shared", "orange"))
        st.markdown(f"**{escape_md(i['title'])}**  \n{' '.join(tags)}")

        if i["kind"] == "skill":
            left = dev.gap(i)
            state = (":orange[:material/help: Not assessed]" if left is None else
                     ":green[:material/check_circle: Target reached]" if left == 0 else
                     f":material/trending_up: {left} level{'s' if left != 1 else ''} to go")
            st.markdown(f"{state} · target: {dev.LEVEL_LABELS[i['target_level']].lower()}")
            picker(i, "current_level", "Level now", [None, *dev.LEVEL_LABELS], level_label)
        else:
            st.markdown(f":material/event_repeat: {escape_md(i['frequency']) or 'No frequency set'}")
            picker(i, "practice_state", "Do I do it?", list(dev.STATE_LABELS), dev.STATE_LABELS.get)

        linked = [activities[a] for a in i["activity_ids"] if a in activities]
        if linked:
            done = len(dev.finished_links(i, activities))
            running = sum(a["status"] in OPEN_STATUSES for a in linked)
            st.caption(f":material/map: {len(linked)} on the roadmap · {done} done, {running} open",
                       help="  \n".join(f"{escape_md(a['title'])} ({a['status']})" for a in linked))
        if i["note"]:
            short = i["note"] if len(i["note"]) <= 60 else i["note"][:58] + "…"
            st.caption(f":material/chat_bubble: {escape_md(short)}",
                       help=escape_md(i["note"]) if short != i["note"] else None)

        if rerate[i["id"]] or i["id"] in due:
            if rerate[i["id"]]:
                names = ", ".join(escape_md(activities[a]["title"]) for a in rerate[i["id"]])
                st.markdown(f":blue[:material/school: You finished {names}. Has anything changed?]")
            else:
                st.markdown(":blue[:material/update: Time to review. Does it still belong here?]")
                picker(i, "perspective", "Perspective", PERSPECTIVES, dev.PERSPECTIVE_LABELS.get)
            if st.button("Still right", key=f"dv_ok_{i['id']}", icon=":material/done:", width="stretch"):
                repo.upsert_development({"id": i["id"], "reviewed": True})
                st.rerun()
        if dev.is_met(i) and st.button("Mark as achieved", key=f"dv_done_{i['id']}", type="primary",
                                       icon=":material/flag:", width="stretch"):
            repo.upsert_development({"id": i["id"], "achieved": True})
            st.toast(f"Achieved: “{i['title']}”", icon="🎉")
            st.rerun()
        row = st.container(horizontal=True)
        if row.button("Edit", key=f"dv_edit_{i['id']}", icon=":material/edit:", type="tertiary"):
            edit_dialog(i)
        if row.button("Plan", key=f"dv_plan_{i['id']}", icon=":material/add_task:", type="tertiary",
                     help="Add an activity to the Roadmap that helps with this"):
            plan_dialog(i)


for col, p in zip(st.columns(4, gap="small"), PERSPECTIVES, strict=True):
    mine = sorted((i for i in shown if i["perspective"] == p), key=dev.sort_key)
    with col:
        st.markdown(f"**{dev.PERSPECTIVE_LABELS[p]}** {badge(str(len(mine)), 'gray')}")
        st.caption(dev.PERSPECTIVE_HELP[p])
        if not mine:
            st.caption("Nothing here.")
        for i in mine:
            card(i)

# ---- achieved --------------------------------------------------------------
if achieved:
    with st.expander(f"Achieved ({len(achieved)})", icon=":material/flag:"):
        for i in achieved:
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            result = (dev.LEVEL_LABELS[i["current_level"]].lower() if i["kind"] == "skill"
                      else i["frequency"] or "regularly")
            c1.markdown(f"**{escape_md(i['title'])}** · {escape_md(result)} · :gray[{i['achieved_on']}]")
            if c2.button("Reopen", key=f"dv_reopen_{i['id']}", icon=":material/undo:"):
                repo.upsert_development({"id": i["id"], "achieved": False})
                st.rerun()
