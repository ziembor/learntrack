"""/auth/* routes: login, callback, logout, config (ADR-16).

No `from __future__ import annotations` here: FastAPI must see the real Annotated dependency types.
"""

import logging
from typing import Annotated, Any, Callable
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth import LOGIN_COOKIE, SESSION_COOKIE
from backend.auth import sessions as sess
from backend.auth.crypto import TokenCipher, new_token, pkce_pair
from backend.auth.oidc import OidcClient, OidcError
from backend.settings import Settings

log = logging.getLogger("learntrack.auth")


def safe_return_to(target: str | None, ui_url: str) -> str:
    """Only ever send the browser back into the UI (no open redirect)."""
    base = urlsplit(ui_url)
    if target:
        t = urlsplit(target)
        if (t.scheme, t.netloc) == (base.scheme, base.netloc):
            return target
    return ui_url


def _error_page(message: str, ui_url: str, status: int = 400) -> HTMLResponse:
    from html import escape

    body = (f"<!doctype html><title>Sign-in failed</title><body style='font-family:sans-serif;max-width:36em;"
            f"margin:4em auto'><h2>Sign-in did not complete</h2><p>{escape(message)}</p>"
            f"<p><a href='{escape(ui_url)}'>Back to LearnTrack</a></p></body>")
    return HTMLResponse(body, status_code=status)


def add_auth_routes(app: FastAPI, settings: Settings, session_dep: Callable[..., Any]) -> None:
    router = APIRouter(prefix="/auth", tags=["auth"])
    Session = Annotated[AsyncSession, Depends(session_dep, scope="function")]
    cookie_opts = {"httponly": True, "samesite": "lax", "secure": settings.cookie_secure, "path": "/"}

    def oidc(request: Request) -> OidcClient:
        client = request.app.state.oidc
        if client is None:
            raise HTTPException(404, "OIDC sign-in is not configured.")
        return client

    def cipher(request: Request) -> TokenCipher:
        return request.app.state.token_cipher

    @router.get("/config")
    async def config() -> dict[str, Any]:
        """What the UI needs to draw its sign-in screen. Contains no secrets."""
        return {
            "oidc": settings.oidc_enabled,
            "dev_login": settings.dev_login_enabled,
            "issuer": settings.oidc_issuer_url if settings.oidc_enabled else None,
            "login_url": f"{settings.public_api_url}/auth/login" if settings.oidc_enabled else None,
            "logout_url": f"{settings.public_api_url}/auth/logout" if settings.oidc_enabled else None,
        }

    @router.get("/login")
    async def login(request: Request, s: Session, return_to: str | None = Query(None)) -> RedirectResponse:
        client = oidc(request)
        state, nonce = new_token(), new_token()
        verifier, challenge = pkce_pair()
        await sess.save_pending(s, state, nonce, verifier, safe_return_to(return_to, settings.ui_url))
        try:
            url = await client.authorization_url(state, nonce, challenge)
        except (httpx.HTTPError, OidcError) as exc:
            log.warning("OIDC discovery failed: %s", exc)
            raise HTTPException(503, "The sign-in provider is not reachable.") from exc
        r = RedirectResponse(url, status_code=303)
        # Binds this browser to the state: a callback carrying someone else's state is refused (login CSRF).
        r.set_cookie(LOGIN_COOKIE, state, max_age=sess.PENDING_MINUTES * 60, **cookie_opts)
        return r

    @router.get("/callback", response_model=None)
    async def callback(request: Request, s: Session, code: str | None = None, state: str | None = None,
                       error: str | None = None, error_description: str | None = None):
        client = oidc(request)
        if error:
            # Anyone can write a link to this page, so its text is never shown, only logged.
            log.warning("OIDC provider returned an error: %.100r %.500r", error, error_description)
            return _error_page("The sign-in provider did not sign you in. Try again, or ask your administrator.",
                               settings.ui_url)
        if not code or not state or request.cookies.get(LOGIN_COOKIE) != state:
            return _error_page("This sign-in link is not for this browser, or it was already used. Start again.",
                               settings.ui_url)
        pending = await sess.take_pending(s, state)
        if pending is None:
            return _error_page("The sign-in took too long or was already used. Start again.", settings.ui_url)
        try:
            tokens = await client.exchange(code, pending.code_verifier)
            ident = await client.verify_id_token(tokens["id_token"], pending.nonce)
        except OidcError as exc:
            log.warning("OIDC callback rejected: %s", exc)
            return _error_page(str(exc), settings.ui_url)
        except httpx.HTTPError as exc:
            log.warning("OIDC token call failed: %s", exc)
            return _error_page("The sign-in provider is not reachable.", settings.ui_url, 503)
        user = await sess.user_for_identity(s, ident)
        sid = await sess.create_session(s, cipher(request), user, tokens, settings.session_max_hours)
        r = RedirectResponse(pending.return_to, status_code=303)
        r.set_cookie(SESSION_COOKIE, sid, max_age=settings.session_max_hours * 3600, **cookie_opts)
        r.delete_cookie(LOGIN_COOKIE, path="/")
        return r

    @router.get("/logout")
    async def logout(request: Request, s: Session) -> RedirectResponse:
        sid = request.cookies.get(SESSION_COOKIE)
        if sid:
            await sess.end_session(s, sid)
        r = RedirectResponse(settings.ui_url, status_code=303)
        r.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)
        return r

    app.include_router(router)
