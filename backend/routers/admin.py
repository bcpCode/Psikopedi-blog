"""Article editing for the team. Authors may change only their own articles.

Until H3 adds drafts and review, creating an article publishes it.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from .. import audit, repository
from ..database import get_db
from ..models import Article
from ..permissions import Perm
from ..schemas import ArticleCreate, ArticleOut, ArticleUpdate
from ..security import Auth, require_permission

ItemId = Annotated[int, Path(ge=1, le=repository.MAX_ID)]

router = APIRouter(prefix="/api/v1/admin/articles", tags=["admin"])
can_write = require_permission(Perm.WRITE_OWN_ARTICLES)


def _editable_or_404(db: Session, item_id: int, auth: Auth) -> Article:
    # Ownership is part of the query, so an article the user may not edit is
    # indistinguishable from one that does not exist.
    article = repository.editable_article(db, item_id, auth.user)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


@router.post("", response_model=ArticleOut, status_code=status.HTTP_201_CREATED)
def create_article(payload: ArticleCreate, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    data = payload.model_dump(exclude={"slug", "author"})
    data["date"] = payload.date or date.today()
    article = Article(
        slug=repository.unique_slug(db, payload.slug or payload.title),
        author=payload.author or auth.user.display_name,
        author_id=auth.user.id,
        **data,
    )
    db.add(article)
    db.flush()
    audit.record(db, "article.created", actor=auth.user, target_type="article", target_id=article.id)
    db.commit()
    return article


@router.patch("/{item_id}", response_model=ArticleOut)
def update_article(
    item_id: ItemId, payload: ArticleUpdate, auth: Auth = Depends(can_write), db: Session = Depends(get_db)
):
    article = _editable_or_404(db, item_id, auth)
    changes = payload.model_dump(exclude_unset=True, exclude={"slug"})
    # Slug: explicit slug wins, otherwise regenerate when the title changes.
    if payload.slug:
        article.slug = repository.unique_slug(db, payload.slug, exclude_id=item_id)
    elif "title" in changes and changes["title"] != article.title:
        article.slug = repository.unique_slug(db, changes["title"], exclude_id=item_id)
    for field, value in changes.items():
        if value is not None:
            setattr(article, field, value)
    audit.record(
        db, "article.updated", actor=auth.user, target_type="article", target_id=item_id, fields=sorted(changes)
    )
    db.commit()
    return article


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_article(item_id: ItemId, auth: Auth = Depends(can_write), db: Session = Depends(get_db)):
    article = _editable_or_404(db, item_id, auth)
    audit.record(db, "article.deleted", actor=auth.user, target_type="article", target_id=item_id, slug=article.slug)
    db.delete(article)
    db.commit()
