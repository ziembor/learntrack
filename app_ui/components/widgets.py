"""Small shared UI pieces so pages look and behave the same."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from backend.domain.enums import PRIORITY_LABELS, status_group

GROUP_COLORS = {
    "Planned": "blue",
    "Booked": "violet",
    "In progress": "orange",
    "On hold": "gray",
    "Done": "green",
    "Closed": "red",
}

STATE_COLORS = {"complete": "green", "on-track": "blue", "behind": "orange", "grace": "red", "lapsed": "red"}


def badge(text: str, color: str = "gray") -> str:
    """Inline markdown badge."""
    return f":{color}-badge[{text}]"


def escape_md(text: str) -> str:
    """User text shown as it was typed, with no Markdown, links or colours."""
    return "".join(f"\\{ch}" if ch in "\\`*_[]<>:$~#" else ch for ch in text)


def status_badge(status: str) -> str:
    return badge(status, GROUP_COLORS.get(status_group(status), "gray"))


def priority_badge(priority: int | None) -> str:
    if priority is None:
        return ""
    color = {0: "red", 1: "orange", 2: "blue"}.get(int(priority), "gray")
    return badge(PRIORITY_LABELS.get(int(priority), str(priority)), color)


def num(value: Any) -> str:
    """Compact number: 66 not 66.00, 1.25 stays 1.25."""
    return f"{float(value):g}"


def money(amount: float | int, ccy: str) -> str:
    return f"{amount:,.0f} {ccy}".replace(",", " ")


def parse_date(value: Any) -> date | None:
    if value in (None, "") or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def expiry_badge(expires: Any, today: date) -> str:
    d = parse_date(expires)
    if d is None:
        return badge("No expiry", "gray")
    days = (d - today).days
    if days < 0:
        return badge(f"Expired {-days} days ago", "red")
    if days <= 30:
        return badge(f"Expires in {days} days", "red")
    if days <= 90:
        return badge(f"Expires in {days} days", "orange")
    return badge(f"Active · until {d:%d %b %Y}", "green")


def empty_state(message: str, hint: str = "") -> None:
    with st.container(border=True):
        st.markdown(f"**{message}**")
        if hint:
            st.caption(hint)
