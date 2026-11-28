"""Application settings loaded from environment variables (and an optional .env file).

Invalid or missing critical settings stop the process at startup (fail fast)
instead of surfacing later as a broken request.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]

Environment = Literal["local", "test", "staging", "production"]
MailBackend = Literal["console", "memory", "smtp"]
BotCheck = Literal["off", "turnstile"]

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

    # Where the site is reached, without a trailing slash. Used for links in
    # e-mails and to check the Origin of state-changing requests.
    public_base_url: str = "http://localhost:8000"

    # Runtime connection, as the least-privileged application role (DML only).
    database_url: str
    # Schema owner, for Alembic and one-off maintenance commands. Never set for the web process.
    migration_database_url: str = ""
    # Rate limits and short-lived login state.
    redis_url: str

    # Signs CSRF tokens and derives the key that encrypts 2FA secrets at rest.
    # Rotating it signs everyone out and requires 2FA to be set up again.
    secret_key: str

    # Session cookie. `Secure` can only be switched off for local development.
    session_cookie_secure: bool = True
    session_hours: int = 12  # without "remember me"
    session_remember_days: int = 14

    # Failed attempts allowed within the window before 429.
    login_window_seconds: int = 900
    login_max_failures_per_ip: int = 20
    login_max_failures_per_account: int = 10

    # E-mail: "console" prints messages (local), "memory" keeps them (tests), "smtp" sends them.
    mail_backend: MailBackend = "console"
    mail_from: str = "Psikopedi <no-reply@localhost>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""

    # Send Strict-Transport-Security; enable only when served over HTTPS.
    enable_hsts: bool = False
    # Add `preload` to it. Only once every subdomain serves HTTPS: browsers then refuse
    # plain http for the whole domain, and leaving the preload list takes months.
    hsts_preload: bool = False
    # Host names that reach this site and are sent to PUBLIC_BASE_URL with a 301, besides
    # its www./bare twin, comma-separated (e.g. "psikopedi.net"). Any other Host gets 400
    # when deployed.
    redirect_hosts: str = ""

    # Readers' likes and comments (H7). Limits are per IP, counted in Redis only.
    likes_per_minute: int = 30
    likes_per_hour: int = 300
    comments_per_minute: int = 2
    comments_per_day: int = 20
    # A comment sent sooner than this after the page loaded is a bot filling the form.
    comment_min_seconds: int = 3
    # Bot check for comments: Cloudflare Turnstile in deployed environments.
    bot_check: BotCheck = "off"
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    # Where security problems are reported, for /.well-known/security.txt (RFC 9116):
    # an e-mail address or an https:// URL. Without it the file is not served.
    security_contact: str = ""

    # Processed uploads (a Docker volume in compose; see storage.py).
    media_root: Path = BASE_DIR / "media"
    uploads_per_hour: int = 60  # per team member

    _database_url = field_validator("database_url")(normalize_database_url)

    @field_validator("migration_database_url")
    @classmethod
    def _migration_url(cls, value: str) -> str:
        return normalize_database_url(value) if value else value

    @field_validator("redis_url")
    @classmethod
    def _redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must be a redis:// or rediss:// URL")
        return value

    @field_validator("secret_key")
    @classmethod
    def _secret_long_enough(cls, value: str) -> str:
        if len(value) < MIN_SECRET_LENGTH:
            raise ValueError(f"SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters")
        return value

    @field_validator("public_base_url")
    @classmethod
    def _base_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/"):
            raise ValueError("PUBLIC_BASE_URL must look like https://example.com (no path)")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _deployed_environments_are_strict(self) -> "Settings":
        if self.is_deployed:
            problems = []
            if not self.public_base_url.startswith("https://"):
                problems.append("PUBLIC_BASE_URL must use https")
            if not self.session_cookie_secure:
                problems.append("SESSION_COOKIE_SECURE must be true")
            if self.mail_backend != "smtp" or not self.smtp_host:
                problems.append("MAIL_BACKEND=smtp and SMTP_HOST are required")
            if "local" in self.secret_key:
                problems.append("SECRET_KEY must not be a local development value")
            if self.bot_check != "turnstile" or not (self.turnstile_site_key and self.turnstile_secret_key):
                problems.append("BOT_CHECK=turnstile with TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY is required")
            if self.environment == "production" and not self.enable_hsts:
                problems.append("ENABLE_HSTS must be true in production")
            if problems:
                raise ValueError(f"{self.environment}: " + "; ".join(problems))
        return self

    @property
    def is_deployed(self) -> bool:
        return self.environment in ("staging", "production")

    @property
    def redirect_host_list(self) -> tuple[str, ...]:
        return tuple(h.strip().lower() for h in self.redirect_hosts.split(",") if h.strip())

    @property
    def public_origin(self) -> str:
        return self.public_base_url

    @property
    def session_cookie_name(self) -> str:
        # The __Host- prefix makes browsers refuse the cookie unless it is Secure,
        # host-only and Path=/, so a subdomain can never set or overwrite it.
        return "__Host-psikopedi_session" if self.session_cookie_secure else "psikopedi_session"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
