from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(_ROOT_ENV) if _ROOT_ENV.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/beforecode"
    migration_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/beforecode"
    jwt_secret: str = "dev-only-jwt-secret-with-at-least-32-random-bytes"
    app_origin: str = "http://localhost:5173"
    nlp_url: str = "http://localhost:8001"
    similarity_threshold: float = 0.75
    allowed_email_domains: str = "astu.edu.et"
    rate_limit_enabled: bool = True
    max_body_bytes: int = 2 * 1024 * 1024  # 2 MB


settings = Settings()
