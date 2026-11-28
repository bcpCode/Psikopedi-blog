"""Readers' likes and comments (no accounts). Only published posts can be liked or commented on.

These are the only public endpoints that write. They are protected by the
Origin check (main.py), per-IP limits in Redis, and for comments a honeypot
field, a minimum time on the page and the bot check.
"""

import time

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import comments, likes, repository, views
from ..config import Settings, get_settings
from ..crypto import read_comment_form_token, visitor_key
from ..database import get_db
from ..models import Post
from ..schemas import Input
from ..security import client_ip
from .auth import limiter, too_many
from .taxonomy import current_settings

router = APIRouter(prefix="/api/posts", tags=["public: likes and comments"])

PostId = Path(ge=1, le=repository.MAX_ID)
FORM_MAX_AGE = 2 * 86400
PENDING_MESSAGE = "Teşekkürler! Yorumun onaylandıktan sonra yayınlanacak."
REFUSED = "Yorum gönderilemedi. Sayfayı yenileyip yeniden dene."


class LikeIn(Input):
    # SHA-256 (hex) of the random id the browser keeps; never the id itself.
    visitor: str = Field(pattern=r"^[0-9a-f]{64}$")
    liked: bool


class CommentIn(Input):
    name: str = Field(max_length=200)
    body: str = Field(max_length=5000)
    parent_id: int | None = Field(default=None, ge=1, le=repository.MAX_ID)
    form_token: str = Field(max_length=100)
    website: str = Field(default="", max_length=200)  # honeypot: people never see it
    bot_token: str | None = Field(default=None, max_length=2048)


class CommentOut(BaseModel):
    id: int
    parent_id: int | None
    author_name: str
    is_team: bool
    author_username: str | None
    created_at: str
    body: str


def _public_post(db: Session, post_id: int) -> Post:
    post = db.scalar(repository.published().where(Post.id == post_id))
    if post is None:
        raise HTTPException(status_code=404, detail="Yazı bulunamadı.")
    return post


def _limit(request: Request, scope: str, limit: int, window: int) -> None:
    wait = limiter(request).hit(scope, client_ip(request), limit, window)
    if wait:
        raise too_many(wait)


@router.post("/{post_id}/like")
def like(
    payload: LikeIn,
    request: Request,
    post_id: int = PostId,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Like (or take back a like). One per browser; repeating the same request changes nothing."""
    _limit(request, "like-minute", settings.likes_per_minute, 60)
    _limit(request, "like-hour", settings.likes_per_hour, 3600)
    with db.begin():
        _public_post(db, post_id)
        count = likes.set_like(db, post_id, visitor_key(settings.secret_key, payload.visitor), payload.liked)
    return {"liked": payload.liked, "count": count}


@router.post("/{post_id}/view", status_code=status.HTTP_204_NO_CONTENT)
def view(request: Request, post_id: int = PostId, db: Session = Depends(get_db)):
    """Count one read: once per IP and post per 30 minutes (decided in Redis), never an error for the reader."""
    rl = limiter(request)
    ip = client_ip(request)
    if rl.hit("view-ip", ip, 600, 3600) or rl.hit("view", f"{ip}:{post_id}", 1, 1800):
        return
    with db.begin():
        if db.scalar(repository.published().where(Post.id == post_id)) is not None:
            views.record(db, post_id)


@router.get("/{post_id}/comments", response_model=list[CommentOut])
def list_comments(post_id: int = PostId, db: Session = Depends(get_db)):
    """Approved comments, oldest first; replies follow their comment."""
    with db.begin():
        _public_post(db, post_id)
        out = []
        for thread in comments.public_threads(db, post_id):
            for c in (thread.comment, *thread.replies):
                out.append(
                    CommentOut(
                        id=c.id,
                        parent_id=c.parent_id,
                        author_name=c.author_name,
                        is_team=c.is_team,
                        author_username=c.user.username if c.is_team and c.user else None,
                        created_at=c.created_at.isoformat(),
                        body=c.body,
                    )
                )
        return out


@router.post("/{post_id}/comments", status_code=status.HTTP_202_ACCEPTED)
def submit_comment(
    payload: CommentIn,
    request: Request,
    post_id: int = PostId,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """A reader's comment. It waits for the team and is not shown or counted until approved."""
    _limit(request, "comment-minute", settings.comments_per_minute, 60)
    _limit(request, "comment-day", settings.comments_per_day, 86400)
    issued = read_comment_form_token(settings.secret_key, payload.form_token)
    age = time.time() - issued if issued is not None else -1
    if payload.website or not (settings.comment_min_seconds <= age <= FORM_MAX_AGE):
        raise HTTPException(status_code=400, detail=REFUSED)
    if not request.app.state.bot_check.verify(payload.bot_token):
        raise HTTPException(status_code=400, detail="Robot olmadığın doğrulanamadı. Yeniden dene.")
    with db.begin():
        post = _public_post(db, post_id)
        close_after = current_settings(db)["comments"]["close_after_days"]
        if not comments.comments_open(post, close_after):
            raise HTTPException(status_code=403, detail="Bu yazı yorumlara kapalı.")
        try:
            comments.submit(db, post, payload.name, payload.body, payload.parent_id)
        except comments.CommentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"status": "pending", "message": PENDING_MESSAGE}
