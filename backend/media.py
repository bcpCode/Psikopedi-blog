"""The media library: storing uploads, describing them, finding where they are used."""

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import PurePath

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .images import Processed, process_avatar, process_image, social_crop
from .models import Media, MediaKind, Page, Post, User
from .storage import LocalStorage
from .utils import slugify

URL_PREFIX = "/media/"


def url(key: str) -> str:
    return URL_PREFIX + key


def folder_marker(media_id: uuid.UUID) -> str:
    """The part of every file URL that identifies this image, used to find it in content."""
    return f"{URL_PREFIX}{media_id.hex}/"


def _name(filename: str) -> str:
    return slugify(PurePath(filename or "").stem)[:50].strip("-") or "gorsel"


def _save(storage: LocalStorage, media_id: uuid.UUID, name: str, processed: Processed) -> list[dict]:
    stored = []
    for v in processed.variants:
        key = f"{media_id.hex}/{name}-{v.name}"
        storage.save(key, v.data)
        stored.append({"name": v.name, "key": key, "width": v.width, "height": v.height, "type": v.content_type})
    return stored


def store_upload(
    db: Session,
    storage: LocalStorage,
    data: bytes,
    *,
    filename: str,
    kind: MediaKind,
    uploader: User,
    alt: str = "",
    caption: str = "",
    credit: str = "",
) -> tuple[Media, bool]:
    """Process and store an upload. Returns (media, created); the same file twice gives the first entry."""
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Media).where(Media.kind == kind, Media.sha256 == digest))
    if existing is not None:
        return existing, False
    processed = process_avatar(data) if kind == MediaKind.AVATAR else process_image(data)
    media_id = uuid.uuid4()
    name = _name(filename)
    variants = _save(storage, media_id, name, processed)
    media = Media(
        id=media_id,
        kind=kind,
        uploader_id=uploader.id,
        name=name,
        original_filename=(filename or "")[:200],
        sha256=digest,
        bytes=len(data),
        width=processed.width,
        height=processed.height,
        has_alpha=processed.has_alpha,
        alt=alt,
        caption=caption,
        credit=credit,
        variants=variants,
    )
    db.add(media)
    return media, True


def refresh_social_crop(storage: LocalStorage, media: Media) -> None:
    """Re-cut the 1200x630 preview after the focal point moved."""
    webps = [v for v in media.variants if v["type"] == "image/webp"]
    master = max(webps, key=lambda v: v["width"])
    og = social_crop(storage.read(master["key"]), (media.focal_x, media.focal_y))
    key = f"{media.id.hex}/{media.name}-og.jpg"
    storage.save(key, og.data)


# --- Describing an image to pages and the API ------------------------------


@dataclass(frozen=True)
class ImageRef:
    """What the HTML needs to show a library image responsively."""

    id: str
    src: str  # the JPEG/PNG fallback, also the largest size
    webp_srcset: str
    width: int
    height: int
    alt: str
    caption: str
    credit: str
    og: str | None
    focal_x: float
    focal_y: float


def ref(media: Media) -> ImageRef:
    webps = sorted((v for v in media.variants if v["type"] == "image/webp"), key=lambda v: v["width"])
    fallback = next(v for v in media.variants if v["type"] in ("image/jpeg", "image/png") and v["name"] != "og.jpg")
    og = next((v for v in media.variants if v["name"] == "og.jpg"), None)
    return ImageRef(
        id=str(media.id),
        src=url(fallback["key"]),
        webp_srcset=", ".join(f"{url(v['key'])} {v['width']}w" for v in webps),
        width=fallback["width"],
        height=fallback["height"],
        alt=media.alt,
        caption=media.caption,
        credit=media.credit,
        og=url(og["key"]) if og else None,
        focal_x=media.focal_x,
        focal_y=media.focal_y,
    )


def resolver(db: Session):
    """For the content renderer: a library image by id, or None."""
    cache: dict[str, ImageRef | None] = {}

    def find(media_id: str) -> ImageRef | None:
        if media_id not in cache:
            try:
                key = uuid.UUID(str(media_id))
            except ValueError:
                cache[media_id] = None
                return None
            media = db.get(Media, key)
            cache[media_id] = ref(media) if media is not None and media.kind == MediaKind.IMAGE else None
        return cache[media_id]

    return find


# --- Where an image is used ------------------------------------------------


def usage(db: Session, media: Media) -> dict[str, list[dict]]:
    """Posts (including those in the trash) and pages showing this image, as a cover or in the text."""
    marker = f"%{folder_marker(media.id)}%"
    posts = db.scalars(
        select(Post).where(or_(Post.cover_media_id == media.id, Post.content_html.like(marker))).order_by(Post.id)
    ).unique()
    pages = db.scalars(select(Page).where(Page.content_html.like(marker)).order_by(Page.slug))
    avatars = db.scalars(select(User).where(User.avatar_media_id == media.id)).unique()
    return {
        "posts": [
            {
                "id": p.id,
                "title": p.title,
                "status": p.status,
                "in_trash": p.deleted_at is not None,
                "as_cover": p.cover_media_id == media.id,
            }
            for p in posts
        ],
        "pages": [{"slug": p.slug, "title": p.title} for p in pages],
        "avatars": [{"id": u.id, "name": u.display_name} for u in avatars],
    }


def is_used(found: dict[str, list[dict]]) -> bool:
    return any(found.values())
