"""SQLAlchemy engine, sessions and the schema version check."""

from collections.abc import AsyncIterator

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Request
from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import BASE_DIR

# Larger than FastAPI's default 40 worker threads, so a thread holding a session
# never waits for a connection (see routers/articles.py).
POOL_SIZE = 20
MAX_OVERFLOW = 30
STATEMENT_TIMEOUT_MS = 15_000

# Stable constraint names, so Alembic migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ALEMBIC_INI = BASE_DIR / "alembic.ini"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class SchemaOutOfDate(RuntimeError):
    pass


def make_engine(database_url: str) -> Engine:
    return create_engine(
        database_url,
        # Fail fast when the database is unreachable instead of hanging a request or startup,
        # and stop any query (or forgotten transaction) that would hold a worker for long.
        connect_args={
            "connect_timeout": 10,
            "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS} -c idle_in_transaction_session_timeout=60000",
        },
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_timeout=10,
        pool_pre_ping=True,
    )


def alembic_config(database_url: str | None = None) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BASE_DIR / "backend" / "migrations"))
    if database_url:
        cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def ensure_schema_is_current(engine: Engine) -> None:
    """Refuse to serve requests against a database that is not migrated to head.

    Migrations run as a separate deploy step (`alembic upgrade head`), never
    from the web process, so a forgotten step shows up here at startup.
    """
    expected = set(ScriptDirectory.from_config(alembic_config()).get_heads())
    with engine.connect() as conn:
        current = set(MigrationContext.configure(conn).get_current_heads())
    if current != expected:
        raise SchemaOutOfDate(
            f"Database schema is at {sorted(current) or 'nothing'}, expected {sorted(expected)}. "
            "Run `alembic upgrade head` first."
        )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def session_dependency(factory: sessionmaker[Session]):
    """Build a FastAPI dependency that yields one session per request.

    Async so that closing the session runs on the event loop instead of queueing
    for one of FastAPI's worker threads under load.
    """

    async def get_db() -> AsyncIterator[Session]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    return get_db


async def get_db(request: Request) -> AsyncIterator[Session]:
    """The request's database session (one per request, shared by all dependencies).

    Read endpoints wrap their queries in `with db.begin()`: ending the
    transaction returns the connection to the pool before the response is
    serialized, which for sync endpoints waits for a free worker thread.
    Holding the connection through that wait exhausted the pool under ~100
    concurrent requests and deadlocked until the pool timeout.
    """
    async for db in request.app.state.get_db():
        yield db
