from __future__ import annotations

import os
from datetime import date
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _env(name: str) -> AliasChoices:
    """Accept both LEARNTRACK_<NAME> and the bare <NAME> used in the requirements (OIDC_ISSUER_URL, ...)."""
    return AliasChoices(f"LEARNTRACK_{name}", name)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEARNTRACK_", env_file=".env", extra="ignore",
                                      populate_by_name=True)

    database_url: str = "postgresql+asyncpg://learntrack:learntrack@127.0.0.1:5432/learntrack"
    # ---- container stack (phase 6, ADR-19) ------------------------------------------------
    # True when database_url points at pgbouncer in transaction mode (turns off asyncpg statement caching).
    db_pooler: bool = False
    # Direct libpq DSN to PostgreSQL for what a transaction pooler can't carry: the worker's LISTEN
    # and the maintenance job's REPACK / VACUUM. Defaults to database_url without the +asyncpg driver.
    direct_database_url: str | None = None
    max_upload_bytes: int = 15 * 1024 * 1024

    # Dev-only sign-in: the caller names a seeded demo user in the X-Dev-User header.
    # None means "on unless OIDC is configured". Never enable it in a shared deployment.
    dev_login: bool | None = None

    # ---- OIDC (phase 3, ADR-16) ----------------------------------------------------
    oidc_issuer_url: str | None = Field(None, validation_alias=_env("OIDC_ISSUER_URL"))
    oidc_client_id: str | None = Field(None, validation_alias=_env("OIDC_CLIENT_ID"))
    oidc_client_secret: str | None = Field(None, validation_alias=_env("OIDC_CLIENT_SECRET"))
    oidc_scopes: str = "openid email profile"
    # Comma-separated email domains for which the provider's `email` claim counts as verified although it sends no
    # `email_verified` (ADR-30). Only for a provider where nobody but its administrator sets addresses.
    oidc_trusted_email_domains: str = ""
    # 32 random bytes, base64. Generate: python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
    session_encryption_key: str | None = Field(None, validation_alias=_env("SESSION_ENCRYPTION_KEY"))
    # Browser-facing addresses. Keep one host name for both: the session cookie is scoped by host, not port.
    public_api_url: str = "http://127.0.0.1:8000"
    ui_url: str = "http://127.0.0.1:8502"
    cookie_secure: bool = True
    session_idle_minutes: int = 120
    session_max_hours: int = 12

    # ---- background work (phase 4, ADR-17) -----------------------------------------------
    fx_url: str = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    worker_poll_seconds: float = 30.0
    job_lease_seconds: int = 300
    scheduler_timezone: str = "Europe/Berlin"

    # ---- roles (phase 5, ADR-18) ---------------------------------------------------------
    # Comma-separated emails or demo logins that get the Platform Admin role. Never set from the UI.
    platform_admins: str = ""

    @property
    def platform_admin_set(self) -> set[str]:
        return {p.strip().lower() for p in self.platform_admins.split(",") if p.strip()}

    @property
    def oidc_trusted_email_domain_set(self) -> frozenset[str]:
        return frozenset(d.strip().lower() for d in self.oidc_trusted_email_domains.split(",") if d.strip())

    @property
    def raw_database_url(self) -> str:
        """The same database as a plain libpq/asyncpg DSN (for LISTEN and autocommit maintenance)."""
        if self.direct_database_url:
            return self.direct_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)

    @property
    def oidc_enabled(self) -> bool:
        return bool(self.oidc_issuer_url)

    @property
    def dev_login_enabled(self) -> bool:
        return (not self.oidc_enabled) if self.dev_login is None else self.dev_login


@lru_cache
def get_settings() -> Settings:
    return Settings()


def today() -> date:
    """Reference date; LEARNTRACK_TODAY=YYYY-MM-DD pins it for demos and tests."""
    override = os.environ.get("LEARNTRACK_TODAY")
    return date.fromisoformat(override) if override else date.today()
