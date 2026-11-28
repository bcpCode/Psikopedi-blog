"""Categories, tags, static pages and site settings in the panel."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Path, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit, posts, repository
from ..content import ContentError, render_document, render_html
from ..database import get_db
from ..media import resolver
from ..models import Category, Page, Post, SiteSetting, Tag, post_tags
from ..permissions import Perm
from ..post_schemas import AdminPageOut, CategoryIn, CategoryOut, CategoryPatch, PageIn, ShortSlug, TagIn, TagWithCount
from ..security import Auth, require_permission
from ..site_settings import SETTINGS, defaults
from ..utils import slugify

router = APIRouter(prefix="/api/v1/admin", tags=["admin: taxonomy"])
taxonomy = require_permission(Perm.MANAGE_TAXONOMY)
settings_admin = require_permission(Perm.MANAGE_SETTINGS)
Id = Annotated[int, Path(ge=1, le=repository.MAX_ID)]


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=409, detail=message)


# --- Categories ------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(auth: Auth = Depends(require_permission(Perm.WRITE_OWN_ARTICLES)), db: Session = Depends(get_db)):
    """Every author needs the list to pick one; changing it needs an editor."""
    with db.begin():
        counts = dict(db.execute(select(Post.category_id, func.count()).group_by(Post.category_id)).all())
        rows = db.scalars(select(Category).order_by(Category.sort_order, Category.name))
        return [CategoryOut.model_validate(c).model_copy(update={"count": counts.get(c.id, 0)}) for c in rows]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryIn, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    category = Category(**payload.model_dump(exclude={"slug"}), slug=payload.slug or slugify(payload.name)[:60])
    db.add(category)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _conflict("Bu adresle bir kategori zaten var.") from None
    audit.record(db, "category.created", actor=auth.user, target_type="category", target_id=category.id)
    db.commit()
    return category


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: Id, payload: CategoryPatch, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)
):
    category = db.get(Category, category_id, with_for_update=True)
    if category is None:
        raise HTTPException(status_code=404, detail="Kategori bulunamadı.")
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for name, value in changes.items():
        setattr(category, name, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _conflict("Bu adresle bir kategori zaten var.") from None
    audit.record(
        db, "category.updated", actor=auth.user, target_type="category", target_id=category.id, fields=sorted(changes)
    )
    db.commit()
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: Id, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    category = db.get(Category, category_id, with_for_update=True)
    if category is None:
        raise HTTPException(status_code=404, detail="Kategori bulunamadı.")
    if db.scalar(select(func.count()).select_from(Post).where(Post.category_id == category.id)):
        db.rollback()
        raise _conflict("Bu kategoride yazılar var (çöp kutusundakiler dahil); önce onları taşı.")
    audit.record(
        db, "category.deleted", actor=auth.user, target_type="category", target_id=category.id, slug=category.slug
    )
    db.delete(category)
    db.commit()


# --- Tags ------------------------------------------------------------------


@router.get("/tags", response_model=list[TagWithCount])
def list_tags(auth: Auth = Depends(require_permission(Perm.WRITE_OWN_ARTICLES)), db: Session = Depends(get_db)):
    with db.begin():
        rows = db.execute(
            select(Tag, func.count(post_tags.c.post_id))
            .outerjoin(post_tags, post_tags.c.tag_id == Tag.id)
            .group_by(Tag.id)
            .order_by(Tag.name)
        )
        return [TagWithCount(id=t.id, slug=t.slug, name=t.name, count=n) for t, n in rows]


@router.post("/tags", response_model=TagWithCount, status_code=status.HTTP_201_CREATED)
def create_tag(payload: TagIn, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    name = " ".join(payload.name.split())
    if db.scalar(select(Tag.id).where(Tag.name == name)):
        raise _conflict("Bu etiket zaten var.")
    tag = Tag(name=name, slug=posts.unique_tag_slug(db, name))
    db.add(tag)
    db.flush()
    audit.record(db, "tag.created", actor=auth.user, target_type="tag", target_id=tag.id, name=name)
    db.commit()
    return TagWithCount(id=tag.id, slug=tag.slug, name=tag.name, count=0)


@router.patch("/tags/{tag_id}", response_model=TagWithCount)
def rename_tag(tag_id: Id, payload: TagIn, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    tag = db.get(Tag, tag_id, with_for_update=True)
    if tag is None:
        raise HTTPException(status_code=404, detail="Etiket bulunamadı.")
    name = " ".join(payload.name.split())
    if db.scalar(select(Tag.id).where(Tag.name == name, Tag.id != tag.id)):
        db.rollback()
        raise _conflict("Bu etiket zaten var.")
    tag.name, tag.slug = name, posts.unique_tag_slug(db, name, exclude_id=tag.id)
    audit.record(db, "tag.renamed", actor=auth.user, target_type="tag", target_id=tag.id, name=name)
    db.commit()
    count = db.scalar(select(func.count()).select_from(post_tags).where(post_tags.c.tag_id == tag.id)) or 0
    return TagWithCount(id=tag.id, slug=tag.slug, name=tag.name, count=count)


@router.delete("/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(tag_id: Id, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    """Removes the tag from every post that has it."""
    tag = db.get(Tag, tag_id, with_for_update=True)
    if tag is None:
        raise HTTPException(status_code=404, detail="Etiket bulunamadı.")
    audit.record(db, "tag.deleted", actor=auth.user, target_type="tag", target_id=tag.id, name=tag.name)
    db.delete(tag)
    db.commit()


# --- Static pages ----------------------------------------------------------


@router.get("/pages", response_model=list[AdminPageOut])
def list_pages(auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    with db.begin():
        return list(db.scalars(select(Page).order_by(Page.slug)))


@router.put("/pages/{slug}", response_model=AdminPageOut)
def save_page(slug: ShortSlug, payload: PageIn, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    """Create or replace a static page (hakkinda, iletisim, gizlilik, yorum-kurallari...)."""
    try:
        rendered = (
            render_document(payload.content_json, media=resolver(db))
            if payload.content_json is not None
            else render_html(payload.content_html or "")
        )
    except ContentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    page = db.scalar(select(Page).where(Page.slug == slug).with_for_update())
    created = page is None
    if page is None:
        page = Page(slug=slug)
        db.add(page)
    page.title, page.meta_description = payload.title, payload.meta_description
    page.content_json, page.content_html = payload.content_json, rendered.html
    page.updated_by = auth.user.id
    db.flush()
    audit.record(
        db,
        "page.created" if created else "page.updated",
        actor=auth.user,
        target_type="page",
        target_id=page.id,
        slug=slug,
    )
    db.commit()
    return page


@router.delete("/pages/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_page(slug: ShortSlug, auth: Auth = Depends(taxonomy), db: Session = Depends(get_db)):
    page = db.scalar(select(Page).where(Page.slug == slug).with_for_update())
    if page is None:
        raise HTTPException(status_code=404, detail="Sayfa bulunamadı.")
    audit.record(db, "page.deleted", actor=auth.user, target_type="page", target_id=page.id, slug=slug)
    db.delete(page)
    db.commit()


# --- Site settings ---------------------------------------------------------


def current_settings(db: Session) -> dict[str, Any]:
    values = defaults()
    for row in db.scalars(select(SiteSetting)):
        if row.key in values:
            values[row.key] = {**values[row.key], **row.value}
    return values


@router.get("/settings")
def get_settings_admin(auth: Auth = Depends(settings_admin), db: Session = Depends(get_db)):
    with db.begin():
        return current_settings(db)


@router.put("/settings/{key}")
def put_setting(
    key: Annotated[str, Path(max_length=64)],
    value: Annotated[dict[str, Any], Body()],
    auth: Auth = Depends(settings_admin),
    db: Session = Depends(get_db),
):
    model = SETTINGS.get(key)
    if model is None:
        raise HTTPException(status_code=404, detail=f"Bilinmeyen ayar. Geçerli olanlar: {', '.join(SETTINGS)}")
    try:
        clean = model.model_validate(value).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_context=False)) from None
    row = db.get(SiteSetting, key, with_for_update=True)
    if row is None:
        db.add(SiteSetting(key=key, value=clean, updated_by=auth.user.id))
    else:
        row.value, row.updated_by = clean, auth.user.id
    audit.record(db, "setting.updated", actor=auth.user, target_type="setting", key=key)
    db.commit()
    return clean
