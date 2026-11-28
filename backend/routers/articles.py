"""Public read API. Everything here shows only published posts (repository.is_public).

Paths and field names match what the current frontend reads; goal H6 moves
the public site to server-rendered pages.
"""

import time

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import repository
from ..config import Settings, get_settings
from ..crypto import read_preview_token
from ..database import get_db
from ..models import Category, Page, Post
from ..post_schemas import CategoryOut, PageOut, PostOut, PostSummary, TagWithCount
from ..schemas import NO_NUL
from .taxonomy import current_settings

router = APIRouter(prefix="/api", tags=["public"])


# A fresh Query() per parameter: FastAPI binds each instance to one parameter name.
def _slug_filter():
    return Query(default=None, max_length=60, pattern=r"^[a-z0-9-]+$")


@router.get("/articles", response_model=list[PostSummary])
def list_articles(
    response: Response,
    q: str | None = Query(default=None, max_length=100, pattern=NO_NUL, description="Turkish full-text search"),
    category: str | None = _slug_filter(),
    tag: str | None = _slug_filter(),
    author: str | None = _slug_filter(),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: Session = Depends(get_db),
):
    """Published posts, newest first (best match first when searching). Total in `X-Total-Count`."""
    with db.begin():
        rows, total = repository.list_public(
            db, q=q.strip() if q else None, category=category, tag=tag, author=author, limit=limit, offset=offset
        )
        result = [PostSummary.of(p) for p in rows]
    response.headers["X-Total-Count"] = str(total)
    return result


@router.get("/articles/{id_or_slug}", response_model=PostOut, responses={301: {"description": "The post moved"}})
def get_article(
    id_or_slug: str = Path(max_length=repository.SLUG_MAX, pattern=NO_NUL),
    db: Session = Depends(get_db),
):
    """One published post by slug (or numeric id, for old links). Old slugs redirect (301)."""
    with db.begin():
        post, moved_to = repository.public_post(db, id_or_slug)
        result = PostOut.of(post) if post else None
    if moved_to:
        return RedirectResponse(f"/api/articles/{moved_to}", status_code=301)
    if result is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return result


@router.get("/preview/{token}", response_model=PostOut)
def preview(
    response: Response,
    token: str = Path(max_length=120, pattern=r"^[0-9]+\.[0-9]+\.[A-Za-z0-9_=-]+$"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """A post shared with a preview link, in whatever status it is. Never indexed."""
    post_id = read_preview_token(settings.secret_key, token, time.time())
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    with db.begin():
        post = db.get(Post, post_id) if post_id else None
        if post is None or post.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Önizleme bağlantısı geçersiz ya da süresi dolmuş.")
        return PostOut.of(post)


@router.get("/articles/{slug}/related", response_model=list[PostSummary])
def related_articles(slug: str = Path(max_length=repository.SLUG_MAX, pattern=NO_NUL), db: Session = Depends(get_db)):
    with db.begin():
        post, _ = repository.public_post(db, slug)
        if post is None:
            raise HTTPException(status_code=404, detail="Article not found")
        return [PostSummary.of(p) for p in repository.related(db, post)]


@router.get("/featured", response_model=list[PostSummary])
def featured(db: Session = Depends(get_db)):
    """The home page's featured posts in the order the editors set."""
    with db.begin():
        return [PostSummary.of(p) for p in repository.featured(db)]


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    """All categories with the number of published posts in each."""
    with db.begin():
        counts = repository.category_counts(db)
        rows = db.scalars(select(Category).order_by(Category.sort_order, Category.name))
        return [CategoryOut.model_validate(c).model_copy(update={"count": counts.get(c.id, 0)}) for c in rows]


@router.get("/tags", response_model=list[TagWithCount])
def list_tags(db: Session = Depends(get_db)):
    """Tags used by at least one published post, most used first."""
    with db.begin():
        return [TagWithCount(id=t.id, slug=t.slug, name=t.name, count=n) for t, n in repository.tag_counts(db)]


@router.get("/pages/{slug}", response_model=PageOut)
def get_page(slug: str = Path(max_length=60, pattern=r"^[a-z0-9-]+$"), db: Session = Depends(get_db)):
    with db.begin():
        page = db.scalar(select(Page).where(Page.slug == slug))
        if page is None:
            raise HTTPException(status_code=404, detail="Page not found")
        return PageOut.model_validate(page)


@router.get("/settings")
def site_settings(db: Session = Depends(get_db)):
    """Site title, announcement, social links and menu. Everything here is public by design."""
    with db.begin():
        return current_settings(db)
