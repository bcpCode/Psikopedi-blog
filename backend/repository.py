"""Data access for articles, kept separate from the HTTP layer."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import Article, User
from .permissions import Perm, has_permission
from .utils import slugify

# Largest value of a PostgreSQL `integer` column; bigger ids cannot exist and
# would make the query itself fail.
MAX_ID = 2**31 - 1
SLUG_MAX = 200
_SLUG_SUFFIX_ROOM = 10  # "-" plus up to nine digits


def list_articles(
    db: Session, q: str | None, limit: int, offset: int, category: str | None = None
) -> tuple[list[Article], int]:
    stmt = select(Article)
    if category:
        stmt = stmt.where(Article.category == category)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            or_(Article.title.ilike(pattern), Article.summary.ilike(pattern), Article.content.ilike(pattern))
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Article.date.desc(), Article.id.desc()).limit(limit).offset(offset)).all()
    return list(rows), total


def category_counts(db: Session) -> dict[str, int]:
    rows = db.execute(select(Article.category, func.count()).group_by(Article.category))
    return {slug: count for slug, count in rows}


def get_by_id_or_slug(db: Session, id_or_slug: str) -> Article | None:
    if id_or_slug.isdigit() and int(id_or_slug) <= MAX_ID:
        article = db.get(Article, int(id_or_slug))
        if article:
            return article
    return db.scalar(select(Article).where(Article.slug == id_or_slug))


def unique_slug(db: Session, wanted: str, exclude_id: int | None = None) -> str:
    """Return `wanted` (slugified), suffixed with -2, -3, ... if already taken."""
    base = slugify(wanted)[: SLUG_MAX - _SLUG_SUFFIX_ROOM].rstrip("-")
    stmt = select(Article.slug).where(or_(Article.slug == base, Article.slug.like(f"{base}-%")))
    if exclude_id is not None:
        stmt = stmt.where(Article.id != exclude_id)
    taken = set(db.scalars(stmt))
    slug, k = base, 2
    while slug in taken:
        slug = f"{base}-{k}"
        k += 1
    return slug


def editable_article(db: Session, article_id: int, user: User) -> Article | None:
    """The article if `user` may edit it: any article for editors, only their own for authors."""
    stmt = select(Article).where(Article.id == article_id).with_for_update()
    if not has_permission(user.role, Perm.WRITE_ANY_ARTICLE):
        stmt = stmt.where(Article.author_id == user.id)
    return db.scalar(stmt)
