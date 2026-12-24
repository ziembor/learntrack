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

from app_ui.data.mock_team import MockTeamMixin, platform_rows
from backend import fixtures
from backend.domain.alerts import expiry_notification
from backend.domain import development as dev
from backend.domain import workspace as ws
from backend.domain.cpe_rules import CycleProgress, ValidationResult
from backend.domain.mslearn_transcript import parse_transcript
from backend.domain.providers import remove_in_list, upsert_in_list

Record = dict[str, Any]


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


class MockRepository(MockTeamMixin):
    def __init__(self, store: dict, persona_id: str, today: date) -> None:
        self._store = store
        self.persona_id = persona_id
        self.auth_mode = "mock"
        self.today = today
        if persona_id not in store:
            state = copy.deepcopy(fixtures.persona(persona_id))
            state["blobs"] = {}
            store[persona_id] = state
            self._s: Record = state
            self._seed_providers()
            self._seed_development()
        else:
            self._s = store[persona_id]

    def _seed_providers(self) -> None:
        """Turn a fresh fixture's learning sources into state: own list ids, and activity codes into ids (ADR-20)."""
        self._s["providers"] = [
            {"id": f"lp-u-{p['code']}", "scope": "user", "code": p["code"], "name": p["name"], "url": p["url"],
             "archived": False} for p in self._s.pop("providers", [])]
        for activity in self._s["activities"]:
            code = activity.pop("provider", None)
            if code:
                found = self._find_source(code)
                if found is None:
                    raise ValueError(f"Fixture {self.persona_id}: no learning source with code {code!r}")
                activity["provider_id"] = found["id"]

    def _seed_development(self) -> None:
        self._s["development"] = [
            self._development_record(raw["id"], dev.from_fixture(raw, self.today, self._org() is not None),
                                     raw.get("activity_ids", []), raw.get("rated_ids", []))
            for raw in self._s.get("development", [])]

    def _find_source(self, code: str) -> Record | None:
        """Same precedence as the API's provider_id_for_code: own, then organisation, then platform."""
        org = self._org()
        for rows in (self._s["providers"], org["providers"] if org else [], platform_rows(self._store)):
            found = next((p for p in rows if p["code"] == code and not p["archived"]), None)
            if found:
                return found
        return None

    def _provider_in_use(self, provider_id: str) -> bool:
        """Any activity of any workspace (the database's foreign key looks at all of them)."""
        return any(a.get("provider_id") == provider_id
                   for state in self._store.values() if isinstance(state, dict) and "activities" in state
                   for a in state["activities"])

    # ---- identity / profile -------------------------------------------------
    def list_personas(self) -> list[Record]:
        return [fixtures.persona(pid)["profile"] | {"id": pid} for pid in fixtures.persona_ids()]

    def get_profile(self) -> Record:
        return self._decorate_profile(self._s["profile"])

    def update_profile(self, **fields: Any) -> Record:
        org = self._org()
        if org and fields.get("base_currency", org["base_currency"]) != org["base_currency"]:
            raise PermissionError("Your organisation's base currency is set by its Tenant Admin.")
        self._s["profile"].update(fields)
        return self.get_profile()

    def reset(self) -> None:
        self._store.pop(self.persona_id, None)
        self._rejoin()

    # ---- roadmap ------------------------------------------------------------
    def list_providers(self) -> list[Record]:
        """What this user can see: platform, own organisation's, and own. Archived entries included (ADR-20)."""
        org = self._org()
        rows = [*platform_rows(self._store), *(org["providers"] if org else []), *self._s["providers"]]
        return sorted((dict(p) for p in rows), key=lambda p: p["name"].lower())

    def list_own_providers(self) -> list[Record]:
        return sorted((dict(p) for p in self._s["providers"]), key=lambda p: p["name"].lower())

    def save_own_provider(self, provider: Record) -> Record:
        row, _before = upsert_in_list(
            self._s["providers"], provider, scope="user", new_id=lambda: _new_id("lp-u"),
            duplicate="You already have a learning source with this name.")
        return row

    def delete_own_provider(self, provider_id: str) -> str:
        return remove_in_list(self._s["providers"], provider_id, in_use=self._provider_in_use(provider_id))

    def list_activities(self) -> list[Record]:
        return self._s["activities"]

    def upsert_activity(self, activity: Record) -> Record:
        activity = dict(activity)
        if "provider_id" in activity:
            activity["provider_id"] = activity["provider_id"] or None
            current = next((a.get("provider_id") for a in self._s["activities"] if a["id"] == activity.get("id")), None)
            if activity["provider_id"]:
                found = next((p for p in self.list_providers() if p["id"] == activity["provider_id"]), None)
                if found is None:
                    raise KeyError(activity["provider_id"])
                if found["archived"] and found["id"] != current:
                    raise ValueError("This learning source is archived. Pick another one.")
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
        for item in self._s["development"]:
            for key in ("activity_ids", "rated_ids"):
                item[key] = [i for i in item[key] if i != activity_id]

    # ---- development (ADR-26) -----------------------------------------------
    @staticmethod
    def _development_record(item_id: str, values: Record, activity_ids: list[str], rated_ids: list[str]) -> Record:
        dates = {k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()}
        return {"id": item_id, **dates, "activity_ids": list(activity_ids), "rated_ids": list(rated_ids)}

    def list_development(self) -> list[Record]:
        return copy.deepcopy(self._s["development"])

    def upsert_development(self, item: Record) -> Record:
        rows = self._s["development"]
        at = next((n for n, r in enumerate(rows) if r["id"] == item["id"]), None) if item.get("id") else None
        if item.get("id") and at is None:
            raise KeyError(item["id"])
        current = None if at is None else rows[at]
        values = dev.apply_changes(item, current, self.today, self._org() is not None)
        if current is None and values["starter_code"] and any(
                r["starter_code"] == values["starter_code"] for r in rows):
            raise ValueError(dev.DUPLICATE_STARTER)
        activities = {a["id"]: a for a in self._s["activities"]}
        old = current or {"activity_ids": [], "rated_ids": []}
        linked = list(dict.fromkeys(item["activity_ids"] or ())) if "activity_ids" in item else old["activity_ids"]
        if unknown := [i for i in linked if i not in activities]:
            raise KeyError(unknown[0])
        rated = (dev.finished_links({"activity_ids": linked}, activities) if dev.is_review(item)
                 else [i for i in old["rated_ids"] if i in linked])
        record = self._development_record(current["id"] if current else _new_id("d"), values, linked, rated)
        if current is None:
            rows.append(record)
        else:
            rows[at] = record
        return copy.deepcopy(record)

    def delete_development(self, item_id: str) -> None:
        kept = [r for r in self._s["development"] if r["id"] != item_id]
        if len(kept) == len(self._s["development"]):
            raise KeyError(item_id)
        self._s["development"] = kept

    # ---- credentials + transcript import ----------------------------------
    def list_credentials(self) -> list[Record]:
        return self._s["credentials"]

    def add_credential(self, credential: Record) -> Record:
        rec = dict(credential)
        self._check_cert_id(rec["cert_id"])
        rec["id"] = rec.get("id") or _new_id("c")
        rec.setdefault("exams", [])
        self._s["credentials"].append(rec)
        return rec

    def _check_cert_id(self, cert_id: str, but: str | None = None) -> None:
        if any(c["cert_id"] == cert_id and c["id"] != but for c in self._s["credentials"]):
            raise ValueError(ws.DUPLICATE_CREDENTIAL)

    def update_credential(self, credential_id: str, **fields: Any) -> Record:
        for c in self._s["credentials"]:
            if c["id"] == credential_id:
                self._check_cert_id(fields.get("cert_id", c["cert_id"]), but=credential_id)
                c.update({k: v for k, v in fields.items() if k != "id"})
                return c
        raise KeyError(credential_id)

    def delete_credential(self, credential_id: str) -> None:
        if not any(c["id"] == credential_id for c in self._s["credentials"]):
            raise KeyError(credential_id)
        self._s["credentials"] = [c for c in self._s["credentials"] if c["id"] != credential_id]

    def _passed_exam_dates(self) -> dict[str, date | None]:
        """Fixtures list plain codes; the pass date is known only for imported exams."""
        dates = self._s.get("passed_on", {})
        return {code: ws.to_date(dates.get(code)) for code in self._s["passed_exams"]}

    def preview_transcript_import(self, text: str) -> Record:
        return ws.transcript_preview(self._s["credentials"], self._passed_exam_dates(), parse_transcript(text))

    def apply_import(self, text: str) -> Record:
        preview = self.preview_transcript_import(text)
        for c in preview["new_credentials"]:
            self.add_credential(ws.credential_from_import(c))
        for c in preview["updated_credentials"]:
            for have in self._s["credentials"]:
                if have["cert_id"] == c["cert_id"]:
                    have.update({k: new for k, (_old, new) in c["changes"].items()})
        self._s["passed_exams"].extend(e["code"] for e in preview["new_exams"])
        self._s.setdefault("passed_on", {}).update(
            {e["code"]: e["passed"] for e in preview["new_exams"] + preview["dated_exams"]})
        return {
            "added": len(preview["new_credentials"]),
            "updated": len(preview["updated_credentials"]),
            "exams": len(preview["new_exams"]),
        }

    # ---- CPE + evidence -----------------------------------------------------
    def list_cycles(self) -> list[Record]:
        return sorted(self._s["cycles"], key=lambda c: c["start"])

    def add_cycle(self, cycle: Record) -> Record:
        cycle = dict(cycle)
        ws.check_new_cycle(cycle, self._s["cycles"])
        self._s["cycles"].append(cycle)
        return cycle

    def update_cycle(self, credential: str, start: str | None = None, **fields: Any) -> Record:
        cycle = ws.pick_cycle(self._s["cycles"], credential, start, self.today)
        if cycle is None:
            raise KeyError(credential)
        cycle.update(fields)
        return cycle

    def list_cpe_entries(self) -> list[Record]:
        return self._s["cpe_entries"]

    def validate_cpe(self, entry: Record) -> ValidationResult:
        return ws.validate_cpe(entry, self._s["cycles"], self._s["cpe_entries"], self._passed_exam_dates())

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
                                    self._passed_exam_dates())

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

    # ---- background work / notifications (no worker in the prototype) ---------------
    def refresh_fx(self) -> Record:
        fx = fixtures.fx_rates()
        job = {"id": "demo-fx", "kind": "fx.sync", "status": "done", "attempts": 1, "max_attempts": 1,
               "run_at": None, "created_at": None, "finished_at": None, "last_error": None,
               "result": {"as_of": fx["as_of"], "rates": fx["rates"], "note": "Demo data: rates are not fetched."}}
        self._s["last_fx_job"] = job
        return job

    def last_fx_sync(self) -> Record | None:
        return self._s.get("last_fx_job")

    def get_job(self, job_id: str) -> Record:
        job = self._s.get("last_fx_job")
        if not job or job["id"] != job_id:
            raise KeyError(job_id)
        return job

    def list_notifications(self, unread_only: bool = False) -> list[Record]:
        """What the daily alert job would have created, computed live from the demo credentials."""
        read = set(self._s.setdefault("read_notifications", []))
        out = []
        for c in self._s["credentials"]:
            n = expiry_notification(c, self.today)
            if n is None:
                continue
            nid = f"n-{c['id']}-{n['threshold']}-{n['due_date']}"
            if unread_only and nid in read:
                continue
            out.append(n | {"id": nid, "created_at": self.today.isoformat(), "read": nid in read})
        return sorted(out, key=lambda n: n["due_date"])

    def mark_notifications_read(self, ids: list[str] | None = None) -> int:
        read = self._s.setdefault("read_notifications", [])
        unread = [n["id"] for n in self.list_notifications(unread_only=True)]
        targets = [i for i in unread if ids is None or i in ids]
        read.extend(targets)
        return len(targets)

    def spend_summary(self, year: int | None = None) -> list[Record]:
        return ws.spend_rows(self._s["activities"], self.get_profile()["base_currency"], self.fx_info()["rates"], year)

    def export_json(self) -> str:
        data = {k: v for k, v in self._s.items() if k != "blobs"} | {"providers": self.list_providers()}
        return json.dumps(data, indent=2, default=str)
