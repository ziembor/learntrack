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
from backend.domain.workspace import open_cycles
from backend.version import VERSION

STATIC = Path(__file__).resolve().parent.parent / "static"
PAGE_DASHBOARD = "pages/01_dashboard.py"
KIND_ICON = {"Exam": ":material/school:", "Expires": ":material/event_busy:", "AMF due": ":material/payments:",
             "Cycle ends": ":material/hourglass_bottom:", "Starts": ":material/play_circle:", "Due": ":material/flag:"}


def _you(profile: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown(f"**{profile['display_name']}** {badge(profile['base_currency'], 'blue')}")
        if profile.get("headline"):
            st.caption(profile["headline"])


def _notifications(repo: Any, today: date) -> None:
    """Alerts created by the daily background job (ADR-17): expiry at 90/60/30 days."""
    unread = repo.list_notifications(unread_only=True)
    if not unread:
        return
    n = len(unread)
    with st.popover(f"{n} new alert{'s' if n != 1 else ''}", icon=":material/notifications_active:",
                    width="stretch"):
        for item in unread[:8]:
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.markdown(f"**{item['title']}**  \n:gray[{item['body']}]")
            if c2.button("", icon=":material/done:", key=f"nread_{item['id']}", help="Mark as read"):
                repo.mark_notifications_read([item["id"]])
                st.rerun()
        if n > 8:
            st.caption(f"and {n - 8} more")
        if st.button("Mark all as read", icon=":material/done_all:", width="stretch"):
            repo.mark_notifications_read()
            st.rerun()


def _at_a_glance(repo: Any, today: date) -> None:
    cycles = open_cycles(repo.cycle_summary())
    g = glance(today, repo.list_activities(), repo.list_credentials(), cycles, repo.list_cpe_entries(),
               {e["entry_id"] for e in repo.list_evidence()}, repo.list_development())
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


def _account(profile: dict[str, Any], auth: dict[str, Any]) -> None:
    from app_ui.components.signin import provider_name, same_tab_button

    who = profile.get("email") or profile.get("display_name") or "you"
    st.caption(f"Signed in as **{who}** · {provider_name(auth.get('issuer'))}")
    same_tab_button("Sign out", auth["logout_url"], primary=False)


def _prototype(repo: Any, profile: dict[str, Any], on_switch: Callable[[], None],
               auth: dict[str, Any] | None) -> None:
    if auth:
        _account(profile, auth)
    else:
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
        st.download_button("Export my data (.json)", repo.export_json, file_name=f"learntrack_{repo.persona_id}.json",
                           mime="application/json", icon=":material/download:", width="stretch")
        if not auth:
            st.markdown("**Reset this demo user?** Your edits are discarded.")
            if st.button("Reset demo data", icon=":material/restart_alt:", type="primary", width="stretch"):
                repo.reset()
                for k in [k for k in st.session_state if str(k).startswith("ob_")]:  # restart the first-run wizard
                    del st.session_state[k]
                st.toast("Demo data reloaded", icon="🔄")
                st.rerun()
    prototype = "" if auth else f" · prototype, {'demo data' if mode == 'mock' else 'API mode'}"
    st.caption(f"LearnTrack {VERSION}{prototype}")


def render(repo: Any, profile: dict[str, Any], today: date, on_switch: Callable[[], None],
           auth: dict[str, Any] | None = None) -> None:
    """`auth` is the API's sign-in config in OIDC mode (account + sign-out instead of the demo switcher)."""
    st.logo(str(STATIC / "logo.svg"), size="large", icon_image=str(STATIC / "icon.svg"))
    with st.sidebar:
        if profile.get("onboarded"):
            _you(profile)
            _notifications(repo, today)
            _at_a_glance(repo, today)
            st.divider()
            _quick_links()
            st.divider()
        _prototype(repo, profile, on_switch, auth)
