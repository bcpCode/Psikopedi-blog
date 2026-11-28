"""Management commands.

python -m backend.cli create-admin --email ada@example.com --name "Ada Yılmaz"
python -m backend.cli revoke-sessions --email ada@example.com   (or --all)
python -m backend.cli seed [--if-empty]
python -m backend.cli import-sqlite path/to/psikopedi.db
"""

import argparse
import getpass
import sys
from collections.abc import Sequence

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select, update

from . import default_pages
from .config import get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory
from .models import Post, User, UserSession
from .passwords import PasswordPolicyError, check_policy, hash_password
from .permissions import Role, UserStatus
from .seed import SAMPLE_ARTICLES, seed_if_empty
from .sessions import now
from .sqlite_import import import_sqlite
from .utils import slugify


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
        if not args.if_empty and db.scalar(select(func.count()).select_from(Post)):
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


def cmd_rerender(args: argparse.Namespace) -> int:
    """Render every post and page again from its stored source, e.g. after a sanitizer change."""
    from .content import render_document, render_html
    from .media import resolver
    from .models import Page

    _, db = _session()
    with db:
        find = resolver(db)
        count = 0
        for item in [*db.scalars(select(Post)), *db.scalars(select(Page))]:
            source = item.content_json
            rendered = render_document(source, media=find) if source is not None else render_html(item.content_html)
            item.content_html = rendered.html
            if isinstance(item, Post):
                item.content_text, item.toc, item.reading_minutes = (
                    rendered.text,
                    rendered.toc,
                    rendered.reading_minutes,
                )
            count += 1
        db.commit()
    print(f"rerender: rendered {count} posts and pages")
    return 0


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Parola: ")
    if first != getpass.getpass("Parola (tekrar): "):
        raise SystemExit("create-admin: parolalar eşleşmiyor")
    return first


def cmd_create_admin(args: argparse.Namespace) -> int:
    """The first account. It signs in with its password and must set up 2FA right away."""
    try:
        email = validate_email(args.email, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        print(f"create-admin: {exc}", file=sys.stderr)
        return 1
    username = args.username or slugify(email.split("@")[0])[:30].strip("-")
    password = _read_password(args.password_stdin)
    try:
        check_policy(password, email=email, username=username)
    except PasswordPolicyError as exc:
        print(f"create-admin: {exc}", file=sys.stderr)
        return 1
    _, db = _session()
    with db:
        if db.scalar(select(User.id).where((User.email == email) | (User.username == username))):
            print("create-admin: this e-mail or username already has an account", file=sys.stderr)
            return 1
        db.add(
            User(
                email=email,
                username=username,
                display_name=args.name,
                role=Role.ADMIN,
                status=UserStatus.ACTIVE,
                password_hash=hash_password(password),
                password_changed_at=now(),
            )
        )
        db.commit()
    print(f"create-admin: created {email}; sign in and set up two-factor authentication")
    return 0


def cmd_revoke_sessions(args: argparse.Namespace) -> int:
    _, db = _session()
    with db:
        stmt = update(UserSession).where(UserSession.revoked_at.is_(None))
        if not args.all:
            user_id = db.scalar(select(User.id).where(User.email == args.email))
            if user_id is None:
                print("revoke-sessions: no such account", file=sys.stderr)
                return 1
            stmt = stmt.where(UserSession.user_id == user_id)
        count = db.execute(stmt.values(revoked_at=now())).rowcount
        db.commit()
    print(f"revoke-sessions: ended {count} sessions")
    return 0


def cmd_add_default_pages(args: argparse.Namespace) -> int:
    """Privacy, comment rules and security policy drafts, for the team to review in the panel."""
    _, db = _session()
    with db:
        created = default_pages.add_missing(db)
        db.commit()
    print(f"add-default-pages: created {', '.join(created) if created else 'nothing (all exist)'}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    admin = sub.add_parser("create-admin", help="create an admin account (asks for the password)")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True, help="display name")
    admin.add_argument("--username", help="defaults to the part of the e-mail before @")
    admin.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    admin.set_defaults(func=cmd_create_admin)

    revoke = sub.add_parser("revoke-sessions", help="sign out one account, or everyone")
    who = revoke.add_mutually_exclusive_group(required=True)
    who.add_argument("--email")
    who.add_argument("--all", action="store_true")
    revoke.set_defaults(func=cmd_revoke_sessions)

    seed = sub.add_parser("seed", help=f"add the {len(SAMPLE_ARTICLES)} sample articles (not in production)")
    seed.add_argument("--if-empty", action="store_true", help="do nothing if any article exists")
    seed.set_defaults(func=cmd_seed)

    rer = sub.add_parser("rerender", help="render all posts and pages again (refreshes search text too)")
    rer.set_defaults(func=cmd_rerender)

    pages = sub.add_parser("add-default-pages", help="create the privacy, comment rules and security pages if missing")
    pages.set_defaults(func=cmd_add_default_pages)

    imp = sub.add_parser("import-sqlite", help="copy articles from the old SQLite database")
    imp.add_argument("path", help="path to the old psikopedi.db file")
    imp.set_defaults(func=cmd_import_sqlite)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
