"""Readers' likes: one per browser and post, with the post's counter kept in step.

The browser keeps a random id in localStorage and sends only its SHA-256; the
database stores an HMAC of that (crypto.visitor_key). No cookie, no IP address.
"""

import datetime as dt

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import Post, PostLike

# More likes than this on one post within an hour is shown as a warning in the panel.
SPIKE_PER_HOUR = 50


def set_like(db: Session, post_id: int, visitor: str, liked: bool) -> int:
    """Like or unlike; returns the post's new count.

    Idempotent and safe under concurrent requests: the primary key decides
    whether the row was new, and only then does the counter move.
    """
    if liked:
        changed = db.execute(
            insert(PostLike)
            .values(post_id=post_id, visitor=visitor)
            .on_conflict_do_nothing()
            .returning(PostLike.post_id)
        ).first()
        step = 1
    else:
        changed = db.execute(
            delete(PostLike).where(PostLike.post_id == post_id, PostLike.visitor == visitor).returning(PostLike.post_id)
        ).first()
        step = -1
    if changed:
        # updated_at stays: a like is not an edit (Core updates would otherwise set it).
        db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(like_count=Post.like_count + step, updated_at=Post.updated_at)
            .execution_options(synchronize_session=False)
        )
    return db.scalar(select(Post.like_count).where(Post.id == post_id)) or 0


def spikes(db: Session, now: dt.datetime | None = None) -> list[tuple[int, str, int]]:
    """(post id, title, likes in the last hour) for posts above SPIKE_PER_HOUR."""
    since = (now or dt.datetime.now(dt.UTC)) - dt.timedelta(hours=1)
    rows = db.execute(
        select(Post.id, Post.title, func.count())
        .join(PostLike, PostLike.post_id == Post.id)
        .where(PostLike.created_at >= since)
        .group_by(Post.id)
        .having(func.count() > SPIKE_PER_HOUR)
        .order_by(func.count().desc())
    )
    return [(post_id, title, count) for post_id, title, count in rows]
