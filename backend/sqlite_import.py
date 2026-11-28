"""One-off import of articles from the SQLite database used before PostgreSQL.

Article ids are kept, so old links such as `article.html?id=3` keep working.
Rows whose slug already exists in PostgreSQL are skipped, so the import can be
re-run safely.
"""

import datetime as dt
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .categories import CATEGORY_SLUGS, DEFAULT_CATEGORY
from .models import Article

COLUMNS = ("id", "slug", "title", "author", "date", "summary", "content", "image_url", "category")


@dataclass
class ImportResult:
    imported: int
    skipped: int


def _parse_timestamp(value: str | None) -> dt.datetime:
    if not value:
        return dt.datetime.now(dt.UTC)
    parsed = dt.datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


def _read_rows(path: Path) -> list[dict]:
    # Read-only URI, so a typo in the path cannot create an empty database file.
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        available = {r["name"] for r in con.execute("PRAGMA table_info(articles)")}
        if not available:
            raise ValueError(f"{path} has no articles table")
        wanted = [c for c in (*COLUMNS, "created_at", "updated_at") if c in available]
        return [dict(r) for r in con.execute(f"SELECT {', '.join(wanted)} FROM articles ORDER BY id")]  # noqa: S608
    finally:
        con.close()


def import_sqlite(db: Session, path: str | Path) -> ImportResult:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    rows = _read_rows(path)
    existing = set(db.scalars(select(Article.slug)))
    taken_ids = set(db.scalars(select(Article.id)))
    imported = skipped = 0
    for row in rows:
        if row["slug"] in existing:
            skipped += 1
            continue
        category = row.get("category") or DEFAULT_CATEGORY
        # Keep the old id unless a different article already uses it.
        keep_id = row["id"] if row["id"] not in taken_ids else None
        db.add(
            Article(
                id=keep_id,
                slug=row["slug"],
                title=row["title"],
                author=row.get("author") or "Psikopedi",
                date=dt.date.fromisoformat(str(row["date"])[:10]),
                summary=row.get("summary") or "",
                content=row.get("content") or "",
                image_url=row.get("image_url") or "",
                category=category if category in CATEGORY_SLUGS else DEFAULT_CATEGORY,
                created_at=_parse_timestamp(row.get("created_at")),
                updated_at=_parse_timestamp(row.get("updated_at")),
            )
        )
        existing.add(row["slug"])
        if keep_id is not None:
            taken_ids.add(keep_id)
        imported += 1
    db.flush()
    # Explicit ids bypass the identity sequence; move it past the highest id.
    # setval needs UPDATE on the sequence, so this runs as the migration role.
    db.execute(
        text(
            "SELECT setval(pg_get_serial_sequence('articles', 'id'), "
            "GREATEST((SELECT COALESCE(MAX(id), 0) FROM articles), 1), "
            "(SELECT COUNT(*) > 0 FROM articles))"
        )
    )
    db.commit()
    return ImportResult(imported=imported, skipped=skipped)
