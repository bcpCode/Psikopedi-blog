"""The public site: server-rendered HTML pages for readers.

Every post query goes through repository.is_public() (via `published()` and
friends), so drafts, scheduled and trashed posts never reach a page. The one
exception is /onizleme/{token}: a signed preview link from the panel, which
shows a post in any status and is never indexed.

Pages work without JavaScript; site.js only adds conveniences (reading
progress, copying the link, loading YouTube on click).
"""

import math
import re
import time
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import RedirectResponse, Response
from markupsafe import Markup, escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import comments, repository, seo, views
from ..config import Settings, get_settings
from ..crypto import comment_form_token, read_preview_token
from ..database import get_db
from ..models import Category, Page, Post, Tag
from ..post_schemas import SITE_NAME, _avatar_url
from ..schemas import NO_NUL
from ..templating import ISTANBUL, MONTHS, local
from .taxonomy import current_settings

router = APIRouter(include_in_schema=False)


def page(path: str):
    """A site route that also answers HEAD (link checkers, uptime monitors and crawlers send it)."""
    return router.api_route(path, methods=["GET", "HEAD"])


PER_PAGE = 12
HOME_LATEST = 9
MAX_PAGE = 1000
NOINDEX = "noindex, nofollow"
# Short browser/CDN caching for public pages; previews and redirects set their own.
PAGE_CACHE = "public, max-age=0, s-maxage=60, stale-while-revalidate=300"  # browsers always ask; a CDN may keep 60 s
MIN_TAG_POSTS = 2  # fewer posts: a thin page, kept out of search results


# A fresh Path()/Query() per parameter: FastAPI binds each instance to one parameter.
def _slug_path():
    return Path(max_length=60, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _page_param():
    return Query(default=1, alias="sayfa", ge=1, le=MAX_PAGE)


# --- Helpers ---------------------------------------------------------------


def not_found() -> HTTPException:
    return HTTPException(status_code=404)


def site_context(db: Session) -> dict[str, Any]:
    """What every page shows: settings, the category menu and the footer's pages."""
    counts = repository.category_counts(db)
    categories = list(db.scalars(select(Category).order_by(Category.sort_order, Category.name)))
    pages = db.execute(select(Page.slug, Page.title).order_by(Page.title)).all()
    return {
        "site": current_settings(db),
        "categories": [(c, counts.get(c.id, 0)) for c in categories],
        "static_pages": pages,
    }


def render(request: Request, template: str, *, status_code: int = 200, **context: Any) -> Response:
    if "ld" in context:
        context["ld_html"] = seo.json_ld(context.pop("ld"))
    response = request.app.state.templates.TemplateResponse(request, template, context, status_code=status_code)
    if context.get("robots") in (NOINDEX, "noindex, follow"):
        response.headers["X-Robots-Tag"] = context["robots"]
    if status_code == 200:
        response.headers.setdefault("Cache-Control", PAGE_CACHE)
    return response


def first_page_redirect(request: Request) -> RedirectResponse | None:
    """`?sayfa=1` is the same page as no page number: send it to the one address."""
    if request.query_params.get("sayfa") != "1":
        return None
    query = [(k, v) for k, v in request.query_params.multi_items() if k != "sayfa"]
    return RedirectResponse(request.url.path + (f"?{urlencode(query)}" if query else ""), status_code=301)


class Pager:
    def __init__(self, page: int, total: int, per_page: int, base: str, query: dict[str, str] | None = None):
        self.page, self.total, self.per_page = page, total, per_page
        self.pages = max(1, math.ceil(total / per_page))
        self.base, self.query = base, query or {}

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page

    def url(self, page: int) -> str:
        params = {**self.query, **({"sayfa": str(page)} if page > 1 else {})}
        if not params:
            return self.base
        return self.base + "?" + "&".join(f"{k}={quote(v)}" for k, v in params.items())

    @property
    def prev_url(self) -> str | None:
        return self.url(self.page - 1) if self.page > 1 else None

    @property
    def next_url(self) -> str | None:
        return self.url(self.page + 1) if self.page < self.pages else None


def _listing(db: Session, page: int, base: str, query: dict[str, str] | None = None, **filters) -> tuple[list, Pager]:
    pager = Pager(page, 0, PER_PAGE, base, query)
    posts, total = repository.list_public(db, limit=PER_PAGE, offset=pager.offset, **filters)
    pager = Pager(page, total, PER_PAGE, base, query)
    if page > pager.pages:
        raise not_found()
    return posts, pager


def highlight(snippet: str) -> Markup:
    """A search snippet as HTML: matches in <mark>, everything else escaped."""
    start, end = repository.MARK_START, repository.MARK_END
    out = Markup("")
    pos = 0
    for match in re.finditer(f"{start}(.*?){end}", snippet, flags=re.S):
        out += escape(snippet[pos : match.start()]) + Markup("<mark>") + escape(match.group(1)) + Markup("</mark>")
        pos = match.end()
    out += escape(snippet[pos:])
    return Markup(str(out).replace(start, "").replace(end, ""))  # noqa: S704 - built from escaped parts


def _post_context(post: Post, settings: Settings) -> dict[str, Any]:
    url = f"{settings.public_base_url}/yazi/{post.slug}"
    published, updated = local(post.published_at), local(post.content_updated_at)
    text = quote(f"{post.title} {url}")
    return {
        "post": post,
        "author_avatar": _avatar_url(post.author) if post.author else None,
        "author_name": post.author.display_name if post.author else SITE_NAME,
        "updated": post.content_updated_at if updated and published and updated > published else None,
        "share": {
            "url": url,
            "whatsapp": f"https://wa.me/?text={text}",
            "x": f"https://x.com/intent/post?text={quote(post.title)}&url={quote(url)}",
            "linkedin": f"https://www.linkedin.com/sharing/share-offsite/?url={quote(url)}",
        },
        "show_toc": len(post.toc) >= 3,
    }


# --- Pages -----------------------------------------------------------------


@page("/")
def home(
    request: Request,
    page: int = _page_param(),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if redirect := first_page_redirect(request):
        return redirect
    base = settings.public_base_url
    with db.begin():
        context = site_context(db)
        if page == 1:
            identity = context["site"]["identity"]
            featured = repository.featured(db)
            latest, total = repository.list_public(db, limit=HOME_LATEST)
            pager = Pager(1, total, HOME_LATEST, "/")
            tags = repository.tag_counts(db)[:15]
            return render(
                request,
                "home.html",
                featured=featured,
                latest=latest,
                pager=pager,
                tags=tags,
                most_liked=repository.most_liked(db),
                most_read=views.most_read(db),
                meta={"url": f"{base}/"},
                ld=[seo.website(base, identity), seo.organization(base, identity, context["site"]["social"])],
                **context,
            )
        # Later pages continue the list after the first HOME_LATEST posts.
        pager = Pager(page, 0, PER_PAGE, "/")
        offset = HOME_LATEST + (page - 2) * PER_PAGE
        latest, total = repository.list_public(db, limit=PER_PAGE, offset=offset)
        pages = 1 + max(0, math.ceil((total - HOME_LATEST) / PER_PAGE))
        if page > pages:
            raise not_found()
        pager = Pager(page, total, PER_PAGE, "/")
        pager.pages = pages
        return render(request, "latest.html", latest=latest, pager=pager, **context)


@page("/yazi/{slug}")
def post_page(
    request: Request,
    slug: str = Path(max_length=repository.SLUG_MAX, pattern=NO_NUL),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    with db.begin():
        post, moved_to = repository.public_post(db, slug)
        if moved_to:
            return RedirectResponse(f"/yazi/{moved_to}", status_code=301)
        if post is None:
            raise not_found()
        if post.slug != slug:  # opened by numeric id
            return RedirectResponse(f"/yazi/{post.slug}", status_code=301)
        older, newer = repository.adjacent(db, post)
        context = site_context(db)
        close_after = context["site"]["comments"]["close_after_days"]
        base = settings.public_base_url
        site_name = context["site"]["identity"]["title"]
        image, image_alt, width, height = seo.post_image(base, post, site_name)
        avatar = _avatar_url(post.author) if post.author else None
        meta = {
            "type": "article",
            "title": post.meta_title or post.title,
            "url": post.canonical_url or f"{base}/yazi/{post.slug}",
            "image": image,
            "image_alt": image_alt,
            "image_size": (width, height),
            "published": post.published_at.isoformat() if post.published_at else None,
            "modified": (post.content_updated_at or post.published_at).isoformat() if post.published_at else None,
            "section": post.category.name,
            "tags": [t.name for t in post.tags],
        }
        ld = [
            seo.blog_posting(base, post, image, site_name, avatar),
            seo.breadcrumbs(
                base, [(post.category.name, f"/kategori/{post.category.slug}"), (post.title, f"/yazi/{post.slug}")]
            ),
        ]
        return render(
            request,
            "post.html",
            related=repository.related(db, post),
            older=older,
            newer=newer,
            robots=NOINDEX if post.noindex else None,
            threads=comments.public_threads(db, post.id),
            comments_open=comments.comments_open(post, close_after),
            comment_form_token=comment_form_token(settings.secret_key, int(time.time())),
            bot_site_key=request.app.state.bot_check.site_key,
            meta=meta,
            ld=ld,
            **_post_context(post, settings),
            **context,
        )


@page("/onizleme/{token}")
def preview_page(
    request: Request,
    token: str = Path(max_length=120, pattern=r"^[0-9]+\.[0-9]+\.[A-Za-z0-9_=-]+$"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """A post shared from the panel with a preview link, in whatever status it is."""
    post_id = read_preview_token(settings.secret_key, token, time.time())
    with db.begin():
        post = db.get(Post, post_id) if post_id else None
        context = site_context(db)
        if post is None or post.deleted_at is not None:
            response = render(request, "errors/preview.html", status_code=404, robots=NOINDEX, **context)
        else:
            response = render(
                request,
                "post.html",
                preview=True,
                related=[],
                robots=NOINDEX,
                **_post_context(post, settings),
                **context,
            )
    response.headers["Cache-Control"] = "no-store"
    return response


@page("/kategori/{slug}")
def category_page(
    request: Request,
    slug: str = _slug_path(),
    page: int = _page_param(),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if redirect := first_page_redirect(request):
        return redirect
    base = settings.public_base_url
    with db.begin():
        category = db.scalar(select(Category).where(Category.slug == slug))
        if category is None:
            raise not_found()
        posts, pager = _listing(db, page, f"/kategori/{slug}", category=slug)
        context = site_context(db)
        site_name = context["site"]["identity"]["title"]
        path = pager.url(pager.page)
        description = category.meta_description or category.description or context["site"]["identity"]["description"]
        return render(
            request,
            "category.html",
            category=category,
            posts=posts,
            pager=pager,
            meta={
                "url": f"{base}{path}",
                "image": seo.category_image(base, category, site_name),
                "image_alt": category.name,
            },
            feed=(f"{category.name} | {site_name}", f"/kategori/{slug}/rss.xml"),
            ld=[
                seo.collection(base, path, category.name, description, posts),
                seo.breadcrumbs(base, [(category.name, f"/kategori/{slug}")]),
            ],
            **context,
        )


@page("/etiket/{slug}")
def tag_page(
    request: Request,
    slug: str = _slug_path(),
    page: int = _page_param(),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if redirect := first_page_redirect(request):
        return redirect
    with db.begin():
        tag = db.scalar(select(Tag).where(Tag.slug == slug))
        if tag is None:
            raise not_found()
        posts, pager = _listing(db, page, f"/etiket/{slug}", tag=slug)
        if not posts:
            raise not_found()
        return render(
            request,
            "tag.html",
            tag=tag,
            posts=posts,
            pager=pager,
            robots="noindex, follow" if pager.total < MIN_TAG_POSTS else None,
            meta={"url": f"{settings.public_base_url}{pager.url(pager.page)}"},
            ld=[seo.breadcrumbs(settings.public_base_url, [(f"#{tag.name}", f"/etiket/{slug}")])],
            **site_context(db),
        )


@page("/yazar/{username}")
def author_page(
    request: Request,
    username: str = Path(max_length=60, pattern=r"^[A-Za-z0-9._-]+$"),
    page: int = _page_param(),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if redirect := first_page_redirect(request):
        return redirect
    base = settings.public_base_url
    with db.begin():
        author = repository.public_author(db, username)
        if author is None:
            raise not_found()
        posts, pager = _listing(db, page, f"/yazar/{author.username}", author=author.username)
        return render(
            request,
            "author.html",
            author=author,
            avatar=_avatar_url(author),
            posts=posts,
            pager=pager,
            meta={"type": "profile", "url": f"{base}{pager.url(pager.page)}"},
            ld=[
                {
                    **seo.person(base, author, _avatar_url(author)),
                    "mainEntityOfPage": f"{base}/yazar/{author.username}",
                },
                seo.breadcrumbs(base, [(author.display_name, f"/yazar/{author.username}")]),
            ],
            **site_context(db),
        )


@page("/ara")
def search_page(
    request: Request,
    q: str = Query(default="", max_length=100, pattern=NO_NUL),
    page: int = _page_param(),
    db: Session = Depends(get_db),
):
    if redirect := first_page_redirect(request):
        return redirect
    q = " ".join(q.split())
    with db.begin():
        context = site_context(db)
        if not q:
            return render(request, "search.html", q="", posts=[], pager=None, robots=NOINDEX, **context)
        posts, pager = _listing(db, page, "/ara", {"q": q}, q=q)
        snippets = {k: highlight(v) for k, v in repository.search_snippets(db, q, [p.id for p in posts]).items()}
        suggestions = [] if posts else repository.list_public(db, limit=4)[0]
        return render(
            request,
            "search.html",
            q=q,
            posts=posts,
            pager=pager,
            snippets=snippets,
            suggestions=suggestions,
            robots=NOINDEX,  # result pages are endless near-duplicates
            **context,
        )


@page("/arsiv")
def archive_page(request: Request, db: Session = Depends(get_db)):
    with db.begin():
        years: list[dict[str, Any]] = []
        for published_at, slug, title in repository.archive(db):
            day = published_at.astimezone(ISTANBUL).date()
            if not years or years[-1]["year"] != day.year:
                years.append({"year": day.year, "months": []})
            months = years[-1]["months"]
            if not months or months[-1]["month"] != day.month:
                months.append({"month": day.month, "name": MONTHS[day.month - 1], "posts": []})
            months[-1]["posts"].append({"slug": slug, "title": title, "date": day})
        return render(
            request,
            "archive.html",
            years=years,
            ld=[seo.breadcrumbs(request.app.state.templates.env.globals["base_url"], [("Arşiv", "/arsiv")])],
            **site_context(db),
        )


@page("/rastgele")
def random_post(db: Session = Depends(get_db)):
    with db.begin():
        slug = repository.random_slug(db)
    response = RedirectResponse(f"/yazi/{slug}" if slug else "/", status_code=302)
    response.headers["Cache-Control"] = "no-store"
    return response


# --- Old addresses ---------------------------------------------------------


@page("/article.html")
def old_article_page(
    id: str | None = Query(default=None, max_length=repository.SLUG_MAX, pattern=NO_NUL),
    slug: str | None = Query(default=None, max_length=repository.SLUG_MAX, pattern=NO_NUL),
    onizleme: str | None = Query(default=None, max_length=120, pattern=r"^[0-9]+\.[0-9]+\.[A-Za-z0-9_=-]+$"),
    db: Session = Depends(get_db),
):
    """The client-rendered site's article URL (`article.html?id=…`), moved to /yazi/…"""
    if onizleme:
        return RedirectResponse(f"/onizleme/{onizleme}", status_code=301)
    wanted = id or slug
    if not wanted:
        raise not_found()
    with db.begin():
        post, moved_to = repository.public_post(db, wanted)
    if post is None and moved_to is None:
        raise not_found()
    return RedirectResponse(f"/yazi/{post.slug if post else moved_to}", status_code=301)


@page("/index.html")
def old_home():
    return RedirectResponse("/", status_code=301)


# --- Static pages (last: a catch-all for one path segment) -----------------


@page("/{slug}")
def static_page(request: Request, slug: str = _slug_path(), db: Session = Depends(get_db)):
    with db.begin():
        page = db.scalar(select(Page).where(Page.slug == slug))
        if page is None:
            raise not_found()
        base = request.app.state.templates.env.globals["base_url"]
        return render(
            request,
            "page.html",
            page=page,
            ld=[seo.breadcrumbs(base, [(page.title, f"/{page.slug}")])],
            **site_context(db),
        )
