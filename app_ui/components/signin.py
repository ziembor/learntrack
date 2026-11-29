"""Sign-in screen and sign-out link for OIDC mode (ADR-16).

The UI never sees tokens: it links (same tab) to the API's /auth/login, and the API sends the browser
back with an HttpOnly session cookie that Streamlit reads server-side.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import streamlit as st

STATIC = Path(__file__).resolve().parent.parent / "static"

# Streamlit's link_button always opens a new tab; the sign-in redirect must stay in this one.
_BUTTON_CSS = (
    "display:inline-flex;align-items:center;justify-content:center;width:100%;box-sizing:border-box;"
    "padding:0.55rem 1rem;border-radius:0.5rem;font-weight:600;text-decoration:none;"
)


def same_tab_button(label: str, url: str, primary: bool = True) -> None:
    style = _BUTTON_CSS + ("background:#2563eb;color:#fff;border:1px solid #2563eb;" if primary
                           else "background:transparent;color:inherit;border:1px solid rgba(128,128,128,.45);")
    st.markdown(f'<a href="{escape(url)}" target="_self" style="{style}">{escape(label)}</a>',
                unsafe_allow_html=True)


def provider_name(issuer: str | None) -> str:
    host = (urlsplit(issuer).hostname or "") if issuer else ""
    known = {"login.microsoftonline.com": "Microsoft Entra ID", "accounts.google.com": "Google"}
    if host in known:
        return known[host]
    if host.endswith(".okta.com"):
        return "Okta"
    if host in ("127.0.0.1", "localhost"):
        return "the local test sign-in"
    return host or "your organisation"


def wrong_host(cfg: dict[str, Any]) -> str | None:
    """The session cookie belongs to the API's host name. If the UI was opened under another name
    (localhost vs 127.0.0.1), the browser will not send it here."""
    api_host = urlsplit(cfg.get("login_url") or "").hostname
    here = urlsplit(st.context.url or "")
    if api_host and here.hostname and here.hostname != api_host:
        port = f":{here.port}" if here.port else ""
        return f"{here.scheme}://{api_host}{port}{here.path}"
    return None


def render(cfg: dict[str, Any], reason: str | None = None) -> None:
    st.logo(str(STATIC / "logo.svg"), size="large", icon_image=str(STATIC / "icon.svg"))
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        st.space("large")
        with st.container(border=True):
            st.image(str(STATIC / "logo.svg"), width=220)
            st.markdown("#### Sign in")
            st.caption("Your learning roadmap, the credentials you hold, and the CPE credits that keep them valid.")
            moved = wrong_host(cfg)
            if moved:
                st.warning(f"Open LearnTrack at **{moved}** so your sign-in is remembered.",
                           icon=":material/swap_horiz:")
                same_tab_button("Go there", moved, primary=False)
            else:
                if reason:
                    st.info(reason, icon=":material/lock_clock:")
                return_to = st.context.url or None
                url = cfg["login_url"] + (f"?{urlencode({'return_to': return_to})}" if return_to else "")
                same_tab_button(f"Sign in with {provider_name(cfg.get('issuer'))}", url)
            st.caption("LearnTrack keeps your sign-in on its server. Your browser only holds a session cookie.")
