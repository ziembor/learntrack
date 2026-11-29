"""Data-access contract for the UI.

Pages only talk to a ``Repository``. Milestone 1 ships ``MockRepository``
(fixtures held in Streamlit session state); phase 2 adds an HTTP client against
FastAPI that implements the same methods, selected with ``LEARNTRACK_DATA=api``.
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any, Protocol

from backend.domain.cpe_rules import CycleProgress, ValidationResult

Record = dict[str, Any]


class Repository(Protocol):
    # identity / profile
    def list_personas(self) -> list[Record]: ...
    def get_profile(self) -> Record: ...
    def update_profile(self, **fields: Any) -> Record: ...
    def reset(self) -> None: ...

    # roadmap
    def list_activities(self) -> list[Record]: ...
    def upsert_activity(self, activity: Record) -> Record: ...
    def delete_activity(self, activity_id: str) -> None: ...

    # credentials + transcript import
    def list_credentials(self) -> list[Record]: ...
    def add_credential(self, credential: Record) -> Record: ...
    def update_credential(self, credential_id: str, **fields: Any) -> Record: ...
    def delete_credential(self, credential_id: str) -> None: ...
    def preview_transcript_import(self) -> Record: ...
    def apply_import(self, preview: Record) -> Record: ...

    # CPE + evidence
    def list_cycles(self) -> list[Record]: ...
    def add_cycle(self, cycle: Record) -> Record: ...
    def update_cycle(self, credential: str, **fields: Any) -> Record: ...
    def list_cpe_entries(self) -> list[Record]: ...
    def validate_cpe(self, entry: Record) -> ValidationResult: ...
    def add_cpe_entry(self, entry: Record) -> Record: ...
    def list_evidence(self, entry_id: str | None = None) -> list[Record]: ...
    def attach_evidence(self, entry_id: str, filename: str, mime: str, payload: bytes) -> Record: ...
    def get_evidence_payload(self, evidence_id: str) -> bytes | None: ...

    # summaries
    def cycle_summary(self) -> list[tuple[Record, CycleProgress, Any]]: ...
    def spend_summary(self, year: int | None = None) -> list[Record]: ...
    def fx_info(self) -> Record: ...
    def export_json(self) -> str: ...


def today() -> date:
    """Reference date for the app. Override with LEARNTRACK_TODAY=YYYY-MM-DD for demos."""
    override = os.environ.get("LEARNTRACK_TODAY")
    return date.fromisoformat(override) if override else date.today()


def data_mode() -> str:
    return os.environ.get("LEARNTRACK_DATA", "mock")


def _api_client():
    import httpx
    import streamlit as st

    @st.cache_resource
    def client(base_url: str) -> httpx.Client:
        return httpx.Client(base_url=base_url, timeout=10.0)

    return client(os.environ.get("LEARNTRACK_API_URL", "http://localhost:8000"))


def get_repo() -> Repository:
    import streamlit as st

    persona = st.session_state.setdefault("persona_id", "alex")
    mode = data_mode()
    if mode == "api":
        from app_ui.data.api_repo import ApiRepository

        return ApiRepository(_api_client(), persona, today())
    if mode != "mock":
        raise ValueError(f"LEARNTRACK_DATA must be 'mock' or 'api', not {mode!r}")
    from app_ui.data.mock_repo import MockRepository

    store = st.session_state.setdefault("mock_store", {})
    return MockRepository(store, persona, today())
