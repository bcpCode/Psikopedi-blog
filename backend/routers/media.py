"""Uploads and the media library in the panel, avatars, and serving the files.

Anyone on the team may upload and reuse library images. Changing an
image's details or deleting it is for its uploader and for editors. An image
that a post, page or avatar still shows cannot be deleted.
"""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import Text, func, or_, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import Settings, get_settings
from ..database import get_db
from ..images import MAX_UPLOAD_BYTES, ImageRejected
from ..media import is_used, refresh_social_crop, store_upload, url, usage
from ..models import Media, MediaKind, Page, Post, User
from ..permissions import Perm, has_permission
from ..post_schemas import ImageOut
from ..schemas import Input
from ..security import Auth, require_auth, require_permission
from ..storage import SAFE_PATH, LocalStorage

router = APIRouter(tags=["media"])
can_upload = require_permission(Perm.WRITE_OWN_ARTICLES)
Caption = Annotated[str, Form(max_length=300)]


def storage(request: Request) -> LocalStorage:
    return request.app.state.storage


class MediaOut(ImageOut):
    original_filename: str
    bytes: int
    has_alpha: bool
    uploader: str | None
    created_at: dt.datetime
    variants: list[dict]

    @classmethod
    def full(cls, media: Media) -> "MediaOut":
        image = ImageOut.of(media)
        assert image is not None  # noqa: S101  (media is never None here)
        return cls(
            **image.model_dump(),
            original_filename=media.original_filename,
            bytes=media.bytes,
            has_alpha=media.has_alpha,
            uploader=media.uploader.display_name if media.uploader else None,
            created_at=media.created_at,
            variants=[{**v, "url": f"/media/{v['key']}"} for v in media.variants],
        )


class MediaPatch(Input):
    alt: str | None = Field(default=None, max_length=300)
    caption: str | None = Field(default=None, max_length=300)
    credit: str | None = Field(default=None, max_length=200)
    focal_x: float | None = Field(default=None, ge=0, le=1)
    focal_y: float | None = Field(default=None, ge=0, le=1)


def _read_upload(request: Request, file: UploadFile) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES + 64 * 1024:
        raise HTTPException(status_code=413, detail="Dosya en fazla 10 MB olabilir.")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Dosya en fazla 10 MB olabilir.")
    if not data:
        raise HTTPException(status_code=422, detail="Dosya boş.")
    return data


def _upload_limit(request: Request, user: User, settings: Settings) -> None:
    wait = request.app.state.limiter.hit("upload-user", str(user.id), settings.uploads_per_hour, 3600)
    if wait:
        raise HTTPException(
            status_code=429, detail="Saatlik yükleme sınırına ulaştın.", headers={"Retry-After": str(wait)}
        )


def _media_or_404(db: Session, media_id: uuid.UUID, *, lock: bool = False) -> Media:
    stmt = select(Media).where(Media.id == media_id, Media.kind == MediaKind.IMAGE)
    media = db.scalar(stmt.with_for_update(of=Media) if lock else stmt)
    if media is None:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
    return media


def _may_change(auth: Auth, media: Media) -> bool:
    return media.uploader_id == auth.user.id or has_permission(auth.user.role, Perm.WRITE_ANY_ARTICLE)


# --- Library ---------------------------------------------------------------


@router.post(
    "/api/v1/admin/media",
    response_model=MediaOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "This exact file was uploaded before"}, 413: {}, 422: {}},
    max_body_size=MAX_UPLOAD_BYTES + 64 * 1024,  # the file plus the form around it
)
def upload(
    request: Request,
    file: Annotated[UploadFile, File()],
    alt: Caption = "",
    caption: Caption = "",
    credit: Annotated[str, Form(max_length=200)] = "",
    auth: Auth = Depends(can_upload),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Upload a JPEG, PNG, WebP or GIF (up to 10 MB). It is re-encoded; nothing of the original file is kept."""
    data = _read_upload(request, file)
    _upload_limit(request, auth.user, settings)
    try:
        media, created = store_upload(
            db, storage(request), data, filename=file.filename or "", kind=MediaKind.IMAGE, uploader=auth.user,
            alt=alt, caption=caption, credit=credit,
        )  # fmt: skip
    except ImageRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if created:
        audit.record(db, "media.uploaded", actor=auth.user, target_type="media", media_id=str(media.id))
        db.commit()
    result = MediaOut.full(media)
    if not created:
        return _with_status(result, 200)
    return result


def _with_status(model: BaseModel, code: int) -> JSONResponse:
    return JSONResponse(model.model_dump(mode="json"), status_code=code)


@router.get("/api/v1/admin/media", response_model=list[MediaOut])
def library(
    auth: Auth = Depends(can_upload),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100, pattern=r"^[^\x00]*$"),
    mine: bool = False,
    unused: bool = Query(default=False, description="Only images no post, page or avatar shows"),
    limit: int = Query(default=40, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(Media).where(Media.kind == MediaKind.IMAGE)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Media.alt.ilike(like), Media.caption.ilike(like), Media.original_filename.ilike(like)))
    if mine:
        stmt = stmt.where(Media.uploader_id == auth.user.id)
    if unused:
        marker = func_marker()
        stmt = stmt.where(
            ~select(Post.id).where(or_(Post.cover_media_id == Media.id, Post.content_html.like(marker))).exists(),
            ~select(Page.id).where(Page.content_html.like(marker)).exists(),
        )
    with db.begin():
        rows = db.scalars(stmt.order_by(Media.created_at.desc()).limit(limit).offset(offset)).unique()
        return [MediaOut.full(m) for m in rows]


def func_marker():
    """SQL for '%/media/<id hex>/%' of the row being filtered (see media.folder_marker)."""
    return func.concat("%/media/", func.replace(func.cast(Media.id, Text()), "-", ""), "/%")


@router.get("/api/v1/admin/media/{media_id}", response_model=MediaOut)
def get_media(media_id: uuid.UUID, auth: Auth = Depends(can_upload), db: Session = Depends(get_db)):
    with db.begin():
        return MediaOut.full(_media_or_404(db, media_id))


@router.get("/api/v1/admin/media/{media_id}/usage")
def media_usage(media_id: uuid.UUID, auth: Auth = Depends(can_upload), db: Session = Depends(get_db)):
    """Posts, pages and avatars showing this image."""
    with db.begin():
        return usage(db, _media_or_404(db, media_id))


@router.patch("/api/v1/admin/media/{media_id}", response_model=MediaOut)
def update_media(
    request: Request,
    media_id: uuid.UUID,
    payload: MediaPatch,
    auth: Auth = Depends(can_upload),
    db: Session = Depends(get_db),
):
    """Alt text, caption, credit and focal point. A new focal point re-cuts the social preview."""
    media = _media_or_404(db, media_id, lock=True)
    if not _may_change(auth, media):
        db.rollback()
        raise HTTPException(status_code=403, detail="Bu görseli yalnızca yükleyen ya da bir editör değiştirebilir.")
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for name, value in changes.items():
        setattr(media, name, value)
    if {"focal_x", "focal_y"} & changes.keys():
        refresh_social_crop(storage(request), media)
    audit.record(
        db, "media.updated", actor=auth.user, target_type="media", media_id=str(media.id), fields=sorted(changes)
    )
    db.commit()
    return MediaOut.full(media)


@router.delete("/api/v1/admin/media/{media_id}", status_code=status.HTTP_204_NO_CONTENT, responses={409: {}})
def delete_media(
    request: Request, media_id: uuid.UUID, auth: Auth = Depends(can_upload), db: Session = Depends(get_db)
):
    media = _media_or_404(db, media_id, lock=True)
    if not _may_change(auth, media):
        db.rollback()
        raise HTTPException(status_code=403, detail="Bu görseli yalnızca yükleyen ya da bir editör silebilir.")
    found = usage(db, media)
    if is_used(found):
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"message": "Bu görsel hâlâ kullanılıyor; önce bu yerlerden kaldır.", "usage": found},
        )
    audit.record(db, "media.deleted", actor=auth.user, target_type="media", media_id=str(media.id), name=media.name)
    db.delete(media)
    db.commit()
    storage(request).delete_folder(media.id.hex)


# --- Avatar ----------------------------------------------------------------


@router.put("/api/v1/auth/avatar", response_model=dict)
def set_avatar(
    request: Request,
    file: Annotated[UploadFile, File()],
    auth: Auth = Depends(require_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """A square 256 px profile picture, shown next to the member's posts."""
    data = _read_upload(request, file)
    _upload_limit(request, auth.user, settings)
    try:
        avatar, _ = store_upload(
            db, storage(request), data, filename="avatar", kind=MediaKind.AVATAR, uploader=auth.user
        )
    except ImageRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    user = db.get(User, auth.user.id, with_for_update=True, populate_existing=True)
    assert user is not None  # noqa: S101  (the session's user exists)
    old = user.avatar_media_id
    user.avatar_media_id = avatar.id
    db.flush()
    _drop_unused_avatar(request, db, old, keep=avatar.id)
    audit.record(db, "avatar.changed", actor=auth.user)
    db.commit()
    webp = next(v for v in avatar.variants if v["type"] == "image/webp")
    return {"avatar": url(webp["key"])}


@router.delete("/api/v1/auth/avatar", status_code=status.HTTP_204_NO_CONTENT)
def remove_avatar(request: Request, auth: Auth = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.get(User, auth.user.id, with_for_update=True, populate_existing=True)
    assert user is not None  # noqa: S101
    old, user.avatar_media_id = user.avatar_media_id, None
    db.flush()
    _drop_unused_avatar(request, db, old)
    audit.record(db, "avatar.removed", actor=auth.user)
    db.commit()


def _drop_unused_avatar(request: Request, db: Session, media_id: uuid.UUID | None, keep: uuid.UUID | None = None):
    if media_id is None or media_id == keep:
        return
    if db.scalar(select(User.id).where(User.avatar_media_id == media_id)):
        return  # two accounts uploaded the same picture
    old = db.get(Media, media_id)
    if old is not None:
        db.delete(old)
        storage(request).delete_folder(media_id.hex)


# --- Serving files ---------------------------------------------------------

_TYPES = {"webp": "image/webp", "jpg": "image/jpeg", "png": "image/png"}
_MEDIA_HEADERS = {
    # File names never change (a new upload gets a new id), so caches may keep them for good.
    "Cache-Control": "public, max-age=31536000, immutable",
    # Even if something other than an image were here, it could not run or be framed.
    "Content-Security-Policy": "default-src 'none'; sandbox",
    # Cross-Origin-Resource-Policy: cross-origin (headers.py), so RSS readers can show the images.
}


@router.get("/media/{key:path}", include_in_schema=False)
def serve_media(key: str, request: Request):
    if not SAFE_PATH.match(key):
        raise HTTPException(status_code=404)
    path = storage(request).file_path(key)
    if path is None:
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=_TYPES[key.rsplit(".", 1)[1]], headers=_MEDIA_HEADERS)
