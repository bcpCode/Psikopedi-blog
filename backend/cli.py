"""Management commands.

    python -m backend.cli seed [--if-empty]
    python -m backend.cli import-sqlite path/to/psikopedi.db

Commands that need other goals' tables (create-admin, revoke-sessions,
reindex-search) are added together with those tables.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import func, select

from .config import get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory
from .models import Article
from .seed import SAMPLE_ARTICLES, seed_if_empty
from .sqlite_import import import_sqlite


def _session(*, schema_owner: bool = False):
    settings = get_settings()
    url = settings.database_url
    if schema_owner:
        if not settings.migration_database_url:
            raise SystemExit("This command needs MIGRATION_DATABASE_URL (the schema owner role)")
        url = settings.migration_database_url
    engine = make_engine(url)
    ensure_schema_is_current(engine)
    return settings, make_session_factory(engine)()


def cmd_seed(args: argparse.Namespace) -> int:
    settings, db = _session()
    if settings.environment == "production":
        print("seed: refusing to add sample articles in production", file=sys.stderr)
        return 1
    with db:
        if not args.if_empty and db.scalar(select(func.count()).select_from(Article)):
            print("seed: the database already has articles; pass --if-empty to skip quietly", file=sys.stderr)
            return 1
        added = seed_if_empty(db)
    print(f"seed: added {added} sample articles" if added else "seed: database not empty, nothing to do")
    return 0


def cmd_import_sqlite(args: argparse.Namespace) -> int:
    _, db = _session(schema_owner=True)
    with db:
        result = import_sqlite(db, args.path)
    print(f"import-sqlite: imported {result.imported}, skipped {result.skipped} (slug already present)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed", help=f"add the {len(SAMPLE_ARTICLES)} sample articles (not in production)")
    seed.add_argument("--if-empty", action="store_true", help="do nothing if any article exists")
    seed.set_defaults(func=cmd_seed)

    imp = sub.add_parser("import-sqlite", help="copy articles from the old SQLite database")
    imp.add_argument("path", help="path to the old psikopedi.db file")
    imp.set_defaults(func=cmd_import_sqlite)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
