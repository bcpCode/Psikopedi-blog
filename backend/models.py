"""ORM models. Every change here needs an Alembic migration (`alembic check` enforces it)."""

import datetime as dt
import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .permissions import Role, UserStatus


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(str(v)) for v in values)})"


class User(Base):
    """A member of the site team. Readers have no accounts."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("role", Role), name="role"),
        CheckConstraint(_in("status", UserStatus), name="status"),
        CheckConstraint("status = 'invited' OR password_hash IS NOT NULL", name="password_unless_invited"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    username: Mapped[str] = mapped_column(CITEXT, unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    password_changed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # 2FA secrets are encrypted with a key derived from SECRET_KEY (see crypto.py).
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_pending_enc: Mapped[str | None] = mapped_column(Text)  # set up but not yet confirmed
    totp_last_counter: Mapped[int | None] = mapped_column(BigInteger)  # blocks reuse of a code
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # use_alter: users and media point at each other, so this key is added after both tables exist.
    avatar_media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media.id", ondelete="SET NULL", use_alter=True, name="fk_users_avatar_media_id_media")
    )

    # Shown on the public author page (H8); edited by the member in the panel.
    bio: Mapped[str] = mapped_column(String(300), server_default="")
    website: Mapped[str] = mapped_column(String(300), server_default="")  # https only

    # selectin, not joined: users are often locked (FOR UPDATE), which an outer join would forbid.
    avatar: Mapped["Media | None"] = relationship(foreign_keys=[avatar_media_id], lazy="selectin")

    @property
    def totp_enabled(self) -> bool:
        return self.totp_secret_enc is not None


class UserSession(Base):
    """A signed-in browser. Only a hash of the cookie value is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # False until the second factor is given (or set up, for a new account).
    mfa_verified: Mapped[bool] = mapped_column(Boolean, server_default=false())
    remember: Mapped[bool] = mapped_column(Boolean, server_default=false())
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class EmailToken(Base):
    """Single-use link sent by e-mail: an invitation or a password reset."""

    __tablename__ = "email_tokens"
    __table_args__ = (CheckConstraint("purpose IN ('invite', 'reset')", name="purpose"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class RecoveryCode(Base):
    """One-time 2FA recovery code, stored hashed."""

    __tablename__ = "recovery_codes"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Append-only record of security-relevant team actions.

    The application role may insert and read rows but not change or delete them
    (enforced with grants in the migration).
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class PostStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    ARCHIVED = "archived"


# Illustrations drawn for the site (frontend/illustrations.js). A category picks one.
ILLUSTRATIONS = ("kaygi-ve-stres", "kisisel-gelisim", "iliskiler", "uyku-ve-beden", "farkindalik")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name="color"),
        CheckConstraint(_in("illustration", ILLUSTRATIONS), name="illustration"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300), server_default="")
    color: Mapped[str] = mapped_column(String(7))
    illustration: Mapped[str] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0")
    meta_title: Mapped[str] = mapped_column(String(70), server_default="")
    meta_description: Mapped[str] = mapped_column(String(160), server_default="")


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(CITEXT, unique=True)


post_tags = Table(
    "post_tags",
    Base.metadata,
    Column("post_id", ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True),
)

# Weighted Turkish full-text vector: title (A) > excerpt (B) > body (C).
# immutable_unaccent is defined in migration 0003: unaccent itself is not
# IMMUTABLE, which generated columns require.
SEARCH_VECTOR = (
    "setweight(to_tsvector('turkish'::regconfig, immutable_unaccent(title)), 'A') || "
    "setweight(to_tsvector('turkish'::regconfig, immutable_unaccent(excerpt)), 'B') || "
    "setweight(to_tsvector('turkish'::regconfig, immutable_unaccent(content_text)), 'C')"
)


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (
        CheckConstraint(_in("status", PostStatus), name="status"),
        CheckConstraint("status <> 'scheduled' OR scheduled_at IS NOT NULL", name="scheduled_has_time"),
        CheckConstraint("status <> 'published' OR published_at IS NOT NULL", name="published_has_time"),
        CheckConstraint("featured_rank IS NULL OR is_featured", name="rank_only_when_featured"),
        Index("ix_posts_search_vector", "search_vector", postgresql_using="gin"),
        # The public listing: published, not deleted, newest first.
        Index(
            "ix_posts_public",
            text("published_at DESC"),
            postgresql_where=text("status = 'published' AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(String(500), server_default="")
    # The editor's document; NULL for content that arrived as HTML.
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    content_html: Mapped[str] = mapped_column(Text, server_default="")  # sanitized
    content_text: Mapped[str] = mapped_column(Text, server_default="")  # for search and reading time
    toc: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    reading_minutes: Mapped[int] = mapped_column(Integer, server_default="1")
    status: Mapped[str] = mapped_column(String(16), server_default="draft", index=True)
    # The team member who owns the post; authors may only edit their own.
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    # Until media uploads arrive (H4): an https URL or a site path; empty means the category's illustration.
    # The cover from the media library; empty means the category's illustration.
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media.id", ondelete="RESTRICT"), index=True)
    # Before the media library (H3) a cover was a URL; kept for posts that still have one.
    cover_image_url: Mapped[str] = mapped_column(String(500), server_default="")
    # Alt text for this post's cover; empty means the image's own alt text.
    cover_alt: Mapped[str] = mapped_column(String(300), server_default="")
    is_featured: Mapped[bool] = mapped_column(Boolean, server_default=false())
    featured_rank: Mapped[int | None] = mapped_column(Integer)
    allow_comments: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # Kept in step with post_likes and approved comments in the same transaction (likes.py, comments.py).
    like_count: Mapped[int] = mapped_column(Integer, server_default="0")
    comment_count: Mapped[int] = mapped_column(Integer, server_default="0")
    meta_title: Mapped[str] = mapped_column(String(70), server_default="")
    meta_description: Mapped[str] = mapped_column(String(160), server_default="")
    canonical_url: Mapped[str] = mapped_column(String(500), server_default="")
    noindex: Mapped[bool] = mapped_column(Boolean, server_default=false())
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Last change to what readers see; "minor" edits (typos) leave it alone.
    content_updated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Optimistic locking: an edit based on an older version is refused (409).
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, Computed(SEARCH_VECTOR, persisted=True))

    __mapper_args__ = {"version_id_col": version}

    author: Mapped[User | None] = relationship(lazy="joined")
    cover: Mapped["Media | None"] = relationship(lazy="joined")
    category: Mapped[Category] = relationship(lazy="joined", innerjoin=True)
    tags: Mapped[list[Tag]] = relationship(secondary=post_tags, lazy="selectin", order_by=Tag.name)
    sources: Mapped[list["PostSource"]] = relationship(
        lazy="selectin", order_by="PostSource.position", cascade="all, delete-orphan"
    )


# Fuzzy title matching for searches with typos (pg_trgm).
Index(
    "ix_posts_title_trgm",
    func.immutable_unaccent(func.lower(Post.__table__.c.title)).label("title_key"),
    postgresql_using="gin",
    postgresql_ops={"title_key": "gin_trgm_ops"},
)


class PostSource(Base):
    """Optional reading list or references shown under an article."""

    __tablename__ = "post_sources"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    citation: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(500), server_default="")


class PostRevision(Base):
    """A saved version of a post's text, for comparing and restoring."""

    __tablename__ = "post_revisions"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    editor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(String(500))
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    content_html: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    # Autosaves by the same person within a few minutes update one revision instead of piling up.
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    editor: Mapped[User | None] = relationship(lazy="joined")


class SlugRedirect(Base):
    """An old address of a post; requests for it are sent to the current one (301)."""

    __tablename__ = "slug_redirects"

    old_slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Page(Base):
    """Static pages edited in the panel: about, contact, privacy, comment rules."""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    content_html: Mapped[str] = mapped_column(Text, server_default="")
    meta_description: Mapped[str] = mapped_column(String(160), server_default="")
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SiteSetting(Base):
    """One site-wide setting; the allowed keys and their shapes are in site_settings.py."""

    __tablename__ = "site_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class MediaKind(StrEnum):
    IMAGE = "image"  # in the media library
    AVATAR = "avatar"  # a team member's profile picture


class Media(Base):
    """A processed upload. The files themselves are in storage.py, under `<id>/`."""

    __tablename__ = "media"
    __table_args__ = (
        CheckConstraint(_in("kind", MediaKind), name="kind"),
        CheckConstraint("focal_x BETWEEN 0 AND 1 AND focal_y BETWEEN 0 AND 1", name="focal_point"),
        # The same file uploaded twice becomes one library entry.
        UniqueConstraint("kind", "sha256", name="uq_media_kind_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))
    uploader_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(60))  # slug used in file names
    original_filename: Mapped[str] = mapped_column(String(200), server_default="")
    sha256: Mapped[str] = mapped_column(String(64))  # of the uploaded bytes
    bytes: Mapped[int] = mapped_column(Integer)  # uploaded size
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    has_alpha: Mapped[bool] = mapped_column(Boolean, server_default=false())
    alt: Mapped[str] = mapped_column(String(300), server_default="")
    caption: Mapped[str] = mapped_column(String(300), server_default="")
    credit: Mapped[str] = mapped_column(String(200), server_default="")
    focal_x: Mapped[float] = mapped_column(Float, server_default="0.5")
    focal_y: Mapped[float] = mapped_column(Float, server_default="0.5")
    # [{"name": "960.webp", "key": "<id>/<name>-960.webp", "width": 960, "height": 640, "type": "image/webp"}, ...]
    variants: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    uploader: Mapped[User | None] = relationship(foreign_keys=[uploader_id], lazy="joined")


class PostLike(Base):
    """One like per browser and post. Readers have no accounts (DECISIONS D1).

    `visitor` is an HMAC of the hash the browser sends (crypto.visitor_key); no
    IP address or other reader data is stored.
    """

    __tablename__ = "post_likes"

    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
    visitor: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class CommentStatus(StrEnum):
    PENDING = "pending"  # waiting for the team; never shown to readers
    APPROVED = "approved"


class Comment(Base):
    """A reader's comment (always pre-moderated) or a team member's reply.

    Readers give a nickname only: no e-mail, no IP address. Replies are one
    level deep: `parent_id` always points at a top-level comment.
    """

    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(_in("status", CommentStatus), name="status"),
        CheckConstraint("approved_at IS NOT NULL OR status <> 'approved'", name="approved_has_time"),
        CheckConstraint("user_id IS NOT NULL OR NOT is_team", name="team_has_user"),
        Index("ix_comments_post_status", "post_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"), index=True)
    author_name: Mapped[str] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(Text)
    # SHA-256 of the normalized body, to notice the same text sent again.
    body_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), server_default="pending", index=True)
    # Why the checks want a closer look: "words", "duplicate", "links".
    flags: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    is_team: Mapped[bool] = mapped_column(Boolean, server_default=false())
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    post: Mapped[Post] = relationship(lazy="joined", innerjoin=True)
    user: Mapped[User | None] = relationship(foreign_keys=[user_id], lazy="joined")


class PostView(Base):
    """Reads per post and day, for "En çok okunanlar" and the panel. Nothing about the reader.

    Counted by a beacon from the page (so most bots, which run no scripts, are
    not counted); one view per IP and post per 30 minutes, decided in Redis.
    """

    __tablename__ = "post_views"

    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, server_default="0")
