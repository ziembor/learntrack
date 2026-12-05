"""Learning sources (ADR-20): the editor used on Settings, Organisation and Platform, and the read-only lists."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st

from app_ui.components.widgets import empty_state

Record = dict


def _attempt(action: Callable[[], str | None], success: str) -> None:
    """Run a write: show the reason when it is refused (the API's message), otherwise toast and rerun.

    `action` may return the toast text; None means the `success` text.
    """
    try:
        message = action()
    except (ValueError, PermissionError, KeyError) as exc:
        st.error(str(exc).strip("'\""), icon=":material/error:")
        return
    st.toast(message or success, icon="✅")
    st.rerun()


def sources_table(entries: list[Record]) -> None:
    """Name, link and status of learning sources, read-only."""
    if not entries:
        st.caption(":gray[None yet.]")
        return
    st.dataframe(pd.DataFrame([{"Name": e["name"], "Link": e["url"],
                                "Status": "Archived" if e["archived"] else "Active"} for e in entries]),
                 hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link")})


def manage_sources(key: str, entries: list[Record], save: Callable[[Record], Record],
                   remove: Callable[[str], str], *, empty: str) -> None:
    """Add, change, archive and remove the entries of one list. `save` and `remove` are the repository's."""
    if entries:
        sources_table(entries)
    else:
        empty_state(empty, "Add one below.")
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Add or change a learning source**")
        target = st.selectbox("Learning source", [None, *entries], key=f"{key}_target",
                              format_func=lambda e: "New learning source" if e is None else e["name"])
        t = target or {}
        with st.form(f"{key}_form_{t.get('id', 'new')}", clear_on_submit=target is None):
            name = st.text_input("Name", value=t.get("name", ""), max_chars=200, placeholder="e.g. Microsoft Learn")
            url = st.text_input("Link", value=t.get("url", ""), max_chars=2000, placeholder="https://learn.example.com")
            if st.form_submit_button("Save learning source", type="primary"):
                rec = {"id": t.get("id"), "name": name, "url": url}
                _attempt(lambda: save(rec) and None, f"{name.strip()} saved")
        if target and target["archived"]:
            st.caption("Archived: pickers don't offer it, but the activities that use it keep it.")
            if st.button("Restore", key=f"{key}_restore", icon=":material/restore:"):
                _attempt(lambda: save({"id": target["id"], "archived": False}) and None, f"{target['name']} restored")
    with right:
        st.markdown("**Remove a learning source**")
        gone = st.selectbox("Learning source to remove", entries, index=None, placeholder="Pick one",
                            format_func=lambda e: e["name"], key=f"{key}_remove")
        st.caption("Removed when no activity uses it. Otherwise it is archived: hidden from pickers, still shown "
                   "on the activities that have it.")
        if st.button("Remove", disabled=gone is None, icon=":material/delete:", key=f"{key}_remove_btn"):
            def do_remove() -> str:
                outcome = remove(gone["id"])
                return (f"{gone['name']} removed" if outcome == "deleted"
                        else f"{gone['name']} archived: the activities that use it keep it")
            _attempt(do_remove, f"{gone['name']} removed")
