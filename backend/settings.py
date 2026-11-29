from __future__ import annotations

import os
from datetime import date
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEARNTRACK_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://learntrack:learntrack@127.0.0.1:5432/learntrack"
    # Dev-only sign-in: the caller names a seeded demo user in the X-Dev-User header.
    # Real OIDC replaces this in phase 3; never enable it in a shared deployment.
    dev_login: bool = True
    max_upload_bytes: int = 15 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


def today() -> date:
    """Reference date; LEARNTRACK_TODAY=YYYY-MM-DD pins it for demos and tests."""
    override = os.environ.get("LEARNTRACK_TODAY")
    return date.fromisoformat(override) if override else date.today()
