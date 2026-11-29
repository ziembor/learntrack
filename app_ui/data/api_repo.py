"""HTTP implementation of the Repository contract (LEARNTRACK_DATA=api).

Talks to the FastAPI backend with the dev sign-in header. GET responses are
memoised for the life of one instance (one Streamlit script run) and the memo is
cleared on any write, so a page that reads the same list several times makes
one request.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from backend.domain import workspace as ws
from backend.domain.cpe_rules import CycleProgress, ValidationResult

Record = dict[str, Any]
API = "/api/v1"


class ApiError(RuntimeError):
    pass


class ApiRepository:
    def __init__(self, client: httpx.Client, persona_id: str, today: date) -> None:
        self._c = client
        self.persona_id = persona_id
        self.today = today
        self._memo: dict[str, Any] = {}

    # ---- plumbing ---------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        return {"X-Dev-User": self.persona_id}

    def _check(self, r: httpx.Response) -> httpx.Response:
        if r.status_code == 404:
            raise KeyError(r.request.url.path)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            raise ApiError(f"{r.request.method} {r.request.url.path} → {r.status_code}: {detail}")
        return r

    def _get(self, path: str, **params: Any) -> Any:
        key = path + json.dumps(params, sort_keys=True)
        if key not in self._memo:
            r = self._c.get(API + path, params={k: v for k, v in params.items() if v is not None},
                            headers=self._headers())
            self._memo[key] = self._check(r).json()
        return self._memo[key]

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        self._memo.clear()
        return self._check(self._c.request(method, API + path, headers=self._headers(), **kwargs))

    # ---- identity / profile -----------------------------------------------------
    def list_personas(self) -> list[Record]:
        return self._get("/dev/personas")

    def get_profile(self) -> Record:
        return self._get("/me")

    def update_profile(self, **fields: Any) -> Record:
        return self._send("PATCH", "/me", json=fields).json()

    def reset(self) -> None:
        self._send("POST", "/dev/reset")

    # ---- roadmap ----------------------------------------------------------------
    def list_activities(self) -> list[Record]:
        return self._get("/activities")

    def upsert_activity(self, activity: Record) -> Record:
        body = {k: v for k, v in activity.items() if k not in ("id", "baseline_cpe")}
        if activity.get("id"):
            return self._send("PATCH", f"/activities/{activity['id']}", json=body).json()
        return self._send("POST", "/activities", json=body).json()

    def delete_activity(self, activity_id: str) -> None:
        self._send("DELETE", f"/activities/{activity_id}")

    # ---- credentials + transcript import ------------------------------------------
    def list_credentials(self) -> list[Record]:
        return self._get("/credentials")

    def add_credential(self, credential: Record) -> Record:
        return self._send("POST", "/credentials", json={k: v for k, v in credential.items() if k != "id"}).json()

    def update_credential(self, credential_id: str, **fields: Any) -> Record:
        return self._send("PATCH", f"/credentials/{credential_id}", json=fields).json()

    def delete_credential(self, credential_id: str) -> None:
        self._send("DELETE", f"/credentials/{credential_id}")

    def preview_transcript_import(self) -> Record:
        return self._get("/imports/mslearn/preview")

    def apply_import(self, preview: Record) -> Record:
        # The server recomputes the diff; the preview only drove the confirmation dialog.
        return self._send("POST", "/imports/mslearn/apply").json()

    # ---- CPE + evidence -------------------------------------------------------------
    def list_cycles(self) -> list[Record]:
        return self._get("/cycles")

    def add_cycle(self, cycle: Record) -> Record:
        return self._send("POST", "/cycles", json=cycle).json()

    def update_cycle(self, credential: str, **fields: Any) -> Record:
        return self._send("PATCH", f"/cycles/{credential}", json=fields).json()

    def list_cpe_entries(self) -> list[Record]:
        return self._get("/cpe/entries")

    @staticmethod
    def _entry_body(entry: Record) -> Record:
        body = dict(entry)
        body["credits"] = float(body.get("credits") or 0)
        if isinstance(body.get("activity_date"), date):
            body["activity_date"] = body["activity_date"].isoformat()
        return body

    def validate_cpe(self, entry: Record) -> ValidationResult:
        r = self._c.post(API + "/cpe/validate", json=self._entry_body(entry), headers=self._headers())
        return ws.validation_from_dict(self._check(r).json())

    def add_cpe_entry(self, entry: Record) -> Record:
        self._memo.clear()
        r = self._c.post(API + "/cpe/entries", json=self._entry_body(entry), headers=self._headers())
        if r.status_code == 422 and "errors" in r.json():
            raise ValueError(r.json()["errors"])
        return self._check(r).json()

    def validate_cpe_edit(self, entry_id: str, entry: Record) -> ValidationResult:
        r = self._c.post(f"{API}/cpe/entries/{entry_id}/validate", json=self._entry_body(entry),
                         headers=self._headers())
        return ws.validation_from_dict(self._check(r).json())

    def update_cpe_entry(self, entry_id: str, entry: Record) -> Record:
        self._memo.clear()
        body = {k: v for k, v in self._entry_body(entry).items() if k != "id"}
        r = self._c.put(f"{API}/cpe/entries/{entry_id}", json=body, headers=self._headers())
        if r.status_code == 422 and "errors" in r.json():
            raise ValueError(r.json()["errors"])
        return self._check(r).json()

    def delete_cpe_entry(self, entry_id: str) -> None:
        self._send("DELETE", f"/cpe/entries/{entry_id}")

    def delete_evidence(self, evidence_id: str) -> None:
        self._send("DELETE", f"/evidence/{evidence_id}")

    def list_evidence(self, entry_id: str | None = None) -> list[Record]:
        return self._get("/evidence", entry_id=entry_id)

    def attach_evidence(self, entry_id: str, filename: str, mime: str, payload: bytes) -> Record:
        files = {"file": (filename, payload, mime or "application/octet-stream")}
        return self._send("POST", f"/cpe/entries/{entry_id}/evidence", files=files).json()

    def get_evidence_payload(self, evidence_id: str) -> bytes | None:
        r = self._c.get(f"{API}/evidence/{evidence_id}/content", headers=self._headers())
        if r.status_code == 404:
            return None
        return self._check(r).content

    # ---- summaries ------------------------------------------------------------------
    def cycle_summary(self) -> list[tuple[Record, CycleProgress, Decimal]]:
        return [
            (row["cycle"], ws.progress_from_dict(row["progress"]), Decimal(str(row["rollover"])))
            for row in self._get("/summary/cycles")
        ]

    def spend_summary(self, year: int | None = None) -> list[Record]:
        return self._get("/summary/spend", year=year)

    def fx_info(self) -> Record:
        return self._get("/fx")

    def export_json(self) -> str:
        return json.dumps(self._get("/export"), indent=2)
