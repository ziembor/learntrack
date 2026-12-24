"""Team, organisation-admin and platform features for the mock repository (ADR-18).

Colleagues are the other demo personas of the same fixture tenant; their workspaces are read from the
same session store, so a Kim edit shows up in Riley's skill matrix. Organisation state (roles, cost
centers, domains, invites, the audit log) lives under one shared key per tenant.
Errors mirror the API: PermissionError for a role that is too low, KeyError for "not found" (including
any member outside the caller's organisation), ValueError for rejected input.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

from backend import fixtures
from backend.domain import development as dev
from backend.domain import team
from backend.domain.enums import Currency
from backend.domain.providers import PLATFORM_PROVIDERS, remove_in_list, upsert_in_list
from backend.domain.workspace import entries_for_cycle, pick_cycle

Record = dict[str, Any]
TENANTS_KEY = "__tenants__"
PLATFORM_KEY = "__platform__"
CURRENCIES = {c.value for c in Currency}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mock_platform_admins() -> set[str]:
    """Same variable as the API (LEARNTRACK_PLATFORM_ADMINS), matched against demo persona ids."""
    raw = os.environ.get("LEARNTRACK_PLATFORM_ADMINS", "")
    return {p.strip().lower() for p in raw.split(",") if p.strip()}


def platform_rows(store: dict) -> list[Record]:
    """The platform learning sources (ADR-20). Shared by every workspace, so they survive a persona switch."""
    state = store.setdefault(PLATFORM_KEY, {"tenants": []})
    if "providers" not in state:
        state["providers"] = [{"id": f"lp-{code}", "scope": "platform", "code": code, "name": name, "url": url,
                               "archived": False} for code, name, url in PLATFORM_PROVIDERS]
    return state["providers"]


def _fixture_member(pid: str, cost_centers: dict[str, str]) -> Record:
    p = fixtures.persona(pid)["profile"]
    return {"role": p.get("role", "learner"), "cost_center_id": cost_centers.get(p.get("cost_center"))}


def _tenant_state(store: dict, slug: str) -> Record:
    tenants = store.setdefault(TENANTS_KEY, {})
    if slug not in tenants:
        data = fixtures.tenant(slug)
        ccs = [{"id": f"cc-{cc['code'].lower()}", "code": cc["code"], "name": cc["name"],
                "annual_budget": float(cc["annual_budget"]), "currency": cc["currency"]}
               for cc in data.get("cost_centers", [])]
        by_code = {c["code"]: c["id"] for c in ccs}
        members = {pid: _fixture_member(pid, by_code) for pid in fixtures.tenant_members(slug)}
        tenants[slug] = {
            "name": data["name"], "base_currency": data["base_currency"], "cost_centers": ccs,
            "domains": [{"id": f"d{n}", "domain": d["domain"], "issuer": d["issuer"], "approved": True}
                        for n, d in enumerate(data.get("domains", []))],
            "invites": [], "audit": [], "members": members,
            "providers": [{"id": f"lp-o-{p['code']}", "scope": "tenant", "code": p["code"], "name": p["name"],
                           "url": p["url"], "archived": False} for p in data.get("providers", [])],
        }
    return tenants[slug]


class MockTeamMixin:
    """Mixed into MockRepository; uses its `_store`, `_s`, `persona_id` and `today`."""

    _store: dict
    _s: Record
    persona_id: str

    # ---- who am I --------------------------------------------------------------------------
    def _tenant_slug(self) -> str | None:
        return fixtures.persona(self.persona_id)["profile"].get("tenant")

    def _org(self) -> Record | None:
        slug = self._tenant_slug()
        org = _tenant_state(self._store, slug) if slug else None
        return org if org and self.persona_id in org["members"] else None  # None after they were removed

    def _rejoin(self) -> None:
        """A reset puts a demo user back into the organisation they were removed from."""
        slug = self._tenant_slug()
        if slug and self._org() is None:
            org = _tenant_state(self._store, slug)
            by_code = {c["code"]: c["id"] for c in org["cost_centers"]}
            org["members"][self.persona_id] = _fixture_member(self.persona_id, by_code)

    def _role(self) -> str:
        org = self._org()
        return team.effective_role(org["members"][self.persona_id]["role"] if org else "learner",
                                   "corporate" if org else "personal")

    def _decorate_profile(self, profile: Record) -> Record:
        """Fill the fields the API's /me adds (role, organisation, platform admin) into the live profile."""
        org = self._org()
        profile.update(role=self._role(), tenant_kind="corporate" if org else "personal",
                       tenant_name=org["name"] if org else f"{profile.get('display_name') or 'My'} workspace",
                       is_platform_admin=self.persona_id in mock_platform_admins())
        if org:
            profile["base_currency"] = org["base_currency"]
        return profile

    def _need(self, minimum: str) -> Record:
        org = self._org()
        if org is None:
            raise KeyError("Team features are for organisation workspaces.")
        if not team.has_role(self._role(), minimum):
            raise PermissionError(f"This needs the {team.ROLE_LABELS[minimum]} role.")
        return org

    def _audit(self, org: Record, action: str, target_type: str, target_id: Any, before: Any = None,
               after: Any = None) -> None:
        org["audit"].insert(0, {"id": uuid.uuid4().hex, "at": _now(), "actor": self.persona_id, "action": action,
                                "target_type": target_type, "target_id": None if target_id is None else str(target_id),
                                "before": before, "after": after})

    # ---- members --------------------------------------------------------------------------
    def _colleague(self, pid: str) -> Record:
        """A colleague's session workspace (created from the fixture on first look)."""
        from app_ui.data.mock_repo import MockRepository

        return MockRepository(self._store, pid, self.today)._s

    def _member_record(self, org: Record, pid: str) -> Record:
        p = self._colleague(pid)["profile"]
        m = org["members"][pid]
        cc = next((c for c in org["cost_centers"] if c["id"] == m["cost_center_id"]), None)
        return {"id": pid, "display_name": p.get("display_name") or pid, "email": p.get("email") or "",
                "role": m["role"], "cost_center_id": cc["id"] if cc else None, "cost_center": cc["code"] if cc else None,
                **team.member_cycles(self._colleague(pid)["cycles"]),
                "onboarded": bool(p.get("onboarded"))}

    def _member_id(self, org: Record, member_id: str) -> str:
        if member_id not in org["members"]:
            raise KeyError(member_id)
        return member_id

    def team_members(self) -> list[Record]:
        org = self._need("manager")
        return sorted((self._member_record(org, pid) for pid in org["members"]), key=lambda m: m["display_name"])

    def _member_data(self, org: Record, cost_center_id: str | None = None) -> list[Record]:
        out = []
        for m in self.team_members():
            if cost_center_id and m["cost_center_id"] != cost_center_id:
                continue
            ws = self._colleague(m["id"])
            out.append({"member": m, "activities": ws["activities"], "credentials": ws["credentials"]})
        return out

    def team_skill_matrix(self, cost_center_id: str | None = None) -> Record:
        org = self._need("manager")
        return team.skill_matrix(self._member_data(org, cost_center_id), self.today)

    def team_development(self, cost_center_id: str | None = None) -> list[Record]:
        self._need("manager")
        return dev.team_view({"member": m, "items": self._colleague(m["id"])["development"]}
                             for m in self.team_members()
                             if not cost_center_id or m["cost_center_id"] == cost_center_id)

    def team_budget(self, year: int | None = None) -> list[Record]:
        org = self._need("manager")
        return team.budget_summary(org["cost_centers"], self._member_data(org), org["base_currency"],
                                   fixtures.fx_rates()["rates"], year or self.today.year)

    def member_audit_bundle(self, member_id: str, credential: str, start: str | None = None) -> Record:
        org = self._need("manager")
        pid = self._member_id(org, member_id)
        ws = self._colleague(pid)
        cycle = pick_cycle(ws["cycles"], credential, start, self.today)
        if cycle is None:
            raise KeyError(credential)
        entries = entries_for_cycle(ws["cpe_entries"], ws["cycles"], cycle)
        ids = {e["id"] for e in entries}
        evidence = [f for f in ws["evidence"] if f["entry_id"] in ids]
        self._audit(org, "audit.export", "member", pid,
                    after={"credential": credential, "cycle_start": cycle["start"], "claims": len(entries), "files": len(evidence)})
        return {"member": self._member_record(org, pid), "cycle": cycle, "entries": entries, "evidence": evidence}

    def member_evidence_payload(self, member_id: str, evidence_id: str) -> bytes | None:
        org = self._need("manager")
        ws = self._colleague(self._member_id(org, member_id))
        f = next((f for f in ws["evidence"] if f["id"] == evidence_id), None)
        return None if f is None else ws["blobs"].get(f["sha256"])

    # ---- learning sources (ADR-20) -----------------------------------------------------------
    def list_tenant_providers(self) -> list[Record]:
        return sorted((dict(p) for p in self._need("tenant_admin")["providers"]), key=lambda p: p["name"].lower())

    def save_tenant_provider(self, provider: Record) -> Record:
        org = self._need("tenant_admin")
        row, before = upsert_in_list(
            org["providers"], provider, scope="tenant", new_id=lambda: f"lp-o-{uuid.uuid4().hex[:8]}",
            duplicate="A learning source with this name already exists in your organisation.")
        self._audit(org, "learning_source.update" if before else "learning_source.create", "learning_source",
                    row["id"], before=before, after={"name": row["name"], "url": row["url"], "archived": row["archived"]})
        return row

    def delete_tenant_provider(self, provider_id: str) -> str:
        org = self._need("tenant_admin")
        row = next((p for p in org["providers"] if p["id"] == provider_id), None)
        if row is None:
            raise KeyError(provider_id)
        before = {"name": row["name"], "url": row["url"], "archived": row["archived"]}
        outcome = remove_in_list(org["providers"], provider_id, in_use=self._provider_in_use(provider_id))
        self._audit(org, "learning_source.archive" if outcome == "archived" else "learning_source.delete",
                    "learning_source", provider_id, before=before)
        return outcome

    def list_cost_centers(self) -> list[Record]:
        return sorted(self._need("manager")["cost_centers"], key=lambda c: c["code"])

    # ---- organisation admin ------------------------------------------------------------------
    def update_member(self, member_id: str, role: str | None = None, cost_center_id: str | None = None,
                      clear_cost_center: bool = False) -> Record:
        org = self._need("tenant_admin")
        pid = self._member_id(org, member_id)
        m = org["members"][pid]
        before = dict(m)
        if role is not None and role != m["role"]:
            if role not in team.ROLES:
                raise ValueError(f"Unknown role {role!r}.")
            team.check_last_admin([{"id": k, "role": v["role"]} for k, v in org["members"].items()], pid, role)
            m["role"] = role
        if clear_cost_center:
            m["cost_center_id"] = None
        elif cost_center_id is not None:
            if not any(c["id"] == cost_center_id for c in org["cost_centers"]):
                raise KeyError(cost_center_id)
            m["cost_center_id"] = cost_center_id
        if m != before:
            self._audit(org, "member.update", "member", pid, before=before, after=dict(m))
        return self._member_record(org, pid)

    def remove_member(self, member_id: str) -> None:
        org = self._need("tenant_admin")
        pid = self._member_id(org, member_id)
        if pid == self.persona_id:
            raise ValueError("You cannot remove yourself. Ask another Tenant Admin.")
        items = self._colleague(pid)["development"]
        self._audit(org, "member.remove", "member", pid, before={"role": org["members"][pid]["role"]})
        for item in items:
            item["shared"] = False
        del org["members"][pid]

    def save_cost_center(self, cost_center: Record) -> Record:
        org = self._need("tenant_admin")
        code = (cost_center.get("code") or "").strip().upper()
        name = (cost_center.get("name") or "").strip()
        if not code or not name:
            raise ValueError("A cost center needs a code and a name.")
        if cost_center.get("currency") not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        budget = float(cost_center.get("annual_budget") or 0)
        if budget < 0:
            raise ValueError("The budget cannot be negative.")
        cc_id = cost_center.get("id")
        if any(c["code"] == code and c["id"] != cc_id for c in org["cost_centers"]):
            raise ValueError("A cost center with this code already exists.")
        values = {"code": code, "name": name, "annual_budget": budget, "currency": cost_center["currency"]}
        if cc_id:
            cc = next((c for c in org["cost_centers"] if c["id"] == cc_id), None)
            if cc is None:
                raise KeyError(cc_id)
            before = {k: cc[k] for k in values}
            cc.update(values)
            self._audit(org, "cost_center.update", "cost_center", cc_id, before=before, after=values)
        else:
            cc = {"id": f"cc-{uuid.uuid4().hex[:8]}", **values}
            org["cost_centers"].append(cc)
            self._audit(org, "cost_center.create", "cost_center", cc["id"], after=values)
        return dict(cc)

    def delete_cost_center(self, cost_center_id: str) -> None:
        org = self._need("tenant_admin")
        cc = next((c for c in org["cost_centers"] if c["id"] == cost_center_id), None)
        if cc is None:
            raise KeyError(cost_center_id)
        org["cost_centers"].remove(cc)
        for m in org["members"].values():  # like ON DELETE SET NULL
            if m["cost_center_id"] == cost_center_id:
                m["cost_center_id"] = None
        self._audit(org, "cost_center.delete", "cost_center", cost_center_id,
                    before={"code": cc["code"], "name": cc["name"]})

    def list_domains(self) -> list[Record]:
        return sorted(self._need("tenant_admin")["domains"], key=lambda d: d["domain"])

    def add_domain(self, domain: str, issuer: str) -> Record:
        org = self._need("tenant_admin")
        domain = (domain or "").strip().lower().lstrip("@")
        issuer = (issuer or "").strip().rstrip("/")
        if "." not in domain or " " in domain or not issuer.startswith(("https://", "http://")):
            raise ValueError("Enter a domain like example.com and the sign-in provider's issuer URL.")
        everyone = [d for t in self._store.get(TENANTS_KEY, {}).values() for d in t["domains"]]
        if any(d["domain"] == domain and d["issuer"] == issuer and (d["approved"] or d in org["domains"])
               for d in everyone):
            raise ValueError(team.DOMAIN_TAKEN)
        d = {"id": f"d-{uuid.uuid4().hex[:8]}", "domain": domain, "issuer": issuer, "approved": False}
        org["domains"].append(d)
        self._audit(org, "domain.add", "domain", d["id"], after={"domain": domain, "issuer": issuer, "approved": False})
        return d

    def delete_domain(self, domain_id: str) -> None:
        org = self._need("tenant_admin")
        d = next((d for d in org["domains"] if d["id"] == domain_id), None)
        if d is None:
            raise KeyError(domain_id)
        org["domains"].remove(d)
        self._audit(org, "domain.remove", "domain", domain_id, before={"domain": d["domain"], "issuer": d["issuer"]})

    # Demo users have no email address, so nobody can invite them (ADR-28).
    def list_my_invites(self) -> list[Record]:
        return []

    def accept_invite(self, invite_id: str) -> None:
        raise KeyError(invite_id)

    def decline_invite(self, invite_id: str) -> None:
        raise KeyError(invite_id)

    def list_invites(self) -> list[Record]:
        return list(self._need("tenant_admin")["invites"])

    def add_invite(self, email: str, role: str) -> Record:
        org = self._need("tenant_admin")
        email = (email or "").strip().lower()
        if not team.is_email(email) or role not in team.ROLES:
            raise ValueError("Enter an email address and a role.")
        if any(i["email"] == email for i in org["invites"]):
            raise ValueError("This person is already invited.")
        inv = {"id": f"i-{uuid.uuid4().hex[:8]}", "email": email, "role": role, "used": False, "declined": False}
        org["invites"].insert(0, inv)
        self._audit(org, "invite.add", "invite", inv["id"], after={"email": email, "role": role})
        return inv

    def delete_invite(self, invite_id: str) -> None:
        org = self._need("tenant_admin")
        inv = next((i for i in org["invites"] if i["id"] == invite_id), None)
        if inv is None:
            raise KeyError(invite_id)
        org["invites"].remove(inv)
        self._audit(org, "invite.remove", "invite", invite_id, before={"email": inv["email"], "role": inv["role"]})

    def set_tenant_currency(self, currency: str) -> Record:
        org = self._need("tenant_admin")
        if currency not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        if currency != org["base_currency"]:
            self._audit(org, "tenant.currency", "tenant", self._tenant_slug(),
                        before={"base_currency": org["base_currency"]}, after={"base_currency": currency})
            org["base_currency"] = currency
        return {"base_currency": currency}

    def list_audit_events(self, limit: int = 200) -> list[Record]:
        return self._need("tenant_admin")["audit"][:limit]

    # ---- platform admin ------------------------------------------------------------------------
    def _need_platform(self) -> Record:
        if self.persona_id not in mock_platform_admins():
            raise PermissionError("This needs the Platform Admin role.")
        return self._store.setdefault(PLATFORM_KEY, {"tenants": []})

    def _domain_claims(self) -> list[tuple[Record, Record]]:
        self._need_platform()
        orgs = [_tenant_state(self._store, slug) for slug in fixtures.tenant_slugs()]
        return [(org, d) for org in orgs for d in org["domains"]]

    def _domain_claim(self, domain_id: str) -> tuple[Record, Record]:
        found = next(((org, d) for org, d in self._domain_claims() if d["id"] == domain_id), None)
        if found is None:
            raise KeyError(domain_id)
        return found

    def list_domain_claims(self) -> list[Record]:
        return sorted((d | {"tenant": org["name"]} for org, d in self._domain_claims()),
                      key=lambda d: (d["approved"], d["domain"], d["tenant"]))

    def approve_domain(self, domain_id: str) -> None:
        org, d = self._domain_claim(domain_id)
        if d["approved"]:
            return
        if any(o is not d and o["approved"] and (o["domain"], o["issuer"]) == (d["domain"], d["issuer"])
               for _org, o in self._domain_claims()):
            raise ValueError(team.DOMAIN_TAKEN)
        d["approved"] = True
        self._audit(org, "domain.approve", "domain", domain_id, after={"domain": d["domain"], "issuer": d["issuer"]})

    def reject_domain(self, domain_id: str) -> None:
        org, d = self._domain_claim(domain_id)
        org["domains"].remove(d)
        self._audit(org, "domain.reject", "domain", domain_id,
                    before={"domain": d["domain"], "issuer": d["issuer"], "approved": d["approved"]})

    def list_platform_providers(self) -> list[Record]:
        self._need_platform()
        return sorted((dict(p) for p in platform_rows(self._store)), key=lambda p: p["name"].lower())

    def save_platform_provider(self, provider: Record) -> Record:
        self._need_platform()
        row, _before = upsert_in_list(
            platform_rows(self._store), provider, scope="platform", new_id=lambda: f"lp-p-{uuid.uuid4().hex[:8]}",
            duplicate="A learning source with this name is already on the platform list.")
        return row

    def delete_platform_provider(self, provider_id: str) -> str:
        self._need_platform()
        return remove_in_list(platform_rows(self._store), provider_id, in_use=self._provider_in_use(provider_id))

    def list_tenants(self) -> list[Record]:
        created = self._need_platform()["tenants"]
        out = []
        for pid in fixtures.persona_ids():
            p = fixtures.persona(pid)["profile"]
            if not p.get("tenant"):
                out.append({"id": f"personal-{pid}", "slug": f"personal-{pid}", "name": f"{pid.title()}'s workspace",
                            "kind": "personal", "base_currency": p["base_currency"], "members": 1, "created_at": None})
        for slug in fixtures.tenant_slugs():
            org = _tenant_state(self._store, slug)
            out.append({"id": slug, "slug": slug, "name": org["name"], "kind": "corporate",
                        "base_currency": org["base_currency"], "members": len(org["members"]), "created_at": None})
        return sorted(out + list(created), key=lambda t: (t["kind"], t["name"]))

    def create_tenant(self, tenant: Record) -> Record:
        state = self._need_platform()
        name, slug = (tenant.get("name") or "").strip(), (tenant.get("slug") or "").strip().lower()
        if not name or not slug.replace("-", "").isalnum():
            raise ValueError("A tenant needs a name and a short id (letters, digits and dashes).")
        if tenant.get("base_currency") not in CURRENCIES:
            raise ValueError("Pick PLN, EUR or USD.")
        if any(t["slug"] == slug for t in self.list_tenants()):
            raise ValueError("A tenant with this id already exists.")
        rec = {"id": slug, "slug": slug, "name": name, "kind": "corporate", "base_currency": tenant["base_currency"],
               "members": 0, "created_at": _now()}
        state["tenants"].append(rec)
        return rec
