"""For machines: sitemap.xml, RSS feeds, robots.txt and the drawn share images.

Everything listed here goes through repository.is_public(); posts marked
noindex, or whose canonical address is elsewhere, stay out of the sitemap.
"""

import datetime as dt
from email.utils import format_datetime
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import og, repository
from ..config import Settings, get_settings
from ..database import get_db
from ..models import Category, Page, Post, Tag, User, post_tags
from ..post_schemas import SITE_NAME
from .taxonomy import current_settings

FEED_ITEMS = 20
MIN_TAG_POSTS = 2  # tag pages with fewer posts are thin content: noindex, not in the sitemap
XML = "application/xml; charset=utf-8"
RSS = "application/rss+xml; charset=utf-8"
CACHE = "public, max-age=300"

router = APIRouter(include_in_schema=False)
SECURITY_POLICY_PAGE = "guvenlik"  # default_pages.py


def _get(path: str):
    """GET and HEAD (crawlers and feed readers often check with HEAD first)."""
    return router.api_route(path, methods=["GET", "HEAD"])


def _x(text: str) -> str:
    return xml_escape(text, {'"': "&quot;"})


def _lastmod(value: dt.datetime | None) -> str:
    return f"<lastmod>{value.astimezone(dt.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}</lastmod>" if value else ""


def indexable_posts():
    """Published posts that should be listed for search engines."""
    return repository.published().where(Post.noindex.is_(False), Post.canonical_url == "")


@_get("/sitemap.xml")
def sitemap(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    base = settings.public_base_url
    with db.begin():
        posts = db.execute(
            indexable_posts()
            .with_only_columns(Post.slug, func.coalesce(Post.content_updated_at, Post.published_at))
            .order_by(Post.published_at.desc())
        ).all()
        newest = posts[0][1] if posts else None
        categories = db.execute(
            select(Category.slug, func.max(func.coalesce(Post.content_updated_at, Post.published_at)))
            .join(Post, Post.category_id == Category.id)
            .where(repository.is_public())
            .group_by(Category.id)
        ).all()
        tags = db.execute(
            select(Tag.slug, func.max(func.coalesce(Post.content_updated_at, Post.published_at)))
            .join(post_tags, post_tags.c.tag_id == Tag.id)
            .join(Post, Post.id == post_tags.c.post_id)
            .where(repository.is_public())
            .group_by(Tag.id)
            .having(func.count(Post.id) >= MIN_TAG_POSTS)
        ).all()
        authors = db.execute(
            select(User.username, func.max(Post.published_at))
            .join(Post, Post.author_id == User.id)
            .where(repository.is_public())
            .group_by(User.id)
        ).all()
        pages = db.execute(select(Page.slug, Page.updated_at)).all()

    urls = [
        f"<url><loc>{_x(base)}/</loc>{_lastmod(newest)}</url>",
        f"<url><loc>{_x(base)}/arsiv</loc>{_lastmod(newest)}</url>",
    ]
    urls += [f"<url><loc>{_x(base)}/yazi/{_x(slug)}</loc>{_lastmod(when)}</url>" for slug, when in posts]
    urls += [f"<url><loc>{_x(base)}/kategori/{_x(slug)}</loc>{_lastmod(when)}</url>" for slug, when in categories]
    urls += [f"<url><loc>{_x(base)}/etiket/{_x(slug)}</loc>{_lastmod(when)}</url>" for slug, when in tags]
    urls += [f"<url><loc>{_x(base)}/yazar/{_x(name)}</loc>{_lastmod(when)}</url>" for name, when in authors]
    urls += [f"<url><loc>{_x(base)}/{_x(slug)}</loc>{_lastmod(when)}</url>" for slug, when in pages]
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"
    )
    return Response(body, media_type=XML, headers={"Cache-Control": CACHE})


def _rss(settings: Settings, db: Session, title: str, path: str, description: str, posts: list[Post]) -> Response:
    base = settings.public_base_url
    items = []
    for post in posts:
        url = f"{base}/yazi/{post.slug}"
        author = post.author.display_name if post.author else SITE_NAME
        items.append(
            "<item>"
            f"<title>{_x(post.title)}</title>"
            f"<link>{_x(url)}</link>"
            f'<guid isPermaLink="true">{_x(url)}</guid>'
            f"<pubDate>{format_datetime(post.published_at or post.created_at)}</pubDate>"
            f"<dc:creator>{_x(author)}</dc:creator>"
            f"<category>{_x(post.category.name)}</category>"
            f"<description>{_x(post.excerpt or post.meta_description)}</description>"
            "</item>"
        )
    newest = posts[0].published_at if posts else None
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        "<channel>"
        f"<title>{_x(title)}</title>"
        f"<link>{_x(base)}{_x(path)}</link>"
        f"<description>{_x(description)}</description>"
        "<language>tr</language>"
        f'<atom:link href="{_x(base)}{_x(path)}rss.xml" rel="self" type="application/rss+xml"/>'
        + (f"<lastBuildDate>{format_datetime(newest)}</lastBuildDate>" if newest else "")
        + "".join(items)
        + "</channel>\n</rss>\n"
    )
    return Response(body, media_type=RSS, headers={"Cache-Control": CACHE})


@_get("/rss.xml")
def site_feed(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    with db.begin():
        identity = current_settings(db)["identity"]
        posts = list(db.scalars(indexable_posts().order_by(Post.published_at.desc()).limit(FEED_ITEMS)).unique())
        return _rss(settings, db, identity["title"], "/", identity["description"], posts)


@_get("/kategori/{slug}/rss.xml")
def category_feed(
    slug: str = Path(max_length=60, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    with db.begin():
        category = db.scalar(select(Category).where(Category.slug == slug))
        if category is None:
            return Response(status_code=404)
        identity = current_settings(db)["identity"]
        posts = list(
            db.scalars(
                indexable_posts()
                .where(Post.category_id == category.id)
                .order_by(Post.published_at.desc())
                .limit(FEED_ITEMS)
            ).unique()
        )
        description = category.description or f"{identity['title']}: {category.name}"
        return _rss(settings, db, f"{category.name} | {identity['title']}", f"/kategori/{slug}/", description, posts)


@_get("/robots.txt")
def robots(settings: Settings = Depends(get_settings)):
    if settings.environment == "staging":
        # A public copy that must never be indexed (it also sends X-Robots-Tag: noindex).
        # Local and test sites are not reachable from the internet, so they show the real
        # rules: that is what Lighthouse and the tests check.
        body = "User-agent: *\nDisallow: /\n"
    else:
        body = (
            "User-agent: *\n"
            "Disallow: /panel\n"
            "Disallow: /api/\n"
            "Disallow: /ara\n"
            "Disallow: /onizleme/\n"
            "Disallow: /rastgele\n"
            f"\nSitemap: {settings.public_base_url}/sitemap.xml\n"
        )
    return Response(body, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=3600"})


@_get("/.well-known/security.txt")
def security_txt(settings: Settings = Depends(get_settings), db: Session = Depends(get_db)):
    """Where to report a security problem (RFC 9116). Served only when SECURITY_CONTACT is set."""
    contact = settings.security_contact.strip()
    if not contact:
        raise HTTPException(status_code=404)
    if not contact.startswith(("mailto:", "https://")):
        contact = f"mailto:{contact}"
    base = settings.public_base_url
    # Six months ahead: RFC 9116 wants a date under a year away, re-read by whoever reports.
    expires = (dt.datetime.now(dt.UTC) + dt.timedelta(days=182)).replace(hour=0, minute=0, second=0, microsecond=0)
    lines = [
        f"Contact: {contact}",
        f"Expires: {expires.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "Preferred-Languages: tr, en",
        f"Canonical: {base}/.well-known/security.txt",
    ]
    with db.begin():
        if db.scalar(select(Page.id).where(Page.slug == SECURITY_POLICY_PAGE)):
            lines.append(f"Policy: {base}/{SECURITY_POLICY_PAGE}")
    body = "\n".join(lines) + "\n"
    return Response(body, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})


# --- Share images ------------------------------------------------------------


def _image(data: bytes, versioned: bool) -> Response:
    cache = "public, max-age=31536000, immutable" if versioned else "public, max-age=3600"
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": cache})


@_get("/og/site.jpg")
def site_image(v: str | None = Query(default=None, max_length=20), db: Session = Depends(get_db)):
    with db.begin():
        identity = current_settings(db)["identity"]
    tagline = og.site_tagline(identity)
    return _image(og.render(tagline, identity["title"], "#ffd23f", "hero", identity["title"]), bool(v))


@_get("/og/yazi/{slug}.jpg")
def post_image(
    slug: str = Path(max_length=repository.SLUG_MAX, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"),
    v: str | None = Query(default=None, max_length=20),
    db: Session = Depends(get_db),
):
    with db.begin():
        post = db.scalar(repository.published().where(Post.slug == slug))
        if post is None:
            return Response(status_code=404)
        site_name = current_settings(db)["identity"]["title"]
        args = (post.title, post.category.name, post.category.color, post.category.illustration, site_name)
    return _image(og.render(*args), bool(v))


@_get("/og/kategori/{slug}.jpg")
def category_image(
    slug: str = Path(max_length=60, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"),
    v: str | None = Query(default=None, max_length=20),
    db: Session = Depends(get_db),
):
    with db.begin():
        category = db.scalar(select(Category).where(Category.slug == slug))
        if category is None:
            return Response(status_code=404)
        site_name = current_settings(db)["identity"]["title"]
        args = (category.name, "Kategori", category.color, category.illustration, site_name)
    return _image(og.render(*args), bool(v))
