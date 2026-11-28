"""The publishing workflow: which status changes exist and who may make them.

    draft ──submit──▶ in_review ──publish──▶ published ──archive──▶ archived
      ▲  ◀─withdraw──     │                    │  ▲                    │
      │                   └──schedule─▶ scheduled ┘ (at its time)      │
      └──────────── unpublish / unschedule / restore ◀─────────────────┘

Authors can only move their own posts between draft and review; publishing,
scheduling and everything after it needs an editor.
"""

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import Post, PostStatus
from .permissions import Perm, has_permission

S = PostStatus


@dataclass(frozen=True)
class Transition:
    sources: frozenset[PostStatus]
    target: PostStatus
    needs: Perm


TRANSITIONS: dict[str, Transition] = {
    "submit": Transition(frozenset({S.DRAFT}), S.IN_REVIEW, Perm.WRITE_OWN_ARTICLES),
    "withdraw": Transition(frozenset({S.IN_REVIEW}), S.DRAFT, Perm.WRITE_OWN_ARTICLES),
    "publish": Transition(frozenset({S.DRAFT, S.IN_REVIEW, S.SCHEDULED}), S.PUBLISHED, Perm.WRITE_ANY_ARTICLE),
    "schedule": Transition(frozenset({S.DRAFT, S.IN_REVIEW}), S.SCHEDULED, Perm.WRITE_ANY_ARTICLE),
    "unschedule": Transition(frozenset({S.SCHEDULED}), S.DRAFT, Perm.WRITE_ANY_ARTICLE),
    "unpublish": Transition(frozenset({S.PUBLISHED}), S.DRAFT, Perm.WRITE_ANY_ARTICLE),
    "archive": Transition(frozenset({S.PUBLISHED}), S.ARCHIVED, Perm.WRITE_ANY_ARTICLE),
    "restore": Transition(frozenset({S.ARCHIVED}), S.DRAFT, Perm.WRITE_ANY_ARTICLE),
}

# Statuses in which an author may still change their own text.
AUTHOR_EDITABLE = frozenset({S.DRAFT, S.IN_REVIEW})


class TransitionError(ValueError):
    pass


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def can_edit_content(role: str, post: Post) -> bool:
    return has_permission(role, Perm.WRITE_ANY_ARTICLE) or post.status in AUTHOR_EDITABLE


def apply(post: Post, action: str, role: str, *, at: dt.datetime | None = None, when: dt.datetime | None = None):
    """Change `post`'s status. `at` is the scheduled time for "schedule"."""
    rule = TRANSITIONS.get(action)
    if rule is None:
        raise TransitionError(f"Bilinmeyen işlem: {action}")
    if not has_permission(role, rule.needs):
        raise PermissionError("Bu işlem için editör yetkisi gerekiyor.")
    if post.status not in rule.sources:
        raise TransitionError(f"'{post.status}' durumundaki bir yazıya '{action}' uygulanamaz.")
    current = when or now()
    if action == "schedule":
        if at is None or at.tzinfo is None:
            raise TransitionError("Zamanlama için saat dilimiyle birlikte bir tarih gerekli.")
        if at <= current:
            raise TransitionError("Zamanlanan tarih gelecekte olmalı.")
        post.scheduled_at = at
    elif action == "publish":
        _publish(post, current)
    else:
        post.scheduled_at = None
    if rule.target != S.PUBLISHED:
        post.is_featured, post.featured_rank = False, None
    post.status = rule.target


def _publish(post: Post, when: dt.datetime) -> None:
    # The first publication date stays, even if the post is unpublished and republished.
    post.published_at = post.published_at or when
    post.content_updated_at = post.content_updated_at or post.published_at
    post.scheduled_at = None
    post.status = S.PUBLISHED


# Only one worker at a time publishes due posts.
_PUBLISH_LOCK = 7_301_001


def publish_due(db: Session, when: dt.datetime | None = None) -> list[Post]:
    """Publish every scheduled post whose time has come. Returns the published posts."""
    current = when or now()
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": _PUBLISH_LOCK}):
        return []
    due = list(
        db.scalars(
            select(Post)
            .where(Post.status == S.SCHEDULED, Post.scheduled_at <= current, Post.deleted_at.is_(None))
            .with_for_update(skip_locked=True, of=Post)
        )
    )
    for post in due:
        scheduled = post.scheduled_at or current
        _publish(post, scheduled)
    return due
