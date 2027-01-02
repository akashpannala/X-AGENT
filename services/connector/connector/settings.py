from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CG_", env_file=".env", extra="ignore"
    )

    api_url: str = "http://api:8000"
    service_token: str = ""
    github_app_webhook_secret: str = ""

    model_api_url: str = "http://model-api:8100"
    model_api_timeout: float = 90.0
    threshold: float = 0.6382153459988354
    status_context: str = "cyberguardian/gate"

    poll_seconds: int = 1800
    tick_seconds: int = 60
    http_host: str = "0.0.0.0"
    http_port: int = 9000
    api_timeout: float = 30.0
    git_timeout: int = 300
    work_dir: str = "/var/lib/cyberguardian/repos"
    quality: bool = True
    ruff_timeout: int = 120
