from __future__ import annotations

import logging

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("cyberguardian.agents")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENTS_", env_file=".env", extra="ignore"
    )

    api_url: str = "http://api:8000"
    service_token: str = ""
    model_api_url: str = "http://model-api:8100"
    model_api_token: str = ""
    mode: str = "ai_studio"
    poll_seconds: int = 30
    request_timeout: float = 30.0

    @property
    def shared_token(self) -> str:
        return self.service_token or self.model_api_token
