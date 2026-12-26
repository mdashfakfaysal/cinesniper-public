"""Application configuration with strict safety bounds and Asia/Dhaka timezone."""
from __future__ import annotations

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CINESNIPER_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Provider & Timezone
    provider: Literal["live", "dry_run"] = "live"
    timezone: str = "Asia/Dhaka"

    # Server & Storage
    host: str = "127.0.0.1"
    port: int = 8420
    db_path: str = str(REPO_ROOT / "data" / "cinesniper.db")
    log_dir: str = str(REPO_ROOT / "logs")
    api_token: str = ""

    # Respectful Monitoring Limits
    poll_interval_seconds: int = Field(default=60, ge=15, le=3600)
    release_poll_interval_seconds: int = Field(default=20, ge=15, le=600)
    http_timeout_seconds: float = Field(default=12.0, ge=3.0, le=60.0)
    auto_start_monitor: bool = True

    # Booking Safety Defaults
    default_booking_mode: Literal["instant_alert", "assisted_booking", "auto_purchase"] = "assisted_booking"
    daily_spend_limit_bdt: int = Field(default=5000, ge=0, le=100000)
    max_tickets_per_booking: int = Field(default=6, ge=1, le=10)
    allow_live_purchases: bool = False  # Must remain False unless explicitly authorized

    # Optional Telegram Control Center
    telegram_bot_token: str = ""
    telegram_allowed_user_ids: str = ""

    # Desktop Notifications
    desktop_notifications: bool = True

    # Live Provider URLs (STAR Cineplex / Kichole — verified Dec 8, 2026)
    star_cineplex_web_base: str = "https://starcineplex.com"
    star_cineplex_api_base: str = "https://api.kichole.com"
    star_cineplex_org_id: str = "0ab00001-0000-0000-0000-000000000001"

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        ZoneInfo(v)
        return v

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def allowed_telegram_ids(self) -> set[int]:
        ids: set[int] = set()
        for part in self.telegram_allowed_user_ids.split(","):
            part = part.strip()
            if part.isdigit():
                ids.add(int(part))
        return ids

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else (REPO_ROOT / p)

    @property
    def resolved_log_dir(self) -> Path:
        p = Path(self.log_dir)
        return p if p.is_absolute() else (REPO_ROOT / p)


def load_settings() -> Settings:
    return Settings()
