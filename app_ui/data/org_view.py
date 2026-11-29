"""Pure helpers for the Organisation page (kept out of the page so they can be tested)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

NONE = "—"  # the "no cost center" choice in the members grid


def member_changes(before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]],
                   role_by_label: Mapping[str, str], cc_by_code: Mapping[str, str]) -> list[tuple[str, dict]]:
    """Grid rows (id, Role label, Cost center code) before/after editing -> [(member_id, update_member kwargs)].

    Promotions to Tenant Admin come first, so handing the role over in one save never trips the
    last-admin rule halfway through.
    """
    out = []
    for b, a in zip(before, after, strict=True):
        kw: dict[str, Any] = {}
        if b["Role"] != a["Role"]:
            kw["role"] = role_by_label[a["Role"]]
        if b["Cost center"] != a["Cost center"]:
            if a["Cost center"] in (NONE, None):
                kw["clear_cost_center"] = True
            else:
                kw["cost_center_id"] = cc_by_code[a["Cost center"]]
        if kw:
            out.append((a["id"], kw))
    return sorted(out, key=lambda c: c[1].get("role") != "tenant_admin")
