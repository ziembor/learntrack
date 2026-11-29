"""LearnTrack API (phase 2): `uv run uvicorn backend.api.app:app --port 8000`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.schemas import ActivityIn, CpeEntryIn, CredentialIn, CredentialPatch, CycleIn, CyclePatch, ProfilePatch
from backend.db import make_engine, make_sessionmaker
from backend.domain import workspace as ws
from backend.models import Tenant, User
from backend.seed import load_persona
from backend.services.store import NotFound, WorkspaceStore
from backend.settings import Settings, get_settings, today

API = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        app.state.sessionmaker = make_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="LearnTrack API", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "Not found"}, status_code=404)

    async def session(request: Request) -> AsyncIterator[AsyncSession]:
        async with request.app.state.sessionmaker() as s, s.begin():
            yield s

    Session = Annotated[AsyncSession, Depends(session)]

    async def current_store(s: Session, x_dev_user: Annotated[str | None, Header()] = None) -> WorkspaceStore:
        if not settings.dev_login:
            raise HTTPException(401, "Sign-in is not configured (dev login disabled, OIDC arrives in phase 3).")
        if not x_dev_user:
            raise HTTPException(401, "Missing X-Dev-User header.")
        user = await s.scalar(select(User).where(User.dev_login == x_dev_user))
        if user is None:
            raise HTTPException(401, "Unknown demo user.")
        tenant = await s.get(Tenant, user.tenant_id)
        return WorkspaceStore(s, user, tenant, today())

    Store = Annotated[WorkspaceStore, Depends(current_store)]

    # ---- health / dev ---------------------------------------------------------
    @app.get("/healthz")
    async def healthz(s: Session) -> dict[str, Any]:
        version = await s.scalar(select(func.version()))
        return {"status": "ok", "postgres": version}

    @app.get(f"{API}/dev/personas")
    async def personas(s: Session) -> list[dict[str, Any]]:
        if not settings.dev_login:
            raise HTTPException(404)
        users = await s.scalars(select(User).where(User.dev_login.is_not(None)).order_by(User.dev_login))
        out = []
        for u in users:
            out.append(WorkspaceStore(s, u, await s.get(Tenant, u.tenant_id), today()).profile())
        return out

    @app.post(f"{API}/dev/reset", status_code=204)
    async def reset(store: Store) -> None:
        await load_persona(store.s, store.user, store.tenant)

    # ---- profile --------------------------------------------------------------
    @app.get(f"{API}/me")
    async def me(store: Store) -> dict[str, Any]:
        return store.profile()

    @app.patch(f"{API}/me")
    async def patch_me(body: ProfilePatch, store: Store) -> dict[str, Any]:
        return await store.update_profile(body.model_dump(exclude_unset=True))

    # ---- roadmap --------------------------------------------------------------
    @app.get(f"{API}/activities")
    async def activities(store: Store) -> list[dict[str, Any]]:
        return await store.list_activities()

    @app.post(f"{API}/activities", status_code=201)
    async def create_activity(body: ActivityIn, store: Store) -> dict[str, Any]:
        data = body.model_dump(exclude_unset=True, exclude={"id"})
        if not data.get("title") or not data.get("activity_type"):
            raise HTTPException(422, "title and activity_type are required")
        data.setdefault("code", data["title"][:16].upper())
        return await store.upsert_activity(data)

    @app.patch(f"{API}/activities/{{activity_id}}")
    async def update_activity(activity_id: str, body: ActivityIn, store: Store) -> dict[str, Any]:
        return await store.upsert_activity(body.model_dump(exclude_unset=True) | {"id": activity_id})

    @app.delete(f"{API}/activities/{{activity_id}}", status_code=204)
    async def delete_activity(activity_id: str, store: Store) -> None:
        await store.delete_activity(activity_id)

    # ---- credentials ------------------------------------------------------------
    @app.get(f"{API}/credentials")
    async def credentials(store: Store) -> list[dict[str, Any]]:
        return await store.list_credentials()

    @app.post(f"{API}/credentials", status_code=201)
    async def create_credential(body: CredentialIn, store: Store) -> dict[str, Any]:
        return await store.add_credential(body.model_dump())

    @app.patch(f"{API}/credentials/{{credential_id}}")
    async def update_credential(credential_id: str, body: CredentialPatch, store: Store) -> dict[str, Any]:
        return await store.update_credential(credential_id, body.model_dump(exclude_unset=True))

    @app.delete(f"{API}/credentials/{{credential_id}}", status_code=204)
    async def delete_credential(credential_id: str, store: Store) -> None:
        await store.delete_credential(credential_id)

    @app.get(f"{API}/imports/mslearn/preview")
    async def import_preview(store: Store) -> dict[str, Any]:
        return await store.preview_transcript_import()

    @app.post(f"{API}/imports/mslearn/apply")
    async def import_apply(store: Store) -> dict[str, Any]:
        return await store.apply_import()

    # ---- CPE ------------------------------------------------------------------
    @app.get(f"{API}/cycles")
    async def cycles(store: Store) -> list[dict[str, Any]]:
        return await store.list_cycles()

    @app.post(f"{API}/cycles", status_code=201)
    async def create_cycle(body: CycleIn, store: Store) -> dict[str, Any]:
        return await store.add_cycle(body.model_dump(mode="json"))

    @app.patch(f"{API}/cycles/{{credential}}")
    async def patch_cycle(credential: str, body: CyclePatch, store: Store) -> dict[str, Any]:
        return await store.update_cycle(credential, body.model_dump(exclude_unset=True))

    @app.get(f"{API}/cpe/entries")
    async def cpe_entries(store: Store) -> list[dict[str, Any]]:
        return await store.list_cpe_entries()

    @app.post(f"{API}/cpe/validate")
    async def cpe_validate(body: CpeEntryIn, store: Store) -> dict[str, Any]:
        return ws.validation_to_dict(await store.validate_cpe(body.model_dump(mode="json")))

    @app.post(f"{API}/cpe/entries", status_code=201)
    async def cpe_add(body: CpeEntryIn, store: Store) -> Any:
        try:
            return await store.add_cpe_entry(body.model_dump(mode="json"))
        except ValueError as exc:
            return JSONResponse({"detail": "CPE claim rejected", "errors": exc.args[0]}, status_code=422)

    @app.post(f"{API}/cpe/entries/{{entry_id}}/validate")
    async def cpe_validate_edit(entry_id: str, body: CpeEntryIn, store: Store) -> dict[str, Any]:
        return ws.validation_to_dict(await store.validate_cpe_edit(entry_id, body.model_dump(mode="json")))

    @app.put(f"{API}/cpe/entries/{{entry_id}}")
    async def cpe_update(entry_id: str, body: CpeEntryIn, store: Store) -> Any:
        try:
            return await store.update_cpe_entry(entry_id, body.model_dump(mode="json"))
        except ValueError as exc:
            return JSONResponse({"detail": "CPE claim rejected", "errors": exc.args[0]}, status_code=422)

    @app.delete(f"{API}/cpe/entries/{{entry_id}}", status_code=204)
    async def cpe_delete(entry_id: str, store: Store) -> None:
        await store.delete_cpe_entry(entry_id)

    @app.delete(f"{API}/evidence/{{evidence_id}}", status_code=204)
    async def evidence_delete(evidence_id: str, store: Store) -> None:
        await store.delete_evidence(evidence_id)

    # ---- evidence ---------------------------------------------------------------
    @app.get(f"{API}/evidence")
    async def evidence(store: Store, entry_id: str | None = Query(None)) -> list[dict[str, Any]]:
        return await store.list_evidence(entry_id)

    @app.post(f"{API}/cpe/entries/{{entry_id}}/evidence", status_code=201)
    async def upload_evidence(entry_id: str, store: Store, file: UploadFile = File(...)) -> dict[str, Any]:
        payload = await file.read(settings.max_upload_bytes + 1)
        if len(payload) > settings.max_upload_bytes:
            raise HTTPException(413, f"File is larger than {settings.max_upload_bytes // (1024 * 1024)} MB.")
        if not payload:
            raise HTTPException(422, "File is empty.")
        return await store.attach_evidence(entry_id, file.filename or "evidence", file.content_type or "", payload)

    @app.get(f"{API}/evidence/{{evidence_id}}/content")
    async def evidence_content(evidence_id: str, store: Store) -> Response:
        meta, payload = await store.evidence_payload(evidence_id)
        if payload is None:
            raise HTTPException(404, "This demo file has no stored content.")
        safe_name = "".join(ch for ch in meta["filename"] if ch.isprintable() and ch not in '"\\') or "evidence"
        return Response(payload, media_type=meta["mime"],
                        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})

    # ---- summaries ----------------------------------------------------------------
    @app.get(f"{API}/summary/cycles")
    async def summary_cycles(store: Store) -> list[dict[str, Any]]:
        return await store.cycle_summary()

    @app.get(f"{API}/summary/spend")
    async def summary_spend(store: Store, year: int | None = Query(None)) -> list[dict[str, Any]]:
        return await store.spend_summary(year)

    @app.get(f"{API}/fx")
    async def fx(store: Store) -> dict[str, Any]:
        return await store.fx_info()

    @app.get(f"{API}/export")
    async def export(store: Store) -> dict[str, Any]:
        return await store.export()

    return app


app = create_app()
