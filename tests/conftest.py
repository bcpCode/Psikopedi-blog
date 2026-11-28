"""Test fixtures. The suite runs against a real PostgreSQL database.

Locally `docker compose up -d db` provides one (database `psikopedi_test`);
CI provides a service container. Override with TEST_DATABASE_URL (the
application role) and TEST_MIGRATION_DATABASE_URL (the schema owner).

The schema is migrated once per session with Alembic. Each test starts from
empty tables (TRUNCATE) rather than a rolled-back transaction, so tests see
real commits and can exercise concurrent requests.
"""

import os
from contextlib import ExitStack

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.config import Settings, normalize_database_url
from backend.database import Base, alembic_config
from backend.main import create_app
from backend.security import hash_password
from backend.seed import seed_if_empty

APP_URL = normalize_database_url(
    os.environ.get("TEST_DATABASE_URL", "postgresql://psikopedi_app:local-app-password@127.0.0.1:5432/psikopedi_test")
)
OWNER_URL = normalize_database_url(
    os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql://psikopedi_migrator:local-migrator-password@127.0.0.1:5432/psikopedi_test",
    )
)

ADMIN_USER = "editor"
ADMIN_PASSWORD = "correct horse battery staple"
_PASSWORD_HASH = hash_password(ADMIN_PASSWORD)


def make_settings(**overrides) -> Settings:
    values = {
        "environment": "test",
        "database_url": APP_URL,
        "migration_database_url": "",
        "admin_username": ADMIN_USER,
        "admin_password_hash": _PASSWORD_HASH,
        "jwt_secret": "test-secret-that-is-long-enough-for-hs256",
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
    except OperationalError as exc:
        pytest.exit(f"Test database unreachable ({exc.orig}). Start it with: docker compose up -d db", returncode=2)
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
    return owner_engine


@pytest.fixture
def make_client(clean_db):
    """Factory for a running app: make_client(seed=True, **settings_overrides)."""
    with ExitStack() as stack:

        def factory(seed: bool = True, **overrides) -> TestClient:
            if seed:
                with Session(clean_db) as db:
                    seed_if_empty(db)
            return stack.enter_context(TestClient(create_app(make_settings(**overrides))))

        yield factory


@pytest.fixture
def settings():
    return make_settings()


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def auth_headers(client):
    res = client.post("/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
