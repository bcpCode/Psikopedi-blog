"""Alembic environment: connects with the migration role and diffs against the ORM models."""

from alembic import context
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, pool

from backend import models  # noqa: F401  (registers the tables on Base.metadata)
from backend.config import BASE_DIR, normalize_database_url
from backend.database import Base


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    migration_database_url: str = ""
    database_url: str = ""


def database_url() -> str:
    # An explicit URL (tests, scripts) wins over the environment.
    url = context.config.get_main_option("sqlalchemy.url")
    if not url:
        env = MigrationSettings()
        url = env.migration_database_url or env.database_url
    if not url:
        raise SystemExit("Set MIGRATION_DATABASE_URL (or DATABASE_URL) to run migrations")
    return normalize_database_url(url)


# Default privileges give the application role write access to every new table,
# alembic_version included. Only the schema owner may record the schema version;
# other roles keep SELECT so the app can check it at startup. (%% is the
# driver-level escape for a literal %.)
LOCK_VERSION_TABLE = """
DO $$
DECLARE grantee text;
BEGIN
    FOR grantee IN
        SELECT DISTINCT g.grantee FROM information_schema.role_table_grants g
        WHERE g.table_schema = current_schema() AND g.table_name = 'alembic_version'
          AND g.grantee <> current_user AND g.privilege_type <> 'SELECT'
    LOOP
        EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alembic_version FROM %%I', grantee);
    END LOOP;
END $$;
"""


def run_migrations_offline() -> None:
    context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool, connect_args={"connect_timeout": 10})
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_server_default=True)
        with context.begin_transaction():
            context.run_migrations()
            connection.exec_driver_sql(LOCK_VERSION_TABLE)
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
