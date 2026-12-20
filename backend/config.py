"""Application settings loaded from environment variables and optional .env file."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    bot_token: str = Field(default="")
    bot_mode: Literal["polling", "webhook"] = Field(default="polling")
    webhook_secret: str = Field(default="")
    cron_secret: str = Field(default="")
    webapp_url: str = Field(default="")

    # Cloud SQLite (Turso / libSQL over Hrana HTTP v2) — used when set
    turso_database_url: str = Field(default="")
    turso_auth_token: str = Field(default="")

    db_path: Path = Field(default=ROOT_DIR / "data" / "lifemap.db")
    geo_data_dir: Path = Field(default=ROOT_DIR / "assets" / "geo")
    fonts_dir: Path = Field(default=ROOT_DIR / "assets" / "fonts")
    webapp_dist_dir: Path = Field(default=ROOT_DIR / "webapp" / "dist")

    dev_mode: bool = Field(default=False)
    photo_cache_max_mb: int = Field(default=64, ge=1, le=1024)
    photo_url_ttl_sec: int = Field(default=1800, ge=60, le=86400)
    memories_tick_sec: int = Field(default=900, ge=30, le=3600)
    init_data_max_age_sec: int = Field(default=86400, ge=60, le=604800)
    log_level: str = Field(default="INFO")

    @property
    def is_turso_enabled(self) -> bool:
        return bool(self.turso_database_url.strip())

    @property
    def effective_webapp_url(self) -> str | None:
        raw = self.webapp_url.strip().rstrip("/")
        if raw:
            return raw
        for env_key in (
            "VERCEL_PROJECT_PRODUCTION_URL",
            "VERCEL_URL",
            "RAILWAY_PUBLIC_DOMAIN",
        ):
            host = os.environ.get(env_key, "").strip().strip("/")
            if host:
                if host.startswith(("http://", "https://")):
                    return host
                return f"https://{host}"
        return None

    @property
    def has_https_webapp_url(self) -> bool:
        url = self.effective_webapp_url
        return bool(url and url.startswith("https://"))

    @property
    def resolved_bot_mode(self) -> Literal["disabled", "polling", "webhook"]:
        if not self.bot_token.strip():
            return "disabled"
        return self.bot_mode

    @property
    def photo_signing_secret(self) -> str:
        if self.bot_token.strip():
            return self.bot_token.strip()
        if self.webhook_secret.strip():
            return self.webhook_secret.strip()
        if self.cron_secret.strip():
            return self.cron_secret.strip()
        # Only reachable in DEV_MODE without secrets
        return "lifemap-dev-ephemeral-photo-secret"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
