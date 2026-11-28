"""Application settings loaded from environment variables (and an optional .env file).

Invalid or missing critical settings stop the process at startup (fail fast)
instead of surfacing later as a broken request.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]

Environment = Literal["local", "test", "staging", "production"]

MIN_SECRET_LENGTH = 32


def normalize_database_url(url: str) -> str:
    """Accept the common postgres URL spellings and pin the psycopg 3 driver.

    Only PostgreSQL is supported: the schema relies on its types and extensions.
    """
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql://user:password@host:5432/dbname)")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    environment: Environment = "local"

    # Runtime connection, as the least-privileged application role (DML only).
    database_url: str
    # Schema owner, for Alembic and one-off maintenance commands. Never set for the web process.
    migration_database_url: str = ""
    cors_origins: str = ""

    # Admin authentication. Login is disabled until all three are set (fail closed).
    admin_username: str = ""
    admin_password_hash: str = ""  # bcrypt hash, see `python -m backend.hash_password`
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # Failed logins allowed per client IP within the window before 429.
    login_max_attempts: int = 5
    login_window_seconds: int = 300

    # Send Strict-Transport-Security; enable only when served over HTTPS.
    enable_hsts: bool = False

    _database_url = field_validator("database_url")(normalize_database_url)

    @field_validator("migration_database_url")
    @classmethod
    def _migration_url(cls, value: str) -> str:
        return normalize_database_url(value) if value else value

    @field_validator("jwt_secret")
    @classmethod
    def _secret_long_enough(cls, value: str) -> str:
        if value and len(value) < MIN_SECRET_LENGTH:
            raise ValueError(f"JWT_SECRET must be at least {MIN_SECRET_LENGTH} characters")
        return value

    @model_validator(mode="after")
    def _deployed_environments_are_strict(self) -> "Settings":
        if self.environment == "production" and not self.enable_hsts:
            raise ValueError("ENABLE_HSTS must be true in production (the site is served over HTTPS)")
        return self

    @property
    def is_deployed(self) -> bool:
        return self.environment in ("staging", "production")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def auth_configured(self) -> bool:
        return bool(self.admin_username and self.admin_password_hash and self.jwt_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
