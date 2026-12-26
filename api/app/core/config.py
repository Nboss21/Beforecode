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
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@beforecode.local"
    smtp_starttls: bool = True
    cookie_secure: bool = True
    rate_limit_enabled: bool = True
    max_body_bytes: int = 2 * 1024 * 1024  # 2 MB


settings = Settings()
