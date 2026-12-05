"""Learning providers, shown to users as "Learning sources" (ADR-20). Pure data, no I/O."""

from __future__ import annotations

SCOPES = ("platform", "tenant", "user")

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
