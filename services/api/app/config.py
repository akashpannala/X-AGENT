from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    admin_password: str
    service_token: str
    session_secret: str
    session_ttl_seconds: int = 3600
    secret_encryption_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
