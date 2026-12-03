from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "local"
    app_name: str = "infer"
    database_url: str = "postgresql://infer:infer_dev@localhost:5432/infer"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    whatsapp_verify_token: str = "dev-verify-token"
    whatsapp_app_secret: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_api_version: str = "v24.0"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
