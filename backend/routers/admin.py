"""Posts in the panel: write, review, publish, schedule, feature, restore.

Authors see and change only their own posts, and only while they are drafts
or in review. Editors work on every post. Every change is in the audit log.
"""

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import audit, checklist, posts, publishing, repository, views
from ..config import Settings, get_settings
from ..crypto import preview_token
from ..database import get_db
from ..models import Category, Post, PostRevision, PostStatus
from ..permissions import Perm, has_permission
from ..post_schemas import (
    AdminPostListItem,
    AdminPostOut,
    FeaturedRequest,
    PostCreate,
    PostUpdate,
    RevisionOut,
    RevisionSummary,
    TransitionRequest,
)
from ..security import Auth, require_permission

PostId = Annotated[int, Path(ge=1, le=repository.MAX_ID)]

router = APIRouter(prefix="/api/v1/admin", tags=["admin: posts"])

# A post is the one JSON body allowed past the app-wide 1 MB: the editor document of a
# long article with tables can approach content.MAX_NODES.
POST_BODY_LIMIT = 4 * 1024 * 1024
can_write = require_permission(Perm.WRITE_OWN_ARTICLES)
editor_only = require_permission(Perm.WRITE_ANY_ARTICLE)


def _post_or_404(db: Session, post_id: int, auth: Auth, *, include_deleted: bool = False) -> Post:
    post = repository.editable_post(db, post_id, auth.user, include_deleted=include_deleted)
    if post is None:
        raise HTTPException(status_code=404, detail="Yazı bulunamadı.")
    return post


def _bad_input(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _audit(db: Session, auth: Auth, event: str, post: Post, **details) -> None:
    audit.record(db, event, actor=auth.user, target_type="post", target_id=post.id, **details)


# --- Listing and reading ---------------------------------------------------


@router.get("/posts", response_model=list[AdminPostListItem])
def list_posts(
    auth: Auth = Depends(can_write),
    db: Session = Depends(get_db),
    status_: Annotated[PostStatus | None, Query(alias="status")] = None,
    category: str | None = Query(default=None, max_length=60),
    q: str | None = Query(default=None, max_length=100, pattern=r"^[^\x00]*$"),
    author_id: int | None = Query(default=None, ge=1, le=repository.MAX_ID),
    trash: bool = Query(default=False, description="List deleted posts instead"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(Post).where(Post.deleted_at.is_not(None) if trash else Post.deleted_at.is_(None))
    if not has_permission(auth.user.role, Perm.WRITE_ANY_ARTICLE):
        stmt = stmt.where(Post.author_id == auth.user.id)
    if status_:
        stmt = stmt.where(Post.status == status_)
    if category:
        stmt = stmt.join(Post.category).where(Category.slug == category)
    if author_id:
        stmt = stmt.where(Post.author_id == author_id)
    if q:
        stmt = stmt.where(Post.title.ilike(f"%{q}%"))
    with db.begin():
        rows = db.scalars(stmt.order_by(Post.updated_at.desc()).limit(limit).offset(offset)).unique().all()
        return [AdminPostListItem.of(p) for p in rows]


@router.get("/posts/{post_id}", response_model=AdminPostOut)
def get_post(post_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """Any status, for editing and previewing."""
    with db.begin():
        return AdminPostOut.of(_post_or_404(db, post_id, auth, include_deleted=True))


# --- Writing ---------------------------------------------------------------


@router.post("/posts", response_model=AdminPostOut, status_code=status.HTTP_201_CREATED, max_body_size=POST_BODY_LIMIT)
def create_post(payload: PostCreate, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """New posts always start as drafts."""
    try:
        post = posts.create(db, payload, auth.user)
    except posts.PostError as exc:
        db.rollback()
        raise _bad_input(exc) from None
    _audit(db, auth, "post.created", post)
    db.commit()
    return AdminPostOut.of(post)


@router.patch(
    "/posts/{post_id}",
    response_model=AdminPostOut,
    responses={409: {"description": "Edited elsewhere"}},
    max_body_size=POST_BODY_LIMIT,
)
def update_post(post_id: PostId, payload: PostUpdate, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    post = _post_or_404(db, post_id, auth)
    if post.version != payload.version:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Bu yazı sen açtıktan sonra değişti; güncel hâlini yükleyip tekrar dene."
        )
    if not publishing.can_edit_content(auth.user.role, post):
        db.rollback()
        raise HTTPException(status_code=403, detail="Yayındaki bir yazıyı yalnızca editör değiştirebilir.")
    try:
        changed = posts.update(db, post, payload, auth.user)
    except posts.PostError as exc:
        db.rollback()
        raise _bad_input(exc) from None
    _audit(db, auth, "post.updated", post, fields=changed, minor=payload.minor)
    db.commit()
    return AdminPostOut.of(post)


@router.post("/posts/{post_id}/transition", response_model=AdminPostOut)
def transition(
    post_id: PostId, payload: TransitionRequest, auth: Auth = Depends(can_write), db: Session = Depends(get_db)
):
    """Move a post through the workflow: submit, withdraw, publish, schedule, unschedule, unpublish, archive, restore."""
    post = _post_or_404(db, post_id, auth)
    before = post.status
    rule = publishing.TRANSITIONS[payload.action]
    if payload.action in ("publish", "schedule") and has_permission(auth.user.role, rule.needs):
        problems = checklist.blocking(checklist.run(db, post))
        if problems:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail={"message": "Yayın kontrol listesi tamamlanmadı.", "checklist": checklist.as_dicts(problems)},
            )
    try:
        publishing.apply(post, payload.action, auth.user.role, at=payload.scheduled_at)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except publishing.TransitionError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    _audit(db, auth, "post.transition", post, step=payload.action, **{"from": before, "to": post.status})
    db.commit()
    return AdminPostOut.of(post)


@router.get("/posts/{post_id}/checklist")
def get_checklist(post_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """What is missing before the post can be published. Errors block publishing; warnings do not."""
    with db.begin():
        post = _post_or_404(db, post_id, auth)
        checks = checklist.run(db, post)
    return {"ready": not checklist.blocking(checks), "checks": checklist.as_dicts(checks)}


PREVIEW_DAYS = 7


@router.post("/posts/{post_id}/preview-link")
def preview_link(
    post_id: PostId,
    auth: Auth = Depends(can_write),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """A link anyone can open for 7 days to read the post as it is now, even unpublished."""
    with db.begin():
        post = _post_or_404(db, post_id, auth)
        audit.record(db, "post.preview_link", actor=auth.user, target_type="post", target_id=post.id)
    expires = int(time.time()) + PREVIEW_DAYS * 86400
    token = preview_token(settings.secret_key, post.id, expires)
    return {"url": f"{settings.public_base_url}/onizleme/{token}", "token": token, "expires_at": expires}


# --- Trash -----------------------------------------------------------------


@router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_post(
    post_id: PostId,
    auth: Auth = Depends(can_write),
    db: Session = Depends(get_db),
    permanent: bool = Query(default=False, description="Admins only, for posts already in the trash"),
):
    """Move a post to the trash; it disappears from the site at once and can be restored."""
    post = _post_or_404(db, post_id, auth, include_deleted=permanent)
    if permanent:
        if not has_permission(auth.user.role, Perm.PURGE_POSTS):
            db.rollback()
            raise HTTPException(status_code=403, detail="Kalıcı silme yalnızca yöneticiye açık.")
        if post.deleted_at is None:
            db.rollback()
            raise HTTPException(status_code=409, detail="Önce yazıyı çöp kutusuna taşı.")
        _audit(db, auth, "post.purged", post, slug=post.slug, title=post.title)
        db.delete(post)
        db.commit()
        return
    if not publishing.can_edit_content(auth.user.role, post):
        db.rollback()
        raise HTTPException(status_code=403, detail="Yayındaki bir yazıyı yalnızca editör silebilir.")
    post.deleted_at = publishing.now()
    post.is_featured, post.featured_rank = False, None
    _audit(db, auth, "post.deleted", post)
    db.commit()


@router.post("/posts/{post_id}/undelete", response_model=AdminPostOut)
def undelete_post(post_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    post = _post_or_404(db, post_id, auth, include_deleted=True)
    if post.deleted_at is None:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu yazı çöp kutusunda değil.")
    post.deleted_at = None
    _audit(db, auth, "post.undeleted", post)
    db.commit()
    return AdminPostOut.of(post)


# --- Revisions -------------------------------------------------------------


def _revision_or_404(db: Session, post: Post, revision_id: int) -> PostRevision:
    revision = db.scalar(select(PostRevision).where(PostRevision.id == revision_id, PostRevision.post_id == post.id))
    if revision is None:
        raise HTTPException(status_code=404, detail="Sürüm bulunamadı.")
    return revision


@router.get("/posts/{post_id}/revisions", response_model=list[RevisionSummary])
def list_revisions(post_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    with db.begin():
        post = _post_or_404(db, post_id, auth, include_deleted=True)
        rows = db.scalars(select(PostRevision).where(PostRevision.post_id == post.id).order_by(PostRevision.id.desc()))
        return [
            RevisionSummary(
                id=r.id,
                title=r.title,
                editor=r.editor.display_name if r.editor else None,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rows
        ]


@router.get("/posts/{post_id}/revisions/{revision_id}", response_model=RevisionOut)
def get_revision(post_id: PostId, revision_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    with db.begin():
        r = _revision_or_404(db, _post_or_404(db, post_id, auth, include_deleted=True), revision_id)
        return RevisionOut(
            id=r.id,
            title=r.title,
            editor=r.editor.display_name if r.editor else None,
            created_at=r.created_at,
            updated_at=r.updated_at,
            excerpt=r.excerpt,
            content_json=r.content_json,
            content_html=r.content_html,
        )


@router.post("/posts/{post_id}/revisions/{revision_id}/restore", response_model=AdminPostOut)
def restore_revision(
    post_id: PostId, revision_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)
):
    post = _post_or_404(db, post_id, auth)
    if not publishing.can_edit_content(auth.user.role, post):
        db.rollback()
        raise HTTPException(status_code=403, detail="Yayındaki bir yazıyı yalnızca editör değiştirebilir.")
    revision = _revision_or_404(db, post, revision_id)
    try:
        posts.restore_revision(db, post, revision, auth.user)
    except posts.PostError as exc:
        # e.g. the old version shows an image that has since been deleted from the library
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Bu sürüm geri yüklenemedi: {exc}") from None
    _audit(db, auth, "post.revision_restored", post, revision_id=revision_id)
    db.commit()
    return AdminPostOut.of(post)


# --- Featured posts --------------------------------------------------------


@router.get("/featured", response_model=list[AdminPostListItem])
def get_featured(auth: Auth = Depends(editor_only), db: Session = Depends(get_db)):
    with db.begin():
        rows = db.scalars(
            select(Post).where(Post.is_featured, Post.deleted_at.is_(None)).order_by(Post.featured_rank)
        ).unique()
        return [AdminPostListItem.of(p) for p in rows]


@router.put("/featured", response_model=list[AdminPostListItem])
def set_featured(payload: FeaturedRequest, auth: Auth = Depends(editor_only), db: Session = Depends(get_db)):
    """The home page's featured posts, in order (the first is the large one). Replaces the list."""
    chosen = {
        p.id: p for p in db.scalars(select(Post).where(Post.id.in_(payload.post_ids)).with_for_update(of=Post)).unique()
    }
    missing = [i for i in payload.post_ids if i not in chosen or chosen[i].status != PostStatus.PUBLISHED]
    if missing or any(chosen[i].deleted_at for i in payload.post_ids):
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Yalnızca yayındaki yazılar öne çıkarılabilir: {missing}")
    db.execute(
        update(Post)
        .where(Post.is_featured, Post.id.not_in(payload.post_ids or [0]))
        .values(is_featured=False, featured_rank=None, version=Post.version + 1)
        .execution_options(synchronize_session=False)
    )
    for rank, post_id in enumerate(payload.post_ids, start=1):
        chosen[post_id].is_featured, chosen[post_id].featured_rank = True, rank
    audit.record(db, "featured.updated", actor=auth.user, post_ids=payload.post_ids)
    db.commit()
    rows = db.scalars(select(Post).where(Post.is_featured).order_by(Post.featured_rank)).unique()
    return [AdminPostListItem.of(p) for p in rows]


@router.get("/posts/{post_id}/link-suggestions")
def link_suggestions(post_id: PostId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """Published posts to link to from this one (internal links help readers and search engines)."""
    with db.begin():
        post = _post_or_404(db, post_id, auth)
        return [{"id": p.id, "title": p.title, "url": f"/yazi/{p.slug}"} for p in repository.link_suggestions(db, post)]


@router.get("/stats/reads")
def reads(auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """Most read posts of the last 30 days (counted without cookies; see views.py)."""
    with db.begin():
        top = views.most_read(db, limit=10)
        return {
            "days": views.WINDOW_DAYS,
            "posts": [{"id": p.id, "title": p.title, "slug": p.slug, "reads": n} for p, n in top],
        }


@router.get("/stats")
def stats(auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    """Counts per status for the dashboard (the user's own for authors)."""
    stmt = select(Post.status, func.count()).where(Post.deleted_at.is_(None)).group_by(Post.status)
    if not has_permission(auth.user.role, Perm.WRITE_ANY_ARTICLE):
        stmt = stmt.where(Post.author_id == auth.user.id)
    with db.begin():
        counts = dict(db.execute(stmt).all())
    return {s.value: counts.get(s.value, 0) for s in PostStatus}
