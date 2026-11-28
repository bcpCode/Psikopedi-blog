"""Comment moderation in the panel: the queue, approving, deleting, replying.

Editors and admins moderate (Perm.MODERATE_COMMENTS). Every action is in the
audit log; the comment text is not copied there.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .. import audit, comments, likes, repository
from ..database import get_db
from ..models import Comment, CommentStatus
from ..permissions import Perm
from ..schemas import Input
from ..security import Auth, require_permission

router = APIRouter(prefix="/api/v1/admin/comments", tags=["admin: comments"])
moderator = require_permission(Perm.MODERATE_COMMENTS)
CommentId = Annotated[int, Path(ge=1, le=repository.MAX_ID)]
MAX_BULK = 100


class AdminCommentOut(BaseModel):
    id: int
    post_id: int
    post_title: str
    post_slug: str
    parent_id: int | None
    parent_excerpt: str | None
    author_name: str
    body: str
    status: str
    flags: list[str]
    is_team: bool
    created_at: str
    approved_at: str | None

    @classmethod
    def of(cls, c: Comment, parent: Comment | None = None) -> "AdminCommentOut":
        return cls(
            id=c.id,
            post_id=c.post_id,
            post_title=c.post.title,
            post_slug=c.post.slug,
            parent_id=c.parent_id,
            parent_excerpt=parent.body[:140] if parent else None,
            author_name=c.author_name,
            body=c.body,
            status=c.status,
            flags=list(c.flags),
            is_team=c.is_team,
            created_at=c.created_at.isoformat(),
            approved_at=c.approved_at.isoformat() if c.approved_at else None,
        )


class ReplyIn(Input):
    body: str = Field(max_length=5000)


class BulkIn(Input):
    ids: list[int] = Field(min_length=1, max_length=MAX_BULK)
    action: Literal["approve", "delete"]


def _comment_or_404(db: Session, comment_id: int) -> Comment:
    # Lock the comment row only: its post and authors are joined with outer joins.
    comment = db.scalar(select(Comment).where(Comment.id == comment_id).with_for_update(of=Comment))
    if comment is None:
        raise HTTPException(status_code=404, detail="Yorum bulunamadı.")
    return comment


def _record(db: Session, auth: Auth, action: str, comment: Comment) -> None:
    audit.record(db, action, actor=auth.user, target_type="comment", target_id=comment.id, post_id=comment.post_id)


@router.get("", response_model=list[AdminCommentOut])
def list_comments(
    status_: Literal["pending", "approved"] = Query(default="pending", alias="status"),
    post_id: int | None = Query(default=None, ge=1, le=repository.MAX_ID),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    auth: Auth = Depends(moderator),
    db: Session = Depends(get_db),
):
    """The queue: flagged comments first, then oldest first. Approved ones: newest first."""
    with db.begin():
        stmt = select(Comment).where(Comment.status == status_)
        if post_id is not None:
            stmt = stmt.where(Comment.post_id == post_id)
        if status_ == CommentStatus.PENDING:
            flagged = case((func.jsonb_array_length(Comment.flags) > 0, 0), else_=1)
            stmt = stmt.order_by(flagged, Comment.created_at, Comment.id)
        else:
            stmt = stmt.order_by(Comment.created_at.desc(), Comment.id.desc())
        rows = list(db.scalars(stmt.limit(limit).offset(offset)).unique())
        parent_ids = {c.parent_id for c in rows if c.parent_id}
        parents = {p.id: p for p in db.scalars(select(Comment).where(Comment.id.in_(parent_ids))).unique()}
        return [AdminCommentOut.of(c, parents.get(c.parent_id) if c.parent_id else None) for c in rows]


@router.get("/stats")
def stats(auth: Auth = Depends(moderator), db: Session = Depends(get_db)):
    """For the dashboard: comments waiting, and posts getting unusually many likes."""
    with db.begin():
        pending = db.scalar(select(func.count()).where(Comment.status == CommentStatus.PENDING)) or 0
        flagged = (
            db.scalar(
                select(func.count()).where(
                    Comment.status == CommentStatus.PENDING, func.jsonb_array_length(Comment.flags) > 0
                )
            )
            or 0
        )
        spikes = [{"post_id": i, "title": t, "likes_last_hour": n} for i, t, n in likes.spikes(db)]
    return {"pending": pending, "flagged": flagged, "like_spikes": spikes, "spike_threshold": likes.SPIKE_PER_HOUR}


@router.post("/{comment_id}/approve", response_model=AdminCommentOut)
def approve(comment_id: CommentId, auth: Auth = Depends(moderator), db: Session = Depends(get_db)):
    comment = _comment_or_404(db, comment_id)
    if comment.parent_id is not None:
        parent = db.get(Comment, comment.parent_id)
        if parent is not None and parent.status != CommentStatus.APPROVED:
            db.rollback()
            raise HTTPException(status_code=409, detail="Önce yanıtlanan yorumu onayla.")
    comments.approve(db, comment, auth.user)
    _record(db, auth, "comment.approved", comment)
    db.commit()
    return AdminCommentOut.of(comment)


@router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(comment_id: CommentId, auth: Auth = Depends(moderator), db: Session = Depends(get_db)):
    """Delete for good, with its replies (spam, a reader's removal request)."""
    comment = _comment_or_404(db, comment_id)
    _record(db, auth, "comment.deleted", comment)
    comments.remove(db, comment)
    db.commit()


@router.post("/{comment_id}/reply", response_model=AdminCommentOut, status_code=status.HTTP_201_CREATED)
def reply(comment_id: CommentId, payload: ReplyIn, auth: Auth = Depends(moderator), db: Session = Depends(get_db)):
    """Answer as the signed-in team member. Replying to a waiting comment approves it too."""
    comment = _comment_or_404(db, comment_id)
    if comment.status != CommentStatus.APPROVED:
        if comment.parent_id is not None:
            db.rollback()
            raise HTTPException(status_code=409, detail="Önce bu yorumu ve yanıtladığı yorumu onayla.")
        comments.approve(db, comment, auth.user)
        _record(db, auth, "comment.approved", comment)
    try:
        answer = comments.reply(db, comment, auth.user, payload.body)
    except comments.CommentError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None
    _record(db, auth, "comment.replied", answer)
    db.commit()
    return AdminCommentOut.of(answer)


@router.post("/bulk")
def bulk(payload: BulkIn, auth: Auth = Depends(moderator), db: Session = Depends(get_db)):
    """Approve or delete several comments at once (replies whose comment is not approved are skipped)."""
    done, skipped = [], []
    rows = db.scalars(
        select(Comment).where(Comment.id.in_(payload.ids)).order_by(Comment.parent_id.nulls_first(), Comment.id)
    ).unique()
    for comment in list(rows):
        if payload.action == "approve":
            parent = db.get(Comment, comment.parent_id) if comment.parent_id else None
            if parent is not None and parent.status != CommentStatus.APPROVED:
                skipped.append(comment.id)
                continue
            comments.approve(db, comment, auth.user)
            _record(db, auth, "comment.approved", comment)
        else:
            if db.scalar(select(Comment.id).where(Comment.id == comment.id)) is None:  # gone with its parent
                continue
            _record(db, auth, "comment.deleted", comment)
            comments.remove(db, comment)
        done.append(comment.id)
    db.commit()
    return {"done": done, "skipped": skipped}
