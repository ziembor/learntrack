"""Learning sources (ADR-20): platform, tenant and user lists. Pure data and rules, no I/O.

The rules here are the single definition used by the API, the mock repository and the seeder.
The database enforces the same limits again (CHECK constraints in migration 0006).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

SCOPES = ("platform", "tenant", "user")
MAX_NAME = 200
MAX_URL = 2000
URL_PATTERN = re.compile(r"https?://[^/\s]\S*", re.IGNORECASE)

# The standard platform list as (code, name, url). Codes never change: other data refers to entries by them.
# Migration 0006 holds a frozen copy, so changing this list needs a new migration as well.
PLATFORM_PROVIDERS: tuple[tuple[str, str, str], ...] = (
    ("mslearn", "Microsoft Learn", "https://learn.microsoft.com"),
    ("isc2", "ISC2", "https://www.isc2.org"),
    ("isaca", "ISACA", "https://www.isaca.org"),
    ("pmi", "PMI", "https://www.pmi.org"),
    ("comptia", "CompTIA", "https://www.comptia.org"),
    ("coursera", "Coursera", "https://www.coursera.org"),
    ("udemy", "Udemy", "https://www.udemy.com"),
    ("pluralsight", "Pluralsight", "https://www.pluralsight.com"),
)


def clean_provider(name: Any, url: Any) -> tuple[str, str]:
    """Trim and check a learning source's name and link. Raises ValueError with a message for the user."""
    name = name.strip() if isinstance(name, str) else ""
    url = url.strip() if isinstance(url, str) else ""
    if not 1 <= len(name) <= MAX_NAME:
        raise ValueError(f"Enter a name of up to {MAX_NAME} characters.")
    if len(url) > MAX_URL or not URL_PATTERN.fullmatch(url):
        raise ValueError("Enter a link that starts with http:// or https://.")
    return name, url


def code_for(name: str, taken: set[str]) -> str:
    """A stable code made from the name at creation time, unique within one list (never changed afterwards)."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "source"
    code, n = base, 2
    while code in taken:
        code, n = f"{base}-{n}", n + 1
    return code


def upsert_in_list(rows: list[dict[str, Any]], rec: dict[str, Any], *, scope: str,
                   new_id: Callable[[], str], duplicate: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Mock-side twin of ``WorkspaceStore.save_provider``: add or change one entry in a plain list.

    Returns (the saved entry, its state before the change or None). Unknown id: KeyError.
    """
    row = None
    if rec.get("id"):
        row = next((r for r in rows if r["id"] == rec["id"]), None)
        if row is None:
            raise KeyError(rec["id"])
    name, url = clean_provider(rec.get("name", row and row["name"]), rec.get("url", row and row["url"]))
    if any(r is not row and r["name"].lower() == name.lower() for r in rows):
        raise ValueError(duplicate)
    before = None
    if row is None:
        row = {"id": new_id(), "scope": scope, "code": rec.get("code") or code_for(name, {r["code"] for r in rows}),
               "name": name, "url": url, "archived": False}
        rows.append(row)
    else:
        before = dict(row)
        row.update(name=name, url=url)
        if "archived" in rec:
            row["archived"] = bool(rec["archived"])
    return dict(row), before


def remove_in_list(rows: list[dict[str, Any]], provider_id: str, *, in_use: bool) -> str:
    """Archive an entry that any activity uses, delete an unused one (ADR-20). Returns "archived" or "deleted"."""
    row = next((r for r in rows if r["id"] == provider_id), None)
    if row is None:
        raise KeyError(provider_id)
    if in_use:
        row["archived"] = True
        return "archived"
    rows.remove(row)
    return "deleted"
