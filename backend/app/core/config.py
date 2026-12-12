"""Application settings loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Runtime configuration; every secret must come from the environment."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Muse Hub"
    app_version: str = "1.1.11"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    jwt_secret: str = Field(min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=720, ge=1, le=10080)

    admin_username: str = Field(default="admin", min_length=1, max_length=64)
    admin_password: str = Field(min_length=8, max_length=128)

    db_path: str = "./data/muse.db"

    wb2api_base_url: str = "http://127.0.0.1:7863/v1"
    wb2api_api_key: str = ""
    wb2api_timeout_seconds: float = Field(default=60.0, ge=1, le=600)

    public_base_url: str = "http://127.0.0.1:8910"
    cors_origins: str = "*"

    context_window_messages: int = Field(default=20, ge=2, le=100)
    enable_hosted_runner: bool = True
    hosted_runner_interval_seconds: float = Field(default=2.0, ge=0.2, le=300)
    approval_pin: str = ""
    enable_muse_direct_runner: bool = True
    enable_scheduler: bool = True
    scheduler_interval_seconds: float = Field(default=2.0, ge=0.2, le=300)
    muse_direct_runner_interval_seconds: float = Field(default=0.5, ge=0.2, le=300)
    muse_direct_approval_interval_seconds: float = Field(default=8.0, ge=0.5, le=300)
    muse_default_proxy: str = ""
    static_dir: str = "../frontend/dist"
    novnc_dir: str = "/usr/share/novnc"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build and cache the process-wide settings instance."""
    return Settings()


settings = get_settings()
