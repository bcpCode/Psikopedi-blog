"""Queries. The rule for what readers may see lives here, in `published()`, and nowhere else."""

import datetime as dt
from typing import Any

from sqlalchemy import Integer, Select, String, and_, func, or_, select, tuple_
from sqlalchemy.orm import Session

from .models import Category, Post, PostStatus, SlugRedirect, Tag, User, post_tags
from .permissions import Perm, has_permission
from .utils import slugify

# Largest value of a PostgreSQL `integer` column; bigger ids cannot exist and
# would make the query itself fail.
MAX_ID = 2**31 - 1
SLUG_MAX = 200
_SLUG_SUFFIX_ROOM = 10  # "-" plus up to nine digits
# How close a title must be to a misspelled query (pg_trgm word similarity, 0..1).
FUZZY_THRESHOLD = 0.5


def is_public():
    """SQL condition for a post readers may see: published and not in the trash.

    Every public query (lists, search, single posts, counts, feeds, sitemap)
    goes through this, so a draft cannot leak through one forgotten filter.
    """
    return and_(Post.status == PostStatus.PUBLISHED, Post.deleted_at.is_(None), Post.published_at <= func.now())


def published() -> Select[Any]:
    return select(Post).where(is_public())


def _search_condition(q: str):
    query = func.search_query(q)
    fuzzy = func.word_similarity(
        func.immutable_unaccent(func.lower(q)), func.immutable_unaccent(func.lower(Post.title))
    )
    return or_(Post.search_vector.op("@@")(query), fuzzy >= FUZZY_THRESHOLD), query


def list_public(
    db: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    tag: str | None = None,
    author: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Post], int]:
    stmt = published()
    order: list[Any] = [Post.published_at.desc(), Post.id.desc()]
    if category:
        stmt = stmt.join(Post.category).where(Category.slug == category)
    if tag:
        stmt = stmt.where(Post.id.in_(select(post_tags.c.post_id).join(Tag).where(Tag.slug == tag)))
    if author:
        stmt = stmt.where(Post.author_id.in_(select(User.id).where(User.username == author)))
    if q:
        condition, query = _search_condition(q)
        stmt = stmt.where(condition)
        order = [func.ts_rank(Post.search_vector, query).desc(), *order]
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).unique().all()
    return list(rows), total


def featured(db: Session) -> list[Post]:
    stmt = published().where(Post.is_featured).order_by(Post.featured_rank.asc().nulls_last(), Post.published_at.desc())
    return list(db.scalars(stmt).unique())


def public_post(db: Session, id_or_slug: str) -> tuple[Post | None, str | None]:
    """A visible post by slug, or by numeric id (old `?id=3` links).

    Returns (post, None), or (None, new_slug) when the slug is an old address
    of a post that moved, or (None, None).
    """
    post = db.scalar(published().where(Post.slug == id_or_slug))
    if post is None and id_or_slug.isdigit() and int(id_or_slug) <= MAX_ID:
        post = db.scalar(published().where(Post.id == int(id_or_slug)))
    if post is not None:
        return post, None
    moved = db.scalar(
        select(Post.slug)
        .join(SlugRedirect, SlugRedirect.post_id == Post.id)
        .where(SlugRedirect.old_slug == id_or_slug, is_public())
    )
    return None, moved


def related(db: Session, post: Post, limit: int = 3) -> list[Post]:
    stmt = published().where(Post.category_id == post.category_id, Post.id != post.id)
    return list(db.scalars(stmt.order_by(Post.published_at.desc()).limit(limit)).unique())


def link_suggestions(db: Session, post: Post, limit: int = 6) -> list[Post]:
    """Published posts worth linking from `post`: most shared tags first, then the same category."""
    tag_ids = [t.id for t in post.tags]
    shared = (
        select(func.count())
        .select_from(post_tags)
        .where(post_tags.c.post_id == Post.id, post_tags.c.tag_id.in_(tag_ids or [0]))
        .scalar_subquery()
    )
    same_category = (Post.category_id == post.category_id).cast(Integer)
    stmt = (
        published()
        .where(Post.id != post.id)
        .order_by(shared.desc(), same_category.desc(), Post.published_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).unique())


def category_counts(db: Session) -> dict[int, int]:
    rows = db.execute(select(Post.category_id, func.count()).where(is_public()).group_by(Post.category_id))
    return {category_id: count for category_id, count in rows}


def tag_counts(db: Session) -> list[tuple[Tag, int]]:
    rows = db.execute(
        select(Tag, func.count(Post.id))
        .join(post_tags, post_tags.c.tag_id == Tag.id)
        .join(Post, Post.id == post_tags.c.post_id)
        .where(is_public())
        .group_by(Tag.id)
        .order_by(func.count(Post.id).desc(), Tag.name)
    )
    return [(tag, count) for tag, count in rows]


# --- For the public site ---------------------------------------------------

# Private-use characters mark matches in search snippets; the text around
# them is escaped before they become <mark> tags (site.highlight).
MARK_START, MARK_END = "\ue000", "\ue001"
_HEADLINE_OPTIONS = (
    f'MaxFragments=2, MaxWords=22, MinWords=10, FragmentDelimiter=" … ", StartSel={MARK_START}, StopSel={MARK_END}'
)


def _highlight_query(q: str):
    # Like search_query() but without unaccent: snippets come from the original
    # text, so words typed with Turkish letters are marked in it.
    plain = func.cast(func.plainto_tsquery("turkish", q), String)
    return func.to_tsquery("turkish", func.regexp_replace(plain, "'([^']+)'", r"'\1':*", "g"))


def search_snippets(db: Session, q: str, post_ids: list[int]) -> dict[int, str]:
    """Matching passages of each post's text, with matches between MARK_START and MARK_END."""
    if not post_ids:
        return {}
    headline = func.ts_headline("turkish", Post.content_text, _highlight_query(q), _HEADLINE_OPTIONS)
    rows = db.execute(select(Post.id, headline).where(Post.id.in_(post_ids)))
    return {post_id: text for post_id, text in rows if MARK_START in text}


def adjacent(db: Session, post: Post) -> tuple[Post | None, Post | None]:
    """The previous (older) and next (newer) published posts."""
    key = (Post.published_at, Post.id)
    here = (post.published_at, post.id)
    older = db.scalar(
        published().where(tuple_(*key) < tuple_(*here)).order_by(Post.published_at.desc(), Post.id.desc()).limit(1)
    )
    newer = db.scalar(
        published().where(tuple_(*key) > tuple_(*here)).order_by(Post.published_at.asc(), Post.id.asc()).limit(1)
    )
    return older, newer


def archive(db: Session) -> list[tuple[dt.datetime, str, str]]:
    """(published_at, slug, title) of every published post, newest first."""
    rows = db.execute(
        select(Post.published_at, Post.slug, Post.title).where(is_public()).order_by(Post.published_at.desc())
    )
    return [(published_at, slug, title) for published_at, slug, title in rows if published_at is not None]


def most_liked(db: Session, limit: int = 5) -> list[Post]:
    stmt = published().where(Post.like_count > 0).order_by(Post.like_count.desc(), Post.published_at.desc())
    return list(db.scalars(stmt.limit(limit)).unique())


def random_slug(db: Session) -> str | None:
    return db.scalar(select(Post.slug).where(is_public()).order_by(func.random()).limit(1))


def public_author(db: Session, username: str) -> User | None:
    """A team member, but only one with something published: the rest of the team stays private."""
    return db.scalar(
        select(User).where(
            User.username == username, select(Post.id).where(Post.author_id == User.id, is_public()).exists()
        )
    )


# --- For the panel ---------------------------------------------------------


def editable_post(db: Session, post_id: int, user: User, *, include_deleted: bool = False) -> Post | None:
    """The post if `user` may work on it: any post for editors, only their own for authors.

    Ownership is part of the query, so a post the user may not touch looks
    exactly like one that does not exist.
    """
    stmt = select(Post).where(Post.id == post_id).with_for_update(of=Post)
    if not include_deleted:
        stmt = stmt.where(Post.deleted_at.is_(None))
    if not has_permission(user.role, Perm.WRITE_ANY_ARTICLE):
        stmt = stmt.where(Post.author_id == user.id)
    return db.scalar(stmt)


def unique_slug(db: Session, wanted: str, exclude_id: int | None = None) -> str:
    """`wanted` as a slug, suffixed -2, -3, ... if a post or another post's old address has it."""
    base = slugify(wanted)[: SLUG_MAX - _SLUG_SUFFIX_ROOM].rstrip("-")
    like = or_(Post.slug == base, Post.slug.like(f"{base}-%"))
    posts = select(Post.slug).where(like)
    redirects = select(SlugRedirect.old_slug).where(
        or_(SlugRedirect.old_slug == base, SlugRedirect.old_slug.like(f"{base}-%"))
    )
    if exclude_id is not None:
        posts = posts.where(Post.id != exclude_id)
        redirects = redirects.where(SlugRedirect.post_id != exclude_id)
    taken = set(db.scalars(posts)) | set(db.scalars(redirects))
    slug, k = base, 2
    while slug in taken:
        slug = f"{base}-{k}"
        k += 1
    return slug
