"""Sidebar below the page navigation: who you are, a glance at what matters, quick links, prototype controls."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from app_ui.components.widgets import STATE_COLORS, badge, num
from app_ui.data.insights import PAGE_CPE, PAGE_ROADMAP
from app_ui.data.repository import data_mode
from app_ui.data.sidebar_view import glance, in_days

STATIC = Path(__file__).resolve().parent.parent / "static"
PAGE_DASHBOARD = "pages/01_dashboard.py"
KIND_ICON = {"Exam": ":material/school:", "Expires": ":material/event_busy:", "AMF due": ":material/payments:",
             "Cycle ends": ":material/hourglass_bottom:", "Starts": ":material/play_circle:", "Due": ":material/flag:"}


def _you(profile: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown(f"**{profile['display_name']}** {badge(profile['base_currency'], 'blue')}")
        if profile.get("headline"):
            st.caption(profile["headline"])


def _at_a_glance(repo: Any, today: date) -> None:
    cycles = repo.cycle_summary()
    g = glance(today, repo.list_activities(), repo.list_credentials(), cycles, repo.list_cpe_entries(),
               {e["entry_id"] for e in repo.list_evidence()})
    st.markdown("**At a glance**")
    if cycles:
        rec, prog, _ = cycles[0]
        st.progress(prog.pct, text=f"{rec['credential']} · {num(prog.counted_total)}/{num(prog.required_total)} CPE "
                                   f"{badge(prog.state, STATE_COLORS[prog.state])}")
    if g.urgent or g.to_check:
        parts = ([f"{g.urgent} urgent"] if g.urgent else []) + ([f"{g.to_check} to check"] if g.to_check else [])
        icon = ":material/error:" if g.urgent else ":material/notifications:"
        st.page_link(PAGE_DASHBOARD, label=" · ".join(parts), icon=icon, help="Open Needs attention on the dashboard")
    else:
        st.page_link(PAGE_DASHBOARD, label="All clear", icon=":material/check_circle:")
    if g.next_event:
        e = g.next_event
        st.caption(f"Next deadline · {e.kind.lower()} {in_days(e.when, today)}")
        st.page_link(e.page, label=e.title, icon=KIND_ICON.get(e.kind, ":material/event:"),
                     help=f"{e.title}: {e.kind.lower()} on {e.when:%A, %d %B %Y}")


def _quick_links() -> None:
    st.markdown("**Quick add**")
    st.page_link(PAGE_ROADMAP, label="Plan an activity", icon=":material/add_circle:")
    st.page_link(PAGE_CPE, label="Log a CPE claim", icon=":material/note_add:")


def _prototype(repo: Any, on_switch: Callable[[], None]) -> None:
    personas = repo.list_personas()
    labels = {p["id"]: p["display_name"] or f"{p['id'].title()} (new user)" for p in personas}
    st.selectbox(
        "Demo user", options=list(labels), format_func=labels.get,
        index=list(labels).index(st.session_state.persona_id), key="_persona_pick", on_change=on_switch,
        help="Prototype only: replaces sign-in. Each demo user keeps their own edits for this browser session.",
    )
    fx = repo.fx_info()
    mode = data_mode()
    with st.popover("Data", icon=":material/database:", width="stretch"):
        st.caption(f"FX rates as of {fx['as_of']} · {fx['source']}")
        st.caption("Demo fixtures, kept in this browser session only." if mode == "mock"
                   else "Saved in PostgreSQL through the LearnTrack API.")
        st.download_button("Export my data (.json)", repo.export_json(), file_name=f"learntrack_{repo.persona_id}.json",
                           mime="application/json", icon=":material/download:", width="stretch")
        st.markdown("**Reset this demo user?** Your edits are discarded.")
        if st.button("Reset demo data", icon=":material/restart_alt:", type="primary", width="stretch"):
            repo.reset()
            for k in [k for k in st.session_state if str(k).startswith("ob_")]:  # restart the first-run wizard
                del st.session_state[k]
            st.toast("Demo data reloaded", icon="🔄")
            st.rerun()
    st.caption(f"Prototype · {'demo data' if mode == 'mock' else 'API mode'}")


def render(repo: Any, profile: dict[str, Any], today: date, on_switch: Callable[[], None]) -> None:
    st.logo(str(STATIC / "logo.svg"), size="large", icon_image=str(STATIC / "icon.svg"))
    with st.sidebar:
        if profile.get("onboarded"):
            _you(profile)
            _at_a_glance(repo, today)
            st.divider()
            _quick_links()
            st.divider()
        _prototype(repo, on_switch)
