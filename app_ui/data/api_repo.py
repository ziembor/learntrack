"""HTTP implementation of the Repository contract (LEARNTRACK_DATA=api).

Talks to the FastAPI backend as the signed-in user: an OIDC session id in X-Session-Id (ADR-16),
or the dev sign-in header X-Dev-User when the API allows it. GET responses are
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


class NotSignedIn(ApiError):
    """The API answered 401: no session, or it has ended."""


class Forbidden(ApiError, PermissionError):
    """403: the signed-in user's role does not allow this."""


class Rejected(ApiError, ValueError):
    """422 with a message for the user (a duplicate code, the last Tenant Admin, ...)."""


class ApiRepository:
    def __init__(self, client: httpx.Client, persona_id: str, today: date, session_id: str | None = None) -> None:
        self._c = client
        # session_id is None: dev sign-in. A string (even "", meaning no cookie yet): OIDC session mode.
        self.session_id = session_id
        self.auth_mode = "dev" if session_id is None else "oidc"
        # Signed-in users are "me"; the id only names session-state keys and export files.
        self.persona_id = persona_id if session_id is None else "me"
        self.today = today
        self._memo: dict[str, Any] = {}

    # ---- plumbing ---------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        if self.auth_mode == "oidc":
            return {"X-Session-Id": self.session_id} if self.session_id else {}
        return {"X-Dev-User": self.persona_id}

    def _check(self, r: httpx.Response) -> httpx.Response:
        if r.status_code == 401:
            raise NotSignedIn(r.json().get("detail", "Not signed in.") if r.content else "Not signed in.")
        if r.status_code == 404:
            raise KeyError(r.request.url.path)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            if r.status_code == 403:
                raise Forbidden(detail)
            if r.status_code == 422 and isinstance(detail, str):
                raise Rejected(detail)
            if r.status_code == 422 and isinstance(detail, list):  # one entry per field that the API refused
                raise Rejected("; ".join(d.get("msg", "").removeprefix("Value error, ") for d in detail))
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
        return [] if self.auth_mode == "oidc" else self._get("/dev/personas")

    def get_profile(self) -> Record:
        return self._get("/me")

    def update_profile(self, **fields: Any) -> Record:
        return self._send("PATCH", "/me", json=fields).json()

    def reset(self) -> None:
        self._send("POST", "/dev/reset")

    # ---- roadmap ----------------------------------------------------------------
    def list_providers(self) -> list[Record]:
        return self._get("/providers")

    def _save_provider(self, base: str, provider: Record) -> Record:
        if provider.get("id"):
            body = {k: provider[k] for k in ("name", "url", "archived") if k in provider}
            return self._send("PATCH", f"{base}/{provider['id']}", json=body).json()
        return self._send("POST", base, json={"name": provider.get("name"), "url": provider.get("url")}).json()

    def _delete_provider(self, base: str, provider_id: str) -> str:
        return self._send("DELETE", f"{base}/{provider_id}").json()["outcome"]

    def list_own_providers(self) -> list[Record]:
        return self._get("/providers/mine")

    def save_own_provider(self, provider: Record) -> Record:
        return self._save_provider("/providers/mine", provider)

    def delete_own_provider(self, provider_id: str) -> str:
        return self._delete_provider("/providers/mine", provider_id)

    def list_activities(self) -> list[Record]:
        return self._get("/activities")

    def upsert_activity(self, activity: Record) -> Record:
        body = {k: v for k, v in activity.items() if k not in ("id", "baseline_cpe")}
        if activity.get("id"):
            return self._send("PATCH", f"/activities/{activity['id']}", json=body).json()
        return self._send("POST", "/activities", json=body).json()

    def delete_activity(self, activity_id: str) -> None:
        self._send("DELETE", f"/activities/{activity_id}")

    # ---- development (ADR-26) -------------------------------------------------------
    def list_development(self) -> list[Record]:
        return self._get("/development")

    def upsert_development(self, item: Record) -> Record:
        body = {k: v for k, v in item.items() if k != "id"}
        if item.get("id"):
            return self._send("PATCH", f"/development/{item['id']}", json=body).json()
        return self._send("POST", "/development", json=body).json()

    def delete_development(self, item_id: str) -> None:
        self._send("DELETE", f"/development/{item_id}")

    # ---- credentials + transcript import ------------------------------------------
    def list_credentials(self) -> list[Record]:
        return self._get("/credentials")

    def add_credential(self, credential: Record) -> Record:
        return self._send("POST", "/credentials", json={k: v for k, v in credential.items() if k != "id"}).json()

    def update_credential(self, credential_id: str, **fields: Any) -> Record:
        return self._send("PATCH", f"/credentials/{credential_id}", json=fields).json()

    def delete_credential(self, credential_id: str) -> None:
        self._send("DELETE", f"/credentials/{credential_id}")

    def preview_transcript_import(self, text: str) -> Record:
        return self._send("POST", "/imports/mslearn/preview", json={"text": text}).json()

    def apply_import(self, text: str) -> Record:
        # The server parses and diffs again; nothing computed here is trusted.
        return self._send("POST", "/imports/mslearn/apply", json={"text": text}).json()

    # ---- CPE + evidence -------------------------------------------------------------
    def list_cycles(self) -> list[Record]:
        return self._get("/cycles")

    def add_cycle(self, cycle: Record) -> Record:
        return self._send("POST", "/cycles", json=cycle).json()

    def update_cycle(self, credential: str, start: str | None = None, **fields: Any) -> Record:
        return self._send("PATCH", f"/cycles/{credential}", params={"start": start} if start else {},
                          json=fields).json()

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

    # ---- background work / notifications ------------------------------------------
    def refresh_fx(self) -> Record:
        return self._send("POST", "/fx/refresh").json()

    def last_fx_sync(self) -> Record | None:
        return self._get("/fx/last-sync")

    def get_job(self, job_id: str) -> Record:
        r = self._check(self._c.get(f"{API}/jobs/{job_id}", headers=self._headers()))
        return r.json()  # never memoised: callers poll it

    def list_notifications(self, unread_only: bool = False) -> list[Record]:
        return self._get("/notifications", unread=unread_only or None)

    def mark_notifications_read(self, ids: list[str] | None = None) -> int:
        return self._send("POST", "/notifications/read", json={"ids": ids}).json()["updated"]

    def fx_info(self) -> Record:
        return self._get("/fx")

    def export_json(self) -> str:
        return json.dumps(self._get("/export"), indent=2)

    # ---- team / organisation admin / platform (ADR-18) ----------------------------------
    def team_members(self) -> list[Record]:
        return self._get("/team/members")

    def team_skill_matrix(self, cost_center_id: str | None = None) -> Record:
        return self._get("/team/skills", cost_center_id=cost_center_id)

    def team_development(self, cost_center_id: str | None = None) -> list[Record]:
        return self._get("/team/development", cost_center_id=cost_center_id)

    def team_budget(self, year: int | None = None) -> list[Record]:
        return self._get("/team/budget", year=year)

    def member_audit_bundle(self, member_id: str, credential: str, start: str | None = None) -> Record:
        r = self._c.get(f"{API}/team/members/{member_id}/audit",
                        params={"credential": credential} | ({"start": start} if start else {}),
                        headers=self._headers())
        return self._check(r).json()  # never memoised: each export is logged

    def member_evidence_payload(self, member_id: str, evidence_id: str) -> bytes | None:
        r = self._c.get(f"{API}/team/members/{member_id}/evidence/{evidence_id}/content", headers=self._headers())
        if r.status_code == 404:
            return None
        return self._check(r).content

    def list_cost_centers(self) -> list[Record]:
        return self._get("/admin/cost-centers")

    def update_member(self, member_id: str, role: str | None = None, cost_center_id: str | None = None,
                      clear_cost_center: bool = False) -> Record:
        body: Record = {"clear_cost_center": clear_cost_center}
        if role is not None:
            body["role"] = role
        if cost_center_id is not None:
            body["cost_center_id"] = cost_center_id
        return self._send("PATCH", f"/admin/members/{member_id}", json=body).json()

    def remove_member(self, member_id: str) -> None:
        self._send("DELETE", f"/admin/members/{member_id}")

    def save_cost_center(self, cost_center: Record) -> Record:
        return self._send("POST", "/admin/cost-centers", json=cost_center).json()

    def delete_cost_center(self, cost_center_id: str) -> None:
        self._send("DELETE", f"/admin/cost-centers/{cost_center_id}")

    def list_domains(self) -> list[Record]:
        return self._get("/admin/domains")

    def add_domain(self, domain: str, issuer: str) -> Record:
        return self._send("POST", "/admin/domains", json={"domain": domain, "issuer": issuer}).json()

    def delete_domain(self, domain_id: str) -> None:
        self._send("DELETE", f"/admin/domains/{domain_id}")

    def list_my_invites(self) -> list[Record]:
        return self._get("/invites")

    def accept_invite(self, invite_id: str) -> None:
        self._send("POST", f"/invites/{invite_id}/accept")

    def decline_invite(self, invite_id: str) -> None:
        self._send("POST", f"/invites/{invite_id}/decline")

    def list_invites(self) -> list[Record]:
        return self._get("/admin/invites")

    def add_invite(self, email: str, role: str) -> Record:
        return self._send("POST", "/admin/invites", json={"email": email, "role": role}).json()

    def delete_invite(self, invite_id: str) -> None:
        self._send("DELETE", f"/admin/invites/{invite_id}")

    def set_tenant_currency(self, currency: str) -> Record:
        return self._send("PUT", "/admin/currency", json={"base_currency": currency}).json()

    def list_audit_events(self, limit: int = 200) -> list[Record]:
        return self._get("/admin/audit-events", limit=limit)

    def list_tenant_providers(self) -> list[Record]:
        return self._get("/admin/providers")

    def save_tenant_provider(self, provider: Record) -> Record:
        return self._save_provider("/admin/providers", provider)

    def delete_tenant_provider(self, provider_id: str) -> str:
        return self._delete_provider("/admin/providers", provider_id)

    def list_domain_claims(self) -> list[Record]:
        return self._get("/platform/domains")

    def approve_domain(self, domain_id: str) -> None:
        self._send("POST", f"/platform/domains/{domain_id}/approve")

    def reject_domain(self, domain_id: str) -> None:
        self._send("DELETE", f"/platform/domains/{domain_id}")

    def list_tenants(self) -> list[Record]:
        return self._get("/platform/tenants")

    def create_tenant(self, tenant: Record) -> Record:
        return self._send("POST", "/platform/tenants", json=tenant).json()

    def list_platform_providers(self) -> list[Record]:
        return self._get("/platform/providers")

    def save_platform_provider(self, provider: Record) -> Record:
        return self._save_provider("/platform/providers", provider)

    def delete_platform_provider(self, provider_id: str) -> str:
        return self._delete_provider("/platform/providers", provider_id)
