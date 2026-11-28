"""One-off import of articles from the SQLite database used before PostgreSQL.

Article ids are kept, so old links such as `article.html?id=3` keep working.
Rows whose slug already exists in PostgreSQL are skipped, so the import can be
re-run safely. Imported articles are published, with their HTML sanitized.
"""

import datetime as dt
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .categories import FALLBACK_CATEGORY
from .content import render_html
from .models import Category, Post, PostStatus

COLUMNS = ("id", "slug", "title", "date", "summary", "content", "image_url", "category")
# Turkey has used UTC+3 all year since 2016; old dates become 09:00 local.
ISTANBUL = dt.timezone(dt.timedelta(hours=3))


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
    categories = {c.slug: c for c in db.scalars(select(Category))}
    existing = set(db.scalars(select(Post.slug)))
    taken_ids = set(db.scalars(select(Post.id)))
    imported = skipped = 0
    for row in rows:
        if row["slug"] in existing:
            skipped += 1
            continue
        category = categories.get(row.get("category") or "") or categories[FALLBACK_CATEGORY]
        rendered = render_html(row.get("content") or "")
        published = dt.datetime.combine(dt.date.fromisoformat(str(row["date"])[:10]), dt.time(9), tzinfo=ISTANBUL)
        image = row.get("image_url") or ""
        # Keep the old id unless a different post already uses it.
        keep_id = row["id"] if row["id"] not in taken_ids else None
        db.add(
            Post(
                id=keep_id,
                slug=row["slug"],
                title=row["title"],
                excerpt=row.get("summary") or "",
                category=category,
                status=PostStatus.PUBLISHED,
                content_html=rendered.html,
                content_text=rendered.text,
                toc=rendered.toc,
                reading_minutes=rendered.reading_minutes,
                # http:// images would be mixed content on an https site.
                cover_image_url=image if image.startswith(("https://", "/")) else "",
                published_at=published,
                content_updated_at=_parse_timestamp(row.get("updated_at")) if row.get("updated_at") else published,
                created_at=_parse_timestamp(row.get("created_at")),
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
            "SELECT setval(pg_get_serial_sequence('posts', 'id'), "
            "GREATEST((SELECT COALESCE(MAX(id), 0) FROM posts), 1), "
            "(SELECT COUNT(*) > 0 FROM posts))"
        )
    )
    db.commit()
    return ImportResult(imported=imported, skipped=skipped)
