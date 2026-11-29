"""Fixture-backed repository for the clickable prototype (LEARNTRACK_DATA=mock).

State lives in a plain dict (Streamlit session state in the app, a dict in
tests), so edits persist for the browser session. No backend, no database.
Business logic comes from ``backend.domain`` so it matches the API exactly.
"""

from __future__ import annotations

import copy
import hashlib
import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from backend import fixtures
from backend.domain import workspace as ws
from backend.domain.cpe_rules import CycleProgress, ValidationResult

Record = dict[str, Any]


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


class MockRepository:
    def __init__(self, store: dict, persona_id: str, today: date) -> None:
        if persona_id not in store:
            state = copy.deepcopy(fixtures.persona(persona_id))
            state["blobs"] = {}
            store[persona_id] = state
        self._s: Record = store[persona_id]
        self._store = store
        self.persona_id = persona_id
        self.today = today

    # ---- identity / profile -------------------------------------------------
    def list_personas(self) -> list[Record]:
        return [fixtures.persona(pid)["profile"] | {"id": pid} for pid in fixtures.persona_ids()]

    def get_profile(self) -> Record:
        return self._s["profile"]

    def update_profile(self, **fields: Any) -> Record:
        self._s["profile"].update(fields)
        return self._s["profile"]

    def reset(self) -> None:
        self._store.pop(self.persona_id, None)

    # ---- roadmap ------------------------------------------------------------
    def list_activities(self) -> list[Record]:
        return self._s["activities"]

    def upsert_activity(self, activity: Record) -> Record:
        activity = dict(activity)
        if not activity.get("id"):
            activity["id"] = _new_id("a")
            self._s["activities"].append(activity)
            return activity
        for i, existing in enumerate(self._s["activities"]):
            if existing["id"] == activity["id"]:
                self._s["activities"][i] = existing | activity
                return self._s["activities"][i]
        raise KeyError(activity["id"])

    def delete_activity(self, activity_id: str) -> None:
        self._s["activities"] = [a for a in self._s["activities"] if a["id"] != activity_id]

    # ---- credentials + transcript import ----------------------------------
    def list_credentials(self) -> list[Record]:
        return self._s["credentials"]

    def add_credential(self, credential: Record) -> Record:
        rec = dict(credential)
        rec["id"] = rec.get("id") or _new_id("c")
        self._s["credentials"].append(rec)
        return rec

    def update_credential(self, credential_id: str, **fields: Any) -> Record:
        for c in self._s["credentials"]:
            if c["id"] == credential_id:
                c.update({k: v for k, v in fields.items() if k != "id"})
                return c
        raise KeyError(credential_id)

    def delete_credential(self, credential_id: str) -> None:
        if not any(c["id"] == credential_id for c in self._s["credentials"]):
            raise KeyError(credential_id)
        self._s["credentials"] = [c for c in self._s["credentials"] if c["id"] != credential_id]

    def preview_transcript_import(self) -> Record:
        return ws.transcript_preview(self._s["credentials"], self._s["activities"], fixtures.transcript_sample())

    def apply_import(self, preview: Record) -> Record:
        for c in preview["new_credentials"]:
            self.add_credential(ws.credential_from_import(c))
            if c["kind"] == "certification" and c["cert_id"] not in self._s["passed_exams"]:
                self._s["passed_exams"].append(c["cert_id"])
        for c in preview["updated_credentials"]:
            for have in self._s["credentials"]:
                if have["cert_id"] == c["cert_id"]:
                    have.update({k: new for k, (_old, new) in c["changes"].items()})
        for m in preview["new_activities"]:
            self.upsert_activity(ws.activity_from_import(m))
        return {
            "added": len(preview["new_credentials"]),
            "updated": len(preview["updated_credentials"]),
            "activities": len(preview["new_activities"]),
        }

    # ---- CPE + evidence -----------------------------------------------------
    def list_cycles(self) -> list[Record]:
        return self._s["cycles"]

    def add_cycle(self, cycle: Record) -> Record:
        cycle = dict(cycle)
        self._s["cycles"].append(cycle)
        return cycle

    def update_cycle(self, credential: str, **fields: Any) -> Record:
        for c in self._s["cycles"]:
            if c["credential"] == credential:
                c.update(fields)
                return c
        raise KeyError(credential)

    def list_cpe_entries(self) -> list[Record]:
        return self._s["cpe_entries"]

    def validate_cpe(self, entry: Record) -> ValidationResult:
        return ws.validate_cpe(entry, self._s["cycles"], self._s["cpe_entries"], self._s["passed_exams"])

    def add_cpe_entry(self, entry: Record) -> Record:
        result = self.validate_cpe(entry)
        if not result.ok:
            raise ValueError(result.errors)
        rec = dict(entry)
        rec["id"] = rec.get("id") or _new_id("e")
        rec["credits"] = float(result.credits)
        rec["activity_date"] = str(ws.to_date(rec["activity_date"]))
        self._s["cpe_entries"].append(rec)
        return rec

    def validate_cpe_edit(self, entry_id: str, entry: Record) -> ValidationResult:
        return ws.validate_cpe_edit(entry_id, entry, self._s["cycles"], self._s["cpe_entries"],
                                    self._s["passed_exams"])

    def update_cpe_entry(self, entry_id: str, entry: Record) -> Record:
        result = self.validate_cpe_edit(entry_id, entry)  # KeyError for an unknown id
        if not result.ok:
            raise ValueError(result.errors)
        rec = next(e for e in self._s["cpe_entries"] if e["id"] == entry_id)
        rec.update({k: v for k, v in entry.items() if k != "id"})
        rec["credits"] = float(result.credits)
        rec["activity_date"] = str(ws.to_date(rec["activity_date"]))
        return rec

    def delete_cpe_entry(self, entry_id: str) -> None:
        if not any(e["id"] == entry_id for e in self._s["cpe_entries"]):
            raise KeyError(entry_id)
        self._s["cpe_entries"] = [e for e in self._s["cpe_entries"] if e["id"] != entry_id]
        self._s["evidence"] = [f for f in self._s["evidence"] if f["entry_id"] != entry_id]  # like ON DELETE CASCADE
        self._drop_unused_blobs()

    def delete_evidence(self, evidence_id: str) -> None:
        if not any(f["id"] == evidence_id for f in self._s["evidence"]):
            raise KeyError(evidence_id)
        self._s["evidence"] = [f for f in self._s["evidence"] if f["id"] != evidence_id]
        self._drop_unused_blobs()

    def _drop_unused_blobs(self) -> None:
        used = {f["sha256"] for f in self._s["evidence"]}
        for sha in [s for s in self._s["blobs"] if s not in used]:
            del self._s["blobs"][sha]

    def list_evidence(self, entry_id: str | None = None) -> list[Record]:
        ev = self._s["evidence"]
        return [e for e in ev if e["entry_id"] == entry_id] if entry_id else ev

    def attach_evidence(self, entry_id: str, filename: str, mime: str, payload: bytes) -> Record:
        sha = hashlib.sha256(payload).hexdigest()
        for e in self._s["evidence"]:
            if e["entry_id"] == entry_id and e["sha256"] == sha:
                return e | {"deduplicated": True}
        reused = sha in self._s["blobs"]
        self._s["blobs"].setdefault(sha, payload)  # one blob per hash, like evidence_blobs
        rec = {
            "id": _new_id("f"),
            "entry_id": entry_id,
            "filename": filename,
            "mime": mime or "application/octet-stream",
            "size": len(payload),
            "sha256": sha,
            "uploaded_at": self.today.isoformat(),
            "has_payload": True,
        }
        self._s["evidence"].append(rec)
        return rec | {"deduplicated": reused}

    def get_evidence_payload(self, evidence_id: str) -> bytes | None:
        for e in self._s["evidence"]:
            if e["id"] == evidence_id:
                return self._s["blobs"].get(e["sha256"])
        return None

    # ---- summaries ----------------------------------------------------------
    def cycle_summary(self) -> list[tuple[Record, CycleProgress, Decimal]]:
        return ws.cycle_summary(self._s["cycles"], self._s["cpe_entries"], self.today)

    def fx_info(self) -> Record:
        return fixtures.fx_rates()

    def spend_summary(self, year: int | None = None) -> list[Record]:
        return ws.spend_rows(self._s["activities"], self._s["profile"]["base_currency"], self.fx_info()["rates"], year)

    def export_json(self) -> str:
        data = {k: v for k, v in self._s.items() if k != "blobs"}
        return json.dumps(data, indent=2, default=str)
