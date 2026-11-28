"""Readers' comments: checks on arrival, moderation, replies and rendering.

Every reader comment waits for the team (status "pending") and is never shown,
counted or listed publicly before it is approved. Team replies are published
at once with a "Yazar" badge. The body is plain text: it is stored as typed
(normalized) and escaped when shown; only links become <a> elements.
"""

import datetime as dt
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from markupsafe import Markup, escape
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .models import Comment, CommentStatus, Post, User

NAME_MAX = 40
BODY_MAX = 2000
DUPLICATE_DAYS = 30
MAX_LINKS = 2

# Words that put a comment at the top of the queue (flagged, not refused: every
# comment is read before it is published anyway). Matched on lower-cased text
# with Turkish letters folded, so "Şerefsiz" and "serefsiz" both match.
WHOLE_WORDS = frozenset({"amk", "aq", "mk", "oc", "sik", "got", "salak", "aptal", "mal", "ibne"})
WORD_STARTS = ("orospu", "siktir", "sikerim", "yarrak", "pezevenk", "kahpe", "serefsiz", "gerizekal", "pic ", "amina")

_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class CommentError(ValueError):
    pass


def _fold(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower().translate(_FOLD)


def normalize_name(name: str) -> str:
    name = " ".join(_CONTROL.sub(" ", unicodedata.normalize("NFC", name)).split())
    if not name:
        raise CommentError("Bir takma ad yaz.")
    if len(name) > NAME_MAX:
        raise CommentError(f"Takma ad en fazla {NAME_MAX} karakter olabilir.")
    return name


def normalize_body(body: str) -> str:
    body = unicodedata.normalize("NFC", body).replace("\r\n", "\n").replace("\r", "\n")
    body = _CONTROL.sub("", body)
    body = "\n".join(line.rstrip() for line in body.split("\n"))
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if not body:
        raise CommentError("Yorum boş olamaz.")
    if len(body) > BODY_MAX:
        raise CommentError(f"Yorum en fazla {BODY_MAX} karakter olabilir.")
    return body


def body_hash(body: str) -> str:
    return hashlib.sha256(" ".join(_fold(body).split()).encode()).hexdigest()


def _rude(text: str) -> bool:
    folded = " " + re.sub(r"[^a-z0-9]+", " ", _fold(text)) + " "
    if any(f" {word} " in folded for word in WHOLE_WORDS):
        return True
    return any(f" {start}" in folded for start in WORD_STARTS)


def flags_for(db: Session, name: str, body: str, digest: str, now: dt.datetime) -> list[str]:
    found = []
    if _rude(name) or _rude(body):
        found.append("words")
    since = now - dt.timedelta(days=DUPLICATE_DAYS)
    if db.scalar(select(Comment.id).where(Comment.body_hash == digest, Comment.created_at >= since).limit(1)):
        found.append("duplicate")
    if len(_URL.findall(body)) > MAX_LINKS:
        found.append("links")
    return found


def render(body: str) -> Markup:
    """A comment body as HTML: escaped text, line breaks, links with nofollow ugc."""
    out = Markup("")
    pos = 0
    for match in _URL.finditer(body):
        url = match.group(0).rstrip(".,;:!?)]}'\"")
        end = match.start() + len(url)
        out += escape(body[pos : match.start()])
        out += Markup('<a href="{}" rel="nofollow ugc noopener">{}</a>').format(url, url)
        pos = end
    out += escape(body[pos:])
    return Markup(str(out).replace("\n", "<br>\n"))  # noqa: S704 - built from escaped parts


def comments_open(post: Post, close_after_days: int, now: dt.datetime | None = None) -> bool:
    if not post.allow_comments:
        return False
    if close_after_days and post.published_at is not None:
        return (now or dt.datetime.now(dt.UTC)) - post.published_at <= dt.timedelta(days=close_after_days)
    return True


def _parent(db: Session, post_id: int, parent_id: int | None, *, approved_only: bool) -> Comment | None:
    """The top-level comment a reply belongs to (replies to replies join the same thread)."""
    if parent_id is None:
        return None
    parent = db.get(Comment, parent_id)
    if parent is None or parent.post_id != post_id or (approved_only and parent.status != CommentStatus.APPROVED):
        raise CommentError("Yanıtlanan yorum bulunamadı.")
    if parent.parent_id is not None:
        parent = db.get(Comment, parent.parent_id)
    return parent


def recount(db: Session, post_id: int) -> None:
    approved = (
        select(func.count())
        .where(Comment.post_id == post_id, Comment.status == CommentStatus.APPROVED)
        .scalar_subquery()
    )
    db.execute(
        update(Post)
        .where(Post.id == post_id)
        .values(comment_count=approved, updated_at=Post.updated_at)
        .execution_options(synchronize_session=False)
    )


def submit(db: Session, post: Post, name: str, body: str, parent_id: int | None) -> Comment:
    """A reader's comment, waiting for moderation."""
    name, body = normalize_name(name), normalize_body(body)
    parent = _parent(db, post.id, parent_id, approved_only=True)
    now = dt.datetime.now(dt.UTC)
    digest = body_hash(body)
    comment = Comment(
        post_id=post.id,
        parent_id=parent.id if parent else None,
        author_name=name,
        body=body,
        body_hash=digest,
        flags=flags_for(db, name, body, digest, now),
        created_at=now,
    )
    db.add(comment)
    db.flush()
    return comment


def approve(db: Session, comment: Comment, user: User) -> None:
    if comment.status == CommentStatus.APPROVED:
        return
    comment.status = CommentStatus.APPROVED
    comment.approved_at = dt.datetime.now(dt.UTC)
    comment.approved_by = user.id
    db.flush()
    recount(db, comment.post_id)


def remove(db: Session, comment: Comment) -> None:
    """Delete for good (with its replies). Readers asking for removal go through the team."""
    post_id = comment.post_id
    db.execute(delete(Comment).where(Comment.id == comment.id))
    recount(db, post_id)


def reply(db: Session, comment: Comment, user: User, body: str) -> Comment:
    """A team member's answer, published at once under their name."""
    body = normalize_body(body)
    parent = _parent(db, comment.post_id, comment.id, approved_only=False)
    now = dt.datetime.now(dt.UTC)
    answer = Comment(
        post_id=comment.post_id,
        parent_id=parent.id if parent else None,
        author_name=user.display_name[:NAME_MAX],
        body=body,
        body_hash=body_hash(body),
        status=CommentStatus.APPROVED,
        is_team=True,
        user_id=user.id,
        created_at=now,
        approved_at=now,
        approved_by=user.id,
    )
    db.add(answer)
    db.flush()
    recount(db, comment.post_id)
    return answer


@dataclass
class Thread:
    comment: Comment
    replies: list[Comment] = field(default_factory=list)


def public_threads(db: Session, post_id: int) -> list[Thread]:
    """Approved comments of a post, oldest first, each with its approved replies."""
    rows = db.scalars(
        select(Comment)
        .where(Comment.post_id == post_id, Comment.status == CommentStatus.APPROVED)
        .order_by(Comment.created_at, Comment.id)
    ).unique()
    threads: dict[int, Thread] = {}
    replies: list[Comment] = []
    for row in rows:
        if row.parent_id is None:
            threads[row.id] = Thread(row)
        else:
            replies.append(row)
    for row in replies:
        if row.parent_id in threads:  # a reply to an approved comment
            threads[row.parent_id].replies.append(row)
    return list(threads.values())
