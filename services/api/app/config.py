from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    local_password: str = ""
    admin_password: str = ""
    local_user_id: str = "local-user"
    service_token: str
    session_secret: str = ""
    session_ttl_seconds: int = 3600
    secret_encryption_key: str = ""

    auth_mode: str = "supabase"
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_aud: str = "authenticated"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    auto_ban_threshold: float = 0.9

    github_app_id: str = ""
    github_app_private_key_path: str = ""
    github_app_slug: str = ""
    dashboard_url: str = "http://localhost:5173"

    @property
    def allowed_origins(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
