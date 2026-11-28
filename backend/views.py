"""Read counts per post and day. No cookies, no reader data; deduplicated in Redis.

The post page sends a small request once it has been open for a few seconds,
so readers who bounce at once and bots that run no scripts are not counted.
"""

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import Post, PostView
from .repository import is_public
from .templating import ISTANBUL

WINDOW_DAYS = 30


def today() -> dt.date:
    return dt.datetime.now(ISTANBUL).date()


def record(db: Session, post_id: int, day: dt.date | None = None) -> None:
    stmt = insert(PostView).values(post_id=post_id, day=day or today(), count=1)
    db.execute(stmt.on_conflict_do_update(index_elements=["post_id", "day"], set_={"count": PostView.count + 1}))


def _since(days: int) -> dt.date:
    return today() - dt.timedelta(days=days - 1)


def most_read(db: Session, limit: int = 5, days: int = WINDOW_DAYS) -> list[tuple[Post, int]]:
    """Published posts with the most reads in the last `days` days."""
    reads = func.sum(PostView.count).label("reads")
    rows = db.execute(
        select(Post, reads)
        .join(PostView, PostView.post_id == Post.id)
        .where(is_public(), PostView.day >= _since(days))
        .group_by(Post.id)
        .order_by(reads.desc(), Post.published_at.desc())
        .limit(limit)
    ).unique()
    return [(post, int(n)) for post, n in rows]


def totals(db: Session, post_ids: list[int], days: int = WINDOW_DAYS) -> dict[int, int]:
    if not post_ids:
        return {}
    rows = db.execute(
        select(PostView.post_id, func.sum(PostView.count))
        .where(PostView.post_id.in_(post_ids), PostView.day >= _since(days))
        .group_by(PostView.post_id)
    )
    return {post_id: int(n) for post_id, n in rows}
