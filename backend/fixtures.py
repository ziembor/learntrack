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
