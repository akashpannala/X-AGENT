from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENTS_", env_file=".env", extra="ignore"
    )

    api_url: str = "http://api:8000"
    service_token: str = ""
    model_api_url: str = "http://model-api:8100"
    poll_seconds: int = 30
    request_timeout: float = 30.0
