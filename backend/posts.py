"""Saving posts: content rendering, revisions, slugs, tags and sources."""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import repository
from .content import ContentError, Rendered, render_document, render_html
from .media import resolver
from .models import Category, Media, MediaKind, Post, PostRevision, PostSource, SlugRedirect, Tag, User
from .permissions import Perm, has_permission
from .post_schemas import PostCreate, PostUpdate, SourceIn
from .utils import slugify

# Saves by the same person within this window update one revision (autosave).
REVISION_MERGE_WINDOW = dt.timedelta(minutes=10)


class PostError(ValueError):
    """Invalid input that only the database can check (unknown category, new tag...)."""


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def render(db: Session, content_json: dict[str, Any] | None, content_html: str | None) -> Rendered:
    try:
        if content_json is not None:
            return render_document(content_json, media=resolver(db))
        return render_html(content_html or "")
    except ContentError as exc:
        raise PostError(str(exc)) from None


def _cover(db: Session, media_id: uuid.UUID | None) -> Media | None:
    if media_id is None:
        return None
    media = db.get(Media, media_id)
    if media is None or media.kind != MediaKind.IMAGE:
        raise PostError("Kapak görseli medya kütüphanesinde bulunamadı.")
    return media


def _category(db: Session, slug: str | None) -> Category:
    category = db.scalar(select(Category).where(Category.slug == slug)) if slug else None
    if category is None:
        raise PostError("Geçerli bir kategori seç.")
    return category


def _tags(db: Session, names: list[str], user: User) -> list[Tag]:
    tags: list[Tag] = []
    for raw in names:
        name = " ".join(raw.split())
        if not name or any(t.name.casefold() == name.casefold() for t in tags):
            continue
        tag = db.scalar(select(Tag).where(Tag.name == name))
        if tag is None:
            if not has_permission(user.role, Perm.MANAGE_TAXONOMY):
                raise PostError(f"'{name}' diye bir etiket yok; yeni etiketi bir editör ekleyebilir.")
            tag = Tag(name=name, slug=unique_tag_slug(db, name))
            db.add(tag)
            db.flush()
        tags.append(tag)
    return tags


def unique_tag_slug(db: Session, name: str, exclude_id: int | None = None) -> str:
    base = slugify(name)[:50].strip("-") or "etiket"
    stmt = select(Tag.slug).where(Tag.slug.like(f"{base}%"))
    if exclude_id is not None:
        stmt = stmt.where(Tag.id != exclude_id)
    taken = set(db.scalars(stmt))
    slug, k = base, 2
    while slug in taken:
        slug, k = f"{base}-{k}", k + 1
    return slug


def _sources(items: list[SourceIn]) -> list[PostSource]:
    return [PostSource(position=i, citation=s.citation, url=s.url) for i, s in enumerate(items)]


def _apply_content(post: Post, rendered: Rendered, content_json: dict[str, Any] | None) -> None:
    post.content_json = content_json
    post.content_html = rendered.html
    post.content_text = rendered.text
    post.toc = rendered.toc
    post.reading_minutes = rendered.reading_minutes


def _record_revision(db: Session, post: Post, editor: User) -> None:
    """Keep the post's current text as a revision, merging rapid saves by the same person."""
    latest = db.scalar(
        select(PostRevision).where(PostRevision.post_id == post.id).order_by(PostRevision.id.desc()).limit(1)
    )
    if latest and latest.editor_id == editor.id and now() - latest.updated_at < REVISION_MERGE_WINDOW:
        revision = latest
    else:
        revision = PostRevision(post_id=post.id, editor_id=editor.id, created_at=now())
        db.add(revision)
    revision.title, revision.excerpt = post.title, post.excerpt
    revision.content_json, revision.content_html = post.content_json, post.content_html
    revision.updated_at = now()


def create(db: Session, payload: PostCreate, author: User) -> Post:
    rendered = render(db, payload.content_json, payload.content_html)
    post = Post(
        title=payload.title,
        slug=repository.unique_slug(db, payload.slug or payload.title),
        excerpt=payload.excerpt or "",
        author_id=author.id,
        category=_category(db, payload.category),
        tags=_tags(db, payload.tags or [], author),
        sources=_sources(payload.sources or []),
        status="draft",
        cover=_cover(db, payload.cover_media_id),
        cover_alt=payload.cover_alt or "",
        meta_title=payload.meta_title or "",
        meta_description=payload.meta_description or "",
        canonical_url=payload.canonical_url or "",
        noindex=bool(payload.noindex),
        allow_comments=True if payload.allow_comments is None else payload.allow_comments,
    )
    _apply_content(post, rendered, payload.content_json)
    db.add(post)
    db.flush()
    _record_revision(db, post, author)
    return post


_SIMPLE_FIELDS = (
    "title", "excerpt", "cover_alt", "meta_title", "meta_description",
    "canonical_url", "noindex", "allow_comments",
)  # fmt: skip
_TEXT_FIELDS = {"title", "excerpt", "content_json", "content_html"}


def update(db: Session, post: Post, payload: PostUpdate, editor: User) -> list[str]:
    """Apply a partial update. Returns the names of the changed fields."""
    sent = payload.model_fields_set - {"version", "minor"}
    for name in _SIMPLE_FIELDS:
        if name in sent and getattr(payload, name) is not None:
            setattr(post, name, getattr(payload, name))
    if sent & {"content_json", "content_html"}:
        _apply_content(post, render(db, payload.content_json, payload.content_html), payload.content_json)
    if "cover_media_id" in sent:  # null removes the cover
        post.cover = _cover(db, payload.cover_media_id)
        post.cover_image_url = ""
    if "category" in sent:
        post.category = _category(db, payload.category)
    if "tags" in sent:
        post.tags = _tags(db, payload.tags or [], editor)
    if "sources" in sent:
        post.sources = _sources(payload.sources or [])

    if "slug" in sent and payload.slug and payload.slug != post.slug:
        change_slug(db, post, repository.unique_slug(db, payload.slug, exclude_id=post.id))
    elif "title" in sent and post.published_at is None:
        # Until first published, the address follows the title; afterwards links must not break.
        new = repository.unique_slug(db, post.title, exclude_id=post.id)
        if new != post.slug:
            change_slug(db, post, new)

    if sent & _TEXT_FIELDS:
        _record_revision(db, post, editor)
        if post.published_at is not None and not payload.minor:
            post.content_updated_at = now()
    return sorted(sent)


def change_slug(db: Session, post: Post, new_slug: str) -> None:
    """Move a post to a new address. Once published, the old address keeps working (301)."""
    old = post.slug
    db.execute(delete(SlugRedirect).where(SlugRedirect.old_slug == new_slug))
    if post.published_at is not None and old != new_slug:
        db.add(SlugRedirect(old_slug=old, post_id=post.id, created_at=now()))
    post.slug = new_slug


def restore_revision(db: Session, post: Post, revision: PostRevision, editor: User) -> None:
    post.title, post.excerpt = revision.title, revision.excerpt
    if revision.content_json is not None:
        _apply_content(post, render(db, revision.content_json, None), revision.content_json)
    else:
        _apply_content(post, render_html(revision.content_html), None)
    # A restore is its own entry in the history, never merged into the previous one.
    db.add(
        PostRevision(
            post_id=post.id,
            editor_id=editor.id,
            title=post.title,
            excerpt=post.excerpt,
            content_json=post.content_json,
            content_html=post.content_html,
            created_at=now(),
            updated_at=now(),
        )
    )
    if post.published_at is not None:
        post.content_updated_at = now()
