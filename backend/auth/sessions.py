"""Database side of sign-in: pending logins, users from OIDC identities, and sessions (ADR-16)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.crypto import TokenCipher, digest, new_token
from backend.auth.oidc import Identity
from backend.models import AuditEvent, AuthPendingLogin, AuthSession, Tenant, TenantDomain, TenantInvite, User
from backend.services.membership import personal_tenant

PENDING_MINUTES = 10
TOUCH_EVERY = timedelta(minutes=5)  # write last_seen_at at most this often


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Pending:
    nonce: str
    code_verifier: str
    return_to: str


# ---- pending logins ----------------------------------------------------------------------
async def save_pending(s: AsyncSession, state: str, nonce: str, code_verifier: str, return_to: str) -> None:
    await s.execute(delete(AuthPendingLogin).where(
        AuthPendingLogin.created_at < utcnow() - timedelta(minutes=PENDING_MINUTES)))
    s.add(AuthPendingLogin(state_hash=digest(state), nonce=nonce, code_verifier=code_verifier, return_to=return_to))
    await s.flush()


async def take_pending(s: AsyncSession, state: str) -> Pending | None:
    """One-shot: the row is deleted whether or not it is still fresh."""
    row = await s.scalar(delete(AuthPendingLogin).where(AuthPendingLogin.state_hash == digest(state))
                         .returning(AuthPendingLogin))
    if row is None or row.created_at < utcnow() - timedelta(minutes=PENDING_MINUTES):
        return None
    return Pending(row.nonce, row.code_verifier, row.return_to)


# ---- users ---------------------------------------------------------------------------------
async def user_for_identity(s: AsyncSession, ident: Identity) -> User:
    """Find the user by (issuer, subject); on first sign-in create a personal tenant and an un-onboarded user."""
    user = await s.scalar(select(User).where(User.oidc_issuer == ident.issuer, User.oidc_subject == ident.subject))
    if user is not None:
        if ident.email and user.email != ident.email:
            user.email = ident.email
        user.email_verified = ident.email_verified  # re-evaluated on every sign-in
        return user
    tenant, role, how = await _organisation_for(s, ident)
    if tenant is None:
        label = ident.name or ident.email or "My"
        tenant = personal_tenant(label)
        s.add(tenant)
        await s.flush()
    user = User(tenant_id=tenant.id, oidc_issuer=ident.issuer, oidc_subject=ident.subject, email=ident.email,
                email_verified=ident.email_verified, display_name=(ident.name or "")[:200], onboarded=False,
                role=role)
    s.add(user)
    await s.flush()
    if how:
        s.add(AuditEvent(tenant_id=tenant.id, actor_user_id=user.id, actor_label=ident.email or ident.subject,
                         action="member.join", target_type="member", target_id=str(user.id),
                         after_state={"via": how, "role": role}))
        await s.flush()
    return user


async def _organisation_for(s: AsyncSession, ident: Identity) -> tuple[Tenant | None, str, str | None]:
    """First sign-in only (ADR-18): an approved domain mapping pinned to this issuer joins a verified email. An
    invite alone joins nobody: the person is asked first (ADR-28). Everyone else gets a personal workspace."""
    if not (ident.email and ident.email_verified):
        return None, "learner", None
    email = ident.email.strip().lower()
    domain = email.rsplit("@", 1)[-1]
    mapped = await s.scalar(select(TenantDomain).where(TenantDomain.domain == domain,
                                                       TenantDomain.issuer == ident.issuer.rstrip("/"),
                                                       TenantDomain.approved_at.is_not(None)))  # ADR-24
    if mapped is not None:
        invite = await s.scalar(select(TenantInvite).where(
            TenantInvite.email == email, TenantInvite.tenant_id == mapped.tenant_id, TenantInvite.used_at.is_(None),
            TenantInvite.declined_at.is_(None)))
        if invite is not None:  # they join this organisation anyway; the invite only adds the role
            invite.used_at = utcnow()
            return await s.get(Tenant, mapped.tenant_id), invite.role, "invite"
        return await s.get(Tenant, mapped.tenant_id), "learner", "domain"
    return None, "learner", None


# ---- sessions ------------------------------------------------------------------------------
async def create_session(s: AsyncSession, cipher: TokenCipher, user: User, tokens: dict, max_hours: int) -> str:
    """Returns the session id for the cookie. Only its hash is stored."""
    await s.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow()))
    sid = new_token()
    sid_hash = digest(sid)
    kept = {k: tokens.get(k) for k in ("access_token", "refresh_token", "id_token", "expires_in", "scope")}
    s.add(AuthSession(sid_hash=sid_hash, user_id=user.id, tenant_id=user.tenant_id,
                      tokens=cipher.seal(kept, aad=sid_hash), expires_at=utcnow() + timedelta(hours=max_hours)))
    await s.flush()
    return sid


async def resolve_session(s: AsyncSession, sid: str, idle_minutes: int) -> User | None:
    now = utcnow()
    row = await s.scalar(select(AuthSession).where(AuthSession.sid_hash == digest(sid)))
    if row is None:
        return None
    if row.expires_at <= now or row.last_seen_at <= now - timedelta(minutes=idle_minutes):
        await s.delete(row)
        return None
    if now - row.last_seen_at > TOUCH_EVERY:
        await s.execute(update(AuthSession).where(AuthSession.id == row.id).values(last_seen_at=now))
    return await s.get(User, row.user_id)


async def end_session(s: AsyncSession, sid: str) -> None:
    await s.execute(delete(AuthSession).where(AuthSession.sid_hash == digest(sid)))


async def session_tokens(s: AsyncSession, cipher: TokenCipher, sid: str) -> dict | None:
    row = await s.scalar(select(AuthSession).where(AuthSession.sid_hash == digest(sid)))
    return None if row is None else cipher.open(row.tokens, aad=row.sid_hash)
