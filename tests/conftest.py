"""Test fixtures. The suite runs against real PostgreSQL and Redis.

Locally `docker compose up -d db redis` provides both (database
`psikopedi_test`, Redis database 15); CI provides service containers. Override
with TEST_DATABASE_URL (application role), TEST_MIGRATION_DATABASE_URL (schema
owner) and TEST_REDIS_URL.

The schema is migrated once per session with Alembic. Each test starts from
empty tables (TRUNCATE) and an empty Redis database rather than a rolled-back
transaction, so tests see real commits and can exercise concurrent requests.
"""

import os
import time
from contextlib import ExitStack
from dataclasses import dataclass

import pyotp
import pytest
import redis
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.categories import insert_default_categories
from backend.config import Settings, normalize_database_url
from backend.crypto import SecretBox
from backend.database import Base, alembic_config
from backend.main import create_app
from backend.models import User
from backend.passwords import hash_password
from backend.permissions import Role, UserStatus
from backend.seed import seed_if_empty
from backend.totp import STEP

APP_URL = normalize_database_url(
    os.environ.get("TEST_DATABASE_URL", "postgresql://psikopedi_app:local-app-password@127.0.0.1:5432/psikopedi_test")
)
OWNER_URL = normalize_database_url(
    os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql://psikopedi_migrator:local-migrator-password@127.0.0.1:5432/psikopedi_test",
    )
)
REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")

SECRET_KEY = "test-secret-that-is-long-enough-for-hs256"

# Fields that let a post pass the publishing checklist (backend/checklist.py).
PUBLISHABLE = {
    "excerpt": "Bu yazı, yayın kontrol listesinden geçmek için yeterince uzun bir özet taşıyor.",
    "meta_description": "Arama motorları için kısa bir açıklama.",
    "content_html": "<h2>Giriş</h2><p>Yazının metni burada.</p>",
}


def publishable(**fields) -> dict:
    """A post payload that can be published; `fields` override the defaults."""
    base = dict(PUBLISHABLE)
    if "content_json" in fields:
        base.pop("content_html")
    return {**base, **fields}


BASE_URL = "https://testserver"
PASSWORD = "correct horse battery staple"


def make_settings(**overrides) -> Settings:
    values = {
        "environment": "test",
        "public_base_url": BASE_URL,
        "database_url": APP_URL,
        "migration_database_url": "",
        "redis_url": REDIS_URL,
        "secret_key": SECRET_KEY,
        "mail_backend": "memory",
        # Tests send many comments from one address; the limit tests set their own values.
        "comments_per_minute": 1000,
        "comments_per_day": 1000,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def migrate(revision: str = "head") -> None:
    cfg = alembic_config(OWNER_URL)
    if revision == "base":
        command.downgrade(cfg, "base")
    else:
        command.upgrade(cfg, revision)


@pytest.fixture(scope="session")
def owner_engine():
    engine = create_engine(OWNER_URL, connect_args={"connect_timeout": 5})
    try:
        engine.connect().close()
        redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2).ping()
    except (OperationalError, redis.RedisError) as exc:
        pytest.exit(f"Test services unreachable ({exc}). Start them with: docker compose up -d db redis", returncode=2)
    # Start from nothing, so the session also proves the migrations run on an empty database.
    migrate("base")
    migrate("head")
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(owner_engine):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        insert_default_categories(conn)  # reference data the migration adds
    redis.Redis.from_url(REDIS_URL).flushdb()
    return owner_engine


@pytest.fixture
def make_client(clean_db):
    """Factory for a running app: make_client(seed=True, **settings_overrides)."""
    with ExitStack() as stack:

        def factory(seed: bool = True, **overrides) -> TestClient:
            if seed:
                with Session(clean_db) as db:
                    seed_if_empty(db)
            app = create_app(make_settings(**overrides))
            return stack.enter_context(TestClient(app, base_url=BASE_URL))

        yield factory


@pytest.fixture
def settings():
    return make_settings()


@pytest.fixture
def client(make_client):
    return make_client()


# --- Team members ----------------------------------------------------------


@dataclass
class Member:
    id: int
    email: str
    username: str
    password: str
    totp_secret: str | None
    role: str


_last_counter: dict[str, int] = {}


def totp_code(secret: str) -> str:
    """A valid code the app has not seen yet (it refuses to accept a code twice)."""
    now = time.time()
    current = int(now // STEP)
    # The previous step's code expires when the current step ends; near that edge the
    # request could reach the server one step later and be refused, so skip it then.
    oldest = current - 1 if now % STEP < STEP - 5 else current
    counter = max(oldest, _last_counter.get(secret, -1) + 1)
    if counter > current + 1:
        raise RuntimeError("more than three codes for one secret in one 30-second window")
    _last_counter[secret] = counter
    return pyotp.TOTP(secret).generate_otp(counter)


@pytest.fixture
def make_member(clean_db):
    counter = iter(range(1, 1000))

    def factory(role: Role = Role.EDITOR, *, totp: bool = True, status: UserStatus = UserStatus.ACTIVE) -> Member:
        n = next(counter)
        secret = pyotp.random_base32() if totp else None
        with Session(clean_db) as db:
            user = User(
                email=f"{role}{n}@example.com",
                username=f"{role}-{n}",
                display_name=f"{role.title()} {n}",
                role=role,
                status=status,
                password_hash=None if status == UserStatus.INVITED else hash_password(PASSWORD),
                totp_secret_enc=SecretBox(SECRET_KEY).encrypt(secret) if secret else None,
            )
            db.add(user)
            db.commit()
            return Member(user.id, user.email, user.username, PASSWORD, secret, role)

    return factory


def sign_in(client: TestClient, member: Member, *, remember: bool = False) -> str:
    """Both login steps. Leaves the session cookie in the client and sets its CSRF header."""
    res = client.post(
        "/api/v1/auth/login", json={"email": member.email, "password": member.password, "remember": remember}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    if body["status"] == "mfa_required":
        assert member.totp_secret
        res = client.post(
            "/api/v1/auth/login/2fa", json={"ticket": body["ticket"], "code": totp_code(member.totp_secret)}
        )
        assert res.status_code == 200, res.text
        body = res.json()
    client.headers["X-CSRF-Token"] = body["csrf_token"]
    return body["csrf_token"]


@pytest.fixture
def editor(make_member):
    return make_member(Role.EDITOR)


@pytest.fixture
def admin(make_member):
    return make_member(Role.ADMIN)


@pytest.fixture
def auth_headers(client, editor):
    """Signs `client` in as an editor; returns the CSRF header for state-changing calls."""
    return {"X-CSRF-Token": sign_in(client, editor)}
