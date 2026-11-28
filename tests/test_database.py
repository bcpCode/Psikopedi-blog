"""The database layer: migrations, role privileges, settings, CLI and the SQLite import."""

import sqlite3

import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from backend import cli
from backend.config import Settings, get_settings
from backend.database import SchemaOutOfDate, alembic_config
from backend.main import create_app
from backend.models import Category, Post, PostStatus
from backend.seed import SAMPLE_ARTICLES, seed_if_empty
from backend.sqlite_import import import_sqlite

from .conftest import APP_URL, OWNER_URL, REDIS_URL, SECRET_KEY, make_settings, migrate

# --- Migrations ------------------------------------------------------------


def test_models_and_migrations_agree(owner_engine):
    # Fails when a model changes without a matching migration.
    command.check(alembic_config(OWNER_URL))


def test_app_refuses_to_start_on_an_outdated_schema(clean_db):
    migrate("base")
    try:
        with pytest.raises(SchemaOutOfDate, match="alembic upgrade head"):
            with TestClient(create_app(make_settings())):
                pass
    finally:
        migrate("head")
    with TestClient(create_app(make_settings())) as c:
        assert c.get("/api/articles").status_code == 200


# --- Least privilege -------------------------------------------------------


@pytest.fixture
def app_conn(clean_db):
    engine = create_engine(APP_URL)
    with engine.connect() as conn:
        yield conn
    engine.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE intruder (id int)",
        "DROP TABLE posts",
        "ALTER TABLE posts ADD COLUMN x int",
        "TRUNCATE posts",
        "CREATE OR REPLACE FUNCTION immutable_unaccent(text) RETURNS text LANGUAGE sql AS $$ SELECT $1 $$",
        "UPDATE alembic_version SET version_num = 'x'",
    ],
)
def test_app_role_cannot_change_the_schema(app_conn, statement):
    with pytest.raises(ProgrammingError, match="permission denied|must be owner"):
        app_conn.execute(text(statement))
    app_conn.rollback()


def test_app_role_can_read_and_write_rows(app_conn):
    app_conn.execute(
        text(
            "INSERT INTO posts (slug, title, category_id, created_at, updated_at) "
            "VALUES ('t', 'T', (SELECT min(id) FROM categories), now(), now())"
        )
    )
    assert app_conn.scalar(text("SELECT count(*) FROM posts")) == 1
    app_conn.rollback()


# --- Settings --------------------------------------------------------------


@pytest.mark.parametrize(
    "url,expected",
    [
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ],
)
def test_database_url_spellings_are_normalized(url, expected):
    assert make_settings(database_url=url).database_url == expected


DEPLOYED = {
    "public_base_url": "https://example.com",
    "mail_backend": "smtp",
    "smtp_host": "smtp.example.com",
    "bot_check": "turnstile",
    "turnstile_site_key": "site-key",
    "turnstile_secret_key": "secret-key",
}


def test_deployed_settings_accept_a_complete_configuration():
    assert make_settings(environment="production", enable_hsts=True, **DEPLOYED).is_deployed


@pytest.mark.parametrize(
    "overrides,message",
    [
        ({"database_url": "sqlite:///psikopedi.db"}, "PostgreSQL"),
        ({"secret_key": "too-short"}, "at least 32"),
        ({"redis_url": "http://127.0.0.1:6379"}, "REDIS_URL"),
        ({"public_base_url": "https://example.com/blog"}, "no path"),
        ({"environment": "production", **DEPLOYED, "enable_hsts": False}, "ENABLE_HSTS"),
        ({"environment": "staging", **DEPLOYED, "public_base_url": "http://example.com"}, "https"),
        ({"environment": "staging", **DEPLOYED, "session_cookie_secure": False}, "SESSION_COOKIE_SECURE"),
        ({"environment": "staging", **DEPLOYED, "mail_backend": "console"}, "MAIL_BACKEND"),
        (
            {"environment": "staging", **DEPLOYED, "secret_key": "local-development-secret-key-do-not-deploy"},
            "SECRET_KEY",
        ),
        ({"environment": "staging", **DEPLOYED, "bot_check": "off"}, "BOT_CHECK"),
        ({"environment": "staging", **DEPLOYED, "turnstile_secret_key": ""}, "TURNSTILE"),
        ({"environment": "nowhere"}, "environment"),
    ],
)
def test_invalid_settings_stop_startup(overrides, message):
    with pytest.raises(ValidationError, match=message):
        make_settings(**overrides)


# --- CLI -------------------------------------------------------------------


@pytest.fixture
def cli_env(monkeypatch, clean_db):
    def configure(environment="test"):
        # Only the variables below count, not the developer's .env file.
        monkeypatch.setitem(Settings.model_config, "env_file", None)
        monkeypatch.setenv("ENVIRONMENT", environment)
        monkeypatch.setenv("DATABASE_URL", APP_URL)
        monkeypatch.setenv("MIGRATION_DATABASE_URL", OWNER_URL)
        monkeypatch.setenv("REDIS_URL", REDIS_URL)
        monkeypatch.setenv("SECRET_KEY", SECRET_KEY)
        monkeypatch.setenv("ENABLE_HSTS", "true")
        for key, value in DEPLOYED.items():
            monkeypatch.setenv(key.upper(), value)
        get_settings.cache_clear()

    yield configure
    get_settings.cache_clear()


def _count(engine) -> int:
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(Post)) or 0


def test_seed_command(cli_env, clean_db, capsys):
    cli_env()
    assert cli.main(["seed"]) == 0
    assert _count(clean_db) == len(SAMPLE_ARTICLES)
    assert cli.main(["seed", "--if-empty"]) == 0  # nothing to do
    assert cli.main(["seed"]) == 1  # refuses to add duplicates
    assert _count(clean_db) == len(SAMPLE_ARTICLES)


def test_seed_refuses_in_production(cli_env, clean_db, capsys):
    cli_env("production")
    assert cli.main(["seed", "--if-empty"]) == 1
    assert "production" in capsys.readouterr().err
    assert _count(clean_db) == 0


# --- Import from the old SQLite database -----------------------------------


def _old_sqlite_db(path, rows):
    """An articles table as the pre-PostgreSQL app created it (no category column)."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE articles (id INTEGER PRIMARY KEY, slug VARCHAR(200) UNIQUE, title VARCHAR(200), "
        "author VARCHAR(100), date DATE, summary VARCHAR(500), content TEXT, image_url VARCHAR(500), "
        "created_at DATETIME, updated_at DATETIME)"
    )
    con.executemany(
        "INSERT INTO articles (id, slug, title, author, date, summary, content, image_url, created_at, updated_at) "
        "VALUES (?, ?, ?, 'Yazar', '2025-01-02', 'Özet', '<p>İçerik</p>', '', '2025-01-02 10:00:00', NULL)",
        rows,
    )
    con.commit()
    con.close()
    return path


def test_import_keeps_ids_and_skips_existing_slugs(tmp_path, clean_db):
    with Session(clean_db) as db:
        seed_if_empty(db)  # ids 1..8
    taken = SAMPLE_ARTICLES[0]["slug"]
    old = _old_sqlite_db(
        tmp_path / "old.db",
        [(1, taken, "Zaten var"), (3, "eski-yazi", "Eski Yazı"), (42, "kirk-iki", "Kırk İki")],
    )
    with Session(clean_db) as db:
        result = import_sqlite(db, old)
    assert (result.imported, result.skipped) == (2, 1)

    with Session(clean_db) as db:
        moved = db.scalar(select(Post).where(Post.slug == "eski-yazi"))
        kept = db.get(Post, 42)
        assert moved is not None and moved.id not in range(1, 9)  # id 3 was taken by a sample
        assert kept is not None and kept.slug == "kirk-iki" and kept.category.slug == "kisisel-gelisim"
        assert kept.status == PostStatus.PUBLISHED and kept.content_html == "<p>İçerik</p>"
        assert kept.created_at.tzinfo is not None

        # The identity sequence moved past the imported ids.
        db.add(Post(slug="yeni", title="Yeni", category=db.scalar(select(Category).limit(1))))
        db.commit()
        assert db.scalar(select(Post.id).where(Post.slug == "yeni")) > 42

    # Running it again changes nothing.
    with Session(clean_db) as db:
        assert import_sqlite(db, old).imported == 0


def test_import_command_needs_the_schema_owner(cli_env, tmp_path, monkeypatch):
    cli_env()
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "")
    get_settings.cache_clear()
    old = _old_sqlite_db(tmp_path / "old.db", [(1, "a", "A")])
    with pytest.raises(SystemExit, match="MIGRATION_DATABASE_URL"):
        cli.main(["import-sqlite", str(old)])


def test_import_rejects_missing_file(clean_db, tmp_path):
    with Session(clean_db) as db, pytest.raises(FileNotFoundError):
        import_sqlite(db, tmp_path / "nope.db")
    assert not (tmp_path / "nope.db").exists()
