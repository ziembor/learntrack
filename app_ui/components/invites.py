"""The question an invited person answers before joining an organisation (ADR-28)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from backend.domain.team import ROLE_LABELS

_KEY = "_pending_invites"


def pending(repo: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Open invites of someone in a personal workspace. Asked once per browser session, not on every click."""
    if repo.auth_mode != "oidc" or profile.get("tenant_kind") != "personal":
        return []
    if _KEY not in st.session_state:
        st.session_state[_KEY] = repo.list_my_invites()
    return st.session_state[_KEY]


def _answer(action, invite: dict[str, Any], done: str) -> None:
    try:
        action(invite["id"])
    except (KeyError, ValueError):
        st.toast("This invite is no longer open.", icon=":material/info:")
    else:
        st.toast(done, icon="✅")
    st.session_state.pop(_KEY, None)
    st.rerun()


def render(repo: Any, invites: list[dict[str, Any]]) -> None:
    st.markdown("## You are invited")
    st.markdown("If you accept, your learning data moves into the organisation's workspace:\n"
                "- its managers see your name, learning hours by knowledge area, credentials and employer-funded "
                "costs, and can export your CPE claims with their evidence files;\n"
                "- development items stay private until you share them;\n"
                "- the organisation sets the base currency.\n\n"
                "If you leave later, your data goes with you.")
    for invite in invites:
        with st.container(border=True):
            st.text(invite["organisation"])  # plain text: the name was typed by someone else
            st.caption(f"Your role: {ROLE_LABELS.get(invite['role'], invite['role'])}")
            c1, c2, _ = st.columns([1, 1, 3])
            if c1.button("Accept", type="primary", key=f"accept_{invite['id']}"):
                _answer(repo.accept_invite, invite, f"You joined {invite['organisation']}")
            if c2.button("Decline", key=f"decline_{invite['id']}"):
                _answer(repo.decline_invite, invite, "Invite declined")
    if st.button("Decide later", type="tertiary"):
        st.session_state[_KEY] = []
        st.rerun()
