"""Request and response models for posts, categories, tags and pages."""

import datetime as dt
import uuid
from dataclasses import asdict
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .media import ref as media_ref
from .media import url as media_url
from .models import ILLUSTRATIONS, Post
from .publishing import TRANSITIONS
from .schemas import Input

Slug = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
ShortSlug = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
MAX_TAGS = 10
MAX_SOURCES = 30
MAX_FEATURED = 5


def _https_url(value: str | None) -> str | None:
    if value and not value.startswith("https://"):
        raise ValueError("must be an https URL")
    return value


class SourceIn(Input):
    citation: str = Field(min_length=1, max_length=500)
    url: str = Field(default="", max_length=500)

    _url = field_validator("url")(_https_url)


TagName = Annotated[str, Field(min_length=1, max_length=40)]


class _PostFields(Input):
    """Fields shared by create and update; on update every one is optional."""

    excerpt: str | None = Field(default=None, max_length=500)
    # The editor's JSON document, or HTML (sanitized on arrival). Not both.
    content_json: dict[str, Any] | None = None
    content_html: str | None = Field(default=None, max_length=500_000)
    category: ShortSlug | None = None
    tags: list[TagName] | None = Field(default=None, max_length=MAX_TAGS)
    # A library image (kind "image"); null removes the cover.
    cover_media_id: uuid.UUID | None = None
    cover_alt: str | None = Field(default=None, max_length=300)
    slug: Slug | None = None
    meta_title: str | None = Field(default=None, max_length=70)
    meta_description: str | None = Field(default=None, max_length=160)
    canonical_url: str | None = Field(default=None, max_length=500)
    noindex: bool | None = None
    allow_comments: bool | None = None
    sources: list[SourceIn] | None = Field(default=None, max_length=MAX_SOURCES)

    _canonical = field_validator("canonical_url")(_https_url)

    @model_validator(mode="after")
    def _one_kind_of_content(self):
        if self.content_json is not None and self.content_html is not None:
            raise ValueError("send content_json or content_html, not both")
        return self


class PostCreate(_PostFields):
    title: str = Field(min_length=1, max_length=200)


class PostUpdate(_PostFields):
    """Partial update. `version` must be the one the editor started from (else 409)."""

    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    # A typo fix: does not move the "last updated" date readers see.
    minor: bool = False


class TransitionRequest(Input):
    action: Literal[tuple(TRANSITIONS)]  # type: ignore[valid-type]
    scheduled_at: dt.datetime | None = None


class FeaturedRequest(Input):
    post_ids: list[int] = Field(max_length=MAX_FEATURED)

    @field_validator("post_ids")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("each post may appear once")
        return value


# --- Responses -------------------------------------------------------------


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    citation: str
    url: str


class ImageOut(BaseModel):
    """A library image, ready for <picture>: WebP srcset plus a JPEG/PNG fallback."""

    id: str
    src: str
    webp_srcset: str
    width: int
    height: int
    alt: str
    caption: str
    credit: str
    og: str | None
    focal_x: float
    focal_y: float

    @classmethod
    def of(cls, media) -> "ImageOut | None":
        return cls(**asdict(media_ref(media))) if media is not None else None


class AuthorOut(BaseModel):
    id: int | None
    name: str
    username: str | None
    avatar: str | None = None  # 256x256 WebP


SITE_NAME = "Psikopedi"


def _avatar_url(user) -> str | None:
    if user.avatar is None:
        return None
    webp = next((v for v in user.avatar.variants if v["type"] == "image/webp"), None)
    return media_url(webp["key"]) if webp else None


def _author(post: Post) -> AuthorOut:
    if post.author is None:
        return AuthorOut(id=None, name=SITE_NAME, username=None)
    return AuthorOut(
        id=post.author.id, name=post.author.display_name, username=post.author.username, avatar=_avatar_url(post.author)
    )


def _cover_alt(post: Post) -> str:
    return post.cover_alt or (post.cover.alt if post.cover else "")


class PostSummary(BaseModel):
    """A post in a list. The first fields keep the shape the current frontend reads."""

    id: int
    slug: str
    title: str
    author: str
    date: dt.date
    summary: str
    image_url: str
    category: str
    reading_minutes: int
    # Newer fields.
    excerpt: str
    cover: ImageOut | None
    cover_alt: str
    category_name: str
    published_at: dt.datetime
    updated_at: dt.datetime
    tags: list[TagOut]
    is_featured: bool
    like_count: int
    comment_count: int  # approved comments only

    @classmethod
    def of(cls, post: Post, **extra) -> "PostSummary":
        published = post.published_at or post.created_at
        return cls(
            id=post.id,
            slug=post.slug,
            title=post.title,
            author=_author(post).name,
            date=published.date(),
            summary=post.excerpt,
            image_url=media_ref(post.cover).src if post.cover else post.cover_image_url,
            category=post.category.slug,
            reading_minutes=post.reading_minutes,
            excerpt=post.excerpt,
            cover=ImageOut.of(post.cover),
            cover_alt=_cover_alt(post),
            category_name=post.category.name,
            published_at=published,
            updated_at=post.content_updated_at or published,
            tags=[TagOut.model_validate(t) for t in post.tags],
            is_featured=post.is_featured,
            like_count=post.like_count,
            comment_count=post.comment_count,
            **extra,
        )


class PostOut(PostSummary):
    """A published post with its body (sanitized HTML)."""

    content: str
    toc: list[dict[str, Any]]
    sources: list[SourceOut]
    author_info: AuthorOut
    meta_title: str
    meta_description: str
    canonical_url: str
    noindex: bool
    allow_comments: bool

    @classmethod
    def of(cls, post: Post, **extra) -> "PostOut":
        return super().of(  # type: ignore[return-value]
            post,
            content=post.content_html,
            toc=post.toc,
            sources=[SourceOut.model_validate(s) for s in post.sources],
            author_info=_author(post),
            meta_title=post.meta_title,
            meta_description=post.meta_description,
            canonical_url=post.canonical_url,
            noindex=post.noindex,
            allow_comments=post.allow_comments,
            **extra,
        )


class AdminPostOut(BaseModel):
    """Everything the panel needs to edit a post, whatever its status."""

    id: int
    slug: str
    title: str
    excerpt: str
    status: str
    version: int
    content_json: dict[str, Any] | None
    content_html: str
    toc: list[dict[str, Any]]
    reading_minutes: int
    category: str
    tags: list[TagOut]
    sources: list[SourceOut]
    author: AuthorOut
    cover_media_id: uuid.UUID | None
    cover: ImageOut | None
    cover_alt: str
    is_featured: bool
    featured_rank: int | None
    allow_comments: bool
    meta_title: str
    meta_description: str
    canonical_url: str
    noindex: bool
    published_at: dt.datetime | None
    scheduled_at: dt.datetime | None
    content_updated_at: dt.datetime | None
    created_at: dt.datetime
    updated_at: dt.datetime
    deleted_at: dt.datetime | None

    @classmethod
    def of(cls, post: Post) -> "AdminPostOut":
        return cls(
            **{
                name: getattr(post, name)
                for name in cls.model_fields
                if name not in ("category", "tags", "sources", "author", "cover")
            },
            cover=ImageOut.of(post.cover),
            category=post.category.slug,
            tags=[TagOut.model_validate(t) for t in post.tags],
            sources=[SourceOut.model_validate(s) for s in post.sources],
            author=_author(post),
        )


class AdminPostListItem(BaseModel):
    id: int
    slug: str
    title: str
    status: str
    category: str
    author: AuthorOut
    is_featured: bool
    published_at: dt.datetime | None
    scheduled_at: dt.datetime | None
    updated_at: dt.datetime
    deleted_at: dt.datetime | None

    @classmethod
    def of(cls, post: Post) -> "AdminPostListItem":
        return cls(
            id=post.id,
            slug=post.slug,
            title=post.title,
            status=post.status,
            category=post.category.slug,
            author=_author(post),
            is_featured=post.is_featured,
            published_at=post.published_at,
            scheduled_at=post.scheduled_at,
            updated_at=post.updated_at,
            deleted_at=post.deleted_at,
        )


class RevisionSummary(BaseModel):
    id: int
    title: str
    editor: str | None
    created_at: dt.datetime
    updated_at: dt.datetime


class RevisionOut(RevisionSummary):
    excerpt: str
    content_json: dict[str, Any] | None
    content_html: str


# --- Categories, tags, pages -----------------------------------------------

Color = Annotated[str, Field(pattern=r"^#[0-9a-f]{6}$")]
Illustration = Literal[ILLUSTRATIONS]  # type: ignore[valid-type]


class CategoryIn(Input):
    name: str = Field(min_length=1, max_length=60)
    slug: ShortSlug | None = None
    description: str = Field(default="", max_length=300)
    color: Color = "#ffffff"
    illustration: Illustration = "kisisel-gelisim"
    sort_order: int = Field(default=0, ge=0, le=1000)
    meta_title: str = Field(default="", max_length=70)
    meta_description: str = Field(default="", max_length=160)


class CategoryPatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    slug: ShortSlug | None = None
    description: str | None = Field(default=None, max_length=300)
    color: Color | None = None
    illustration: Illustration | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    meta_title: str | None = Field(default=None, max_length=70)
    meta_description: str | None = Field(default=None, max_length=160)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str
    color: str
    illustration: str
    sort_order: int
    meta_title: str
    meta_description: str
    count: int = 0


class TagIn(Input):
    name: TagName


class TagWithCount(TagOut):
    id: int
    count: int


class PageIn(Input):
    title: str = Field(min_length=1, max_length=200)
    content_json: dict[str, Any] | None = None
    content_html: str | None = Field(default=None, max_length=500_000)
    meta_description: str = Field(default="", max_length=160)

    @model_validator(mode="after")
    def _one_kind_of_content(self):
        if (self.content_json is None) == (self.content_html is None):
            raise ValueError("send exactly one of content_json or content_html")
        return self


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    title: str
    content: str = Field(validation_alias="content_html")
    meta_description: str
    updated_at: dt.datetime


class AdminPageOut(PageOut):
    content_json: dict[str, Any] | None
