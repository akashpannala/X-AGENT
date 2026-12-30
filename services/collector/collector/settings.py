from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="COLLECTOR_", env_file=".env", extra="ignore"
    )

    api_url: str = "http://api:8000"
    service_token: str = ""
    secret_encryption_key: str = ""
    session_secret: str = ""
    api_timeout: float = 30.0

    vercel_api_url: str = "https://api.vercel.com"
    vercel_mode: str = "stream"
    vercel_timeout: float = 30.0
    stream_seconds: int = 30
    history_lookback_seconds: int = 300
    max_lines: int = 5000
    max_events_per_post: int = Field(default=1000, ge=1, le=1000)
    max_ip_blocks: int = 40

    tick_seconds: int = 60

    @property
    def shared_secret(self) -> str:
        return self.secret_encryption_key or self.session_secret
