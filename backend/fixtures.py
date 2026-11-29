"""Demo data shared by the mock repository (UI) and the database seeder (API)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@cache
def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def persona_ids() -> list[str]:
    return sorted(p.stem for p in (FIXTURES / "personas").glob("*.json"))


def persona(persona_id: str) -> dict[str, Any]:
    if persona_id not in persona_ids():
        raise KeyError(persona_id)
    return load(f"personas/{persona_id}.json")


def transcript_sample() -> dict[str, Any]:
    return load("mslearn_transcript_sample.json")


def fx_rates() -> dict[str, Any]:
    return load("fx_rates.json")


def tenant(slug: str) -> dict[str, Any]:
    """A demo corporate tenant (fixtures/tenants/<slug>.json): name, currency, cost centers, domains."""
    return load(f"tenants/{slug}.json")


def tenant_slugs() -> list[str]:
    return sorted(p.stem for p in (FIXTURES / "tenants").glob("*.json"))


def tenant_members(slug: str) -> list[str]:
    """Persona ids whose profile names this tenant, in a stable order."""
    return [pid for pid in persona_ids() if persona(pid)["profile"].get("tenant") == slug]
