"""LearnTrack API: `uv run uvicorn backend.api.app:app --port 8000`.

Sign-in: OIDC sessions (ADR-16) via the X-Session-Id header, or the dev X-Dev-User header when enabled.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile

from backend.api.schemas import (
    ActivityIn,
    CpeEntryIn,
    CredentialIn,
    CredentialPatch,
    CycleIn,
    CyclePatch,
    DevelopmentItemIn,
    NotificationsRead,
    ProfilePatch,
    ProviderIn,
    ProviderPatch,
    TranscriptIn,
)
from backend.api.downloads import attachment_headers
from backend.auth.crypto import TokenCipher
from backend.auth.oidc import OidcClient
from backend.api.team_routes import add_team_routes
from backend.auth.routes import add_auth_routes
from backend.auth.sessions import resolve_session
from backend.db import engine_for, make_sessionmaker
from backend.domain import workspace as ws
from backend.models import Tenant, User
from backend.seed import get_or_create_user, load_persona
from backend.services import membership
from backend.services.store import NotFound, WorkspaceStore
from backend.settings import Settings, get_settings, today
from backend.version import VERSION

API = "/api/v1"


# FastAPI reads a JSON body before it checks who is calling, so the size must be limited for everyone.
MAX_BODY = 2 * 1024 * 1024  # the largest JSON body is a pasted transcript, far below this
FORM_OVERHEAD = 64 * 1024  # multipart boundaries and headers around an evidence file


def is_platform_admin(user: User, settings: Settings) -> bool:
    """The operator's allow-list (ADR-18): a demo login, or an email the provider verified at the last sign-in.
    An unverified email (or a preferred_username fallback) never grants it."""
    allow = settings.platform_admin_set
    if user.dev_login and user.dev_login.lower() in allow:
        return True
    return bool(user.email and user.email_verified and user.email.strip().lower() in allow)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # Fail at start-up, not at the first sign-in, if OIDC is half configured (ADR-16).
    cipher = None
    if settings.oidc_enabled:
        if not settings.oidc_client_id:
            raise RuntimeError("OIDC_ISSUER_URL is set but OIDC_CLIENT_ID is not.")
        cipher = TokenCipher(settings.session_encryption_key)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = engine_for(settings)
        app.state.sessionmaker = make_sessionmaker(engine)
        async with httpx.AsyncClient(timeout=10.0) as http:
            app.state.oidc = OidcClient(
                http, settings.oidc_issuer_url, settings.oidc_client_id, settings.oidc_client_secret,
                f"{settings.public_api_url}/auth/callback", settings.oidc_scopes,
                settings.oidc_trusted_email_domain_set,
            ) if settings.oidc_enabled else None
            yield
        await engine.dispose()

    app = FastAPI(title="LearnTrack API", version=VERSION, lifespan=lifespan, max_body_size=MAX_BODY)
    app.state.settings = settings
    app.state.token_cipher = cipher

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "Not found"}, status_code=404)

    @app.exception_handler(PermissionError)
    async def _forbidden(_: Request, exc: PermissionError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(ValueError)
    async def _invalid(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(DBAPIError)
    async def _refused_by_database(_: Request, exc: DBAPIError) -> JSONResponse:
        """A value the checks above let through but PostgreSQL cannot store (SQLSTATE class 22, data exception)."""
        if not str(getattr(exc.orig, "sqlstate", "") or "").startswith("22"):
            raise exc
        return JSONResponse({"detail": "One of the values cannot be saved. Check the text and numbers."},
                            status_code=422)

    async def session(request: Request) -> AsyncIterator[AsyncSession]:
        async with request.app.state.sessionmaker() as s, s.begin():
            yield s

    # scope="function" commits before the response is sent, so a failed commit is an error, not a success.
    # Every use must have the same scope (see add_auth_routes): another scope would open a second session.
    Session = Annotated[AsyncSession, Depends(session, scope="function")]

    async def current_store(
        s: Session,
        x_session_id: Annotated[str | None, Header()] = None,
        x_dev_user: Annotated[str | None, Header()] = None,
    ) -> WorkspaceStore:
        """Who is calling. The session id comes only from the X-Session-Id header (never the cookie), so a
        browser cannot be made to send authenticated API writes cross-site (ADR-16)."""
        user = None
        if x_session_id and settings.oidc_enabled:
            user = await resolve_session(s, x_session_id, settings.session_idle_minutes)
            if user is None:
                raise HTTPException(401, "Your session has ended. Sign in again.")
        elif x_dev_user and settings.dev_login_enabled:
            user = await s.scalar(select(User).where(User.dev_login == x_dev_user))
            if user is None:
                raise HTTPException(401, "Unknown demo user.")
        else:
            raise HTTPException(401, "Not signed in.")
        tenant = await s.get(Tenant, user.tenant_id)
        return WorkspaceStore(s, user, tenant, today(), platform_admin=is_platform_admin(user, settings))

    Store = Annotated[WorkspaceStore, Depends(current_store)]
    add_auth_routes(app, settings, session)
    add_team_routes(app, current_store)

    # ---- health / dev ---------------------------------------------------------
    @app.get("/healthz")
    async def healthz(s: Session) -> dict[str, Any]:
        version = await s.scalar(select(func.version()))
        return {"status": "ok", "postgres": version}

    @app.get(f"{API}/dev/personas")
    async def personas(s: Session) -> list[dict[str, Any]]:
        if not settings.dev_login_enabled:
            raise HTTPException(404)
        users = await s.scalars(select(User).where(User.dev_login.is_not(None)).order_by(User.dev_login))
        out = []
        for u in users:
            out.append(WorkspaceStore(s, u, await s.get(Tenant, u.tenant_id), today()).profile())
        return out

    @app.post(f"{API}/dev/reset", status_code=204)
    async def reset(store: Store) -> None:
        if not settings.dev_login_enabled or not store.user.dev_login:
            raise HTTPException(404, "Only demo users can be reset.")
        # Puts a demo colleague back into their organisation if they were removed from it.
        user, tenant, _ = await get_or_create_user(store.s, store.user.dev_login)
        await load_persona(store.s, user, tenant)

    # ---- profile --------------------------------------------------------------
    @app.get(f"{API}/me")
    async def me(store: Store) -> dict[str, Any]:
        return store.profile()

    @app.patch(f"{API}/me")
    async def patch_me(body: ProfilePatch, store: Store) -> dict[str, Any]:
        return await store.update_profile(body.model_dump(exclude_unset=True))

    # ---- invites for the caller (ADR-28) ----------------------------------------
    @app.get(f"{API}/invites")
    async def my_invites(store: Store) -> list[dict[str, Any]]:
        return await membership.my_invites(store)

    @app.post(f"{API}/invites/{{invite_id}}/accept", status_code=204)
    async def accept_invite(invite_id: str, store: Store) -> None:
        await membership.accept_invite(store, invite_id)

    @app.post(f"{API}/invites/{{invite_id}}/decline", status_code=204)
    async def decline_invite(invite_id: str, store: Store) -> None:
        await membership.decline_invite(store, invite_id)

    # ---- roadmap --------------------------------------------------------------
    @app.get(f"{API}/providers")
    async def providers(store: Store) -> list[dict[str, Any]]:
        return await store.list_providers()

    @app.get(f"{API}/providers/mine")
    async def own_providers(store: Store) -> list[dict[str, Any]]:
        return await store.list_own_providers()

    @app.post(f"{API}/providers/mine", status_code=201)
    async def create_own_provider(body: ProviderIn, store: Store) -> dict[str, Any]:
        return await store.save_own_provider(body.model_dump())

    @app.patch(f"{API}/providers/mine/{{provider_id}}")
    async def update_own_provider(provider_id: str, body: ProviderPatch, store: Store) -> dict[str, Any]:
        return await store.save_own_provider(body.model_dump(exclude_unset=True) | {"id": provider_id})

    @app.delete(f"{API}/providers/mine/{{provider_id}}")
    async def delete_own_provider(provider_id: str, store: Store) -> dict[str, str]:
        return {"outcome": await store.remove_own_provider(provider_id)}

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

    # ---- development (ADR-26) ---------------------------------------------------
    @app.get(f"{API}/development")
    async def development(store: Store) -> list[dict[str, Any]]:
        return await store.list_development()

    @app.post(f"{API}/development", status_code=201)
    async def create_development_item(body: DevelopmentItemIn, store: Store) -> dict[str, Any]:
        data = body.model_dump(exclude_unset=True)
        if not all(data.get(f) for f in ("kind", "title", "perspective")):
            raise HTTPException(422, "kind, title and perspective are required")
        return await store.upsert_development(data)

    @app.patch(f"{API}/development/{{item_id}}")
    async def update_development_item(item_id: str, body: DevelopmentItemIn, store: Store) -> dict[str, Any]:
        return await store.upsert_development(body.model_dump(exclude_unset=True) | {"id": item_id})

    @app.delete(f"{API}/development/{{item_id}}", status_code=204)
    async def delete_development_item(item_id: str, store: Store) -> None:
        await store.delete_development(item_id)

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

    @app.post(f"{API}/imports/mslearn/preview")
    async def import_preview(body: TranscriptIn, store: Store) -> dict[str, Any]:
        return await store.preview_transcript_import(body.text)

    @app.post(f"{API}/imports/mslearn/apply")
    async def import_apply(body: TranscriptIn, store: Store) -> dict[str, Any]:
        return await store.apply_import(body.text)

    # ---- CPE ------------------------------------------------------------------
    @app.get(f"{API}/cycles")
    async def cycles(store: Store) -> list[dict[str, Any]]:
        return await store.list_cycles()

    @app.post(f"{API}/cycles", status_code=201)
    async def create_cycle(body: CycleIn, store: Store) -> dict[str, Any]:
        return await store.add_cycle(body.model_dump(mode="json"))

    @app.patch(f"{API}/cycles/{{credential}}")
    async def patch_cycle(credential: str, body: CyclePatch, store: Store,
                          start: date | None = Query(None)) -> dict[str, Any]:
        """`start` picks one of several cycles; without it, the latest that has started."""
        return await store.update_cycle(credential, body.model_dump(exclude_unset=True), start)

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

    @app.post(f"{API}/cpe/entries/{{entry_id}}/evidence", status_code=201,
              max_body_size=settings.max_upload_bytes + FORM_OVERHEAD)
    async def upload_evidence(entry_id: str, store: Store, request: Request) -> dict[str, Any]:
        # Read here, not as a File(...) parameter: FastAPI would read the upload before it checks the session.
        async with request.form(max_files=1, max_fields=1) as form:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise HTTPException(422, "Send the file in the form field “file”.")
            payload = await file.read(settings.max_upload_bytes + 1)
            filename, mime = file.filename or "evidence", file.content_type or ""
        if len(payload) > settings.max_upload_bytes:
            raise HTTPException(413, f"File is larger than {settings.max_upload_bytes // (1024 * 1024)} MB.")
        if not payload:
            raise HTTPException(422, "File is empty.")
        return await store.attach_evidence(entry_id, filename, mime, payload)

    @app.get(f"{API}/evidence/{{evidence_id}}/content")
    async def evidence_content(evidence_id: str, store: Store) -> Response:
        meta, payload = await store.evidence_payload(evidence_id)
        if payload is None:
            raise HTTPException(404, "This demo file has no stored content.")
        return Response(payload, media_type=meta["mime"], headers=attachment_headers(meta["filename"]))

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

    @app.post(f"{API}/fx/refresh", status_code=202)
    async def fx_refresh(store: Store) -> dict[str, Any]:
        """Queue an ECB rate sync now (ADR-17); the worker runs it. Poll /jobs/{id} for the outcome."""
        return await store.refresh_fx(datetime.now(timezone.utc).strftime("%Y%m%d%H%M"))

    @app.get(f"{API}/fx/last-sync")
    async def fx_last_sync(store: Store) -> dict[str, Any] | None:
        return await store.last_fx_job()

    @app.get(f"{API}/jobs/{{job_id}}")
    async def job(job_id: str, store: Store) -> dict[str, Any]:
        return await store.get_job(job_id)

    # ---- notifications ----------------------------------------------------------------
    @app.get(f"{API}/notifications")
    async def notifications(store: Store, unread: bool = Query(False)) -> list[dict[str, Any]]:
        return await store.list_notifications(unread)

    @app.post(f"{API}/notifications/read")
    async def notifications_read(body: NotificationsRead, store: Store) -> dict[str, int]:
        return {"updated": await store.mark_notifications_read(body.ids)}

    @app.get(f"{API}/export")
    async def export(store: Store) -> dict[str, Any]:
        return await store.export()

    return app


app = create_app()
