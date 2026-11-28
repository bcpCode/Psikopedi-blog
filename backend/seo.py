"""What search engines and social networks read: Open Graph values and JSON-LD.

Pages pass `meta` (a dict) and `ld` (a list of JSON-LD objects) to base.html.
Every URL here is absolute (built from PUBLIC_BASE_URL).
"""

import datetime as dt
import json
from typing import Any

from markupsafe import Markup

from . import og
from .media import ref as media_ref
from .models import Category, Post, User

LOGO = "/static/logo.png"


def json_ld(objects: list[dict[str, Any]]) -> Markup:
    """<script type="application/ld+json"> blocks; "<" is escaped so no text can close the tag."""
    blocks = []
    for obj in objects:
        data = json.dumps({"@context": "https://schema.org", **obj}, ensure_ascii=False, separators=(",", ":"))
        data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        blocks.append(f'<script type="application/ld+json">{data}</script>')
    return Markup("\n".join(blocks))  # noqa: S704 - JSON with <, > and & escaped


def _iso(value: dt.datetime | None) -> str | None:
    return value.isoformat() if value else None


def site_image(base: str, identity: dict) -> str:
    return f"{base}/og/site.jpg?v={og.version(identity['title'], og.site_tagline(identity))}"


def post_image(base: str, post: Post, site_name: str) -> tuple[str, str, int, int]:
    """(url, alt, width, height) of the post's share image: the cover's crop, or one drawn for it."""
    if post.cover is not None:
        cover = media_ref(post.cover)
        if cover.og:
            return f"{base}{cover.og}", post.cover_alt or cover.alt, 1200, 630
    v = og.version(post.title, post.category.name, post.category.color, post.category.illustration, site_name)
    return f"{base}/og/yazi/{post.slug}.jpg?v={v}", post.title, 1200, 630


def category_image(base: str, category: Category, site_name: str) -> str:
    v = og.version(category.name, category.color, category.illustration, site_name)
    return f"{base}/og/kategori/{category.slug}.jpg?v={v}"


def organization(base: str, identity: dict, social: dict) -> dict:
    same_as = [url for url in social.values() if url]
    org = {
        "@type": "Organization",
        "@id": f"{base}/#organization",
        "name": identity["title"],
        "url": f"{base}/",
        "logo": {"@type": "ImageObject", "url": f"{base}{LOGO}", "width": 512, "height": 512},
    }
    if same_as:
        org["sameAs"] = same_as
    return org


def website(base: str, identity: dict) -> dict:
    return {
        "@type": "WebSite",
        "@id": f"{base}/#website",
        "name": identity["title"],
        "description": identity["description"],
        "url": f"{base}/",
        "inLanguage": "tr-TR",
        "publisher": {"@id": f"{base}/#organization"},
        "potentialAction": {
            "@type": "SearchAction",
            "target": {"@type": "EntryPoint", "urlTemplate": f"{base}/ara?q={{search_term_string}}"},
            "query-input": "required name=search_term_string",
        },
    }


def breadcrumbs(base: str, items: list[tuple[str, str]]) -> dict:
    """items: (name, path) after the home page."""
    trail = [("Ana sayfa", "/"), *items]
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": f"{base}{path}"}
            for i, (name, path) in enumerate(trail, start=1)
        ],
    }


def person(base: str, user: User, avatar: str | None) -> dict:
    data: dict[str, Any] = {
        "@type": "Person",
        "@id": f"{base}/yazar/{user.username}#person",
        "name": user.display_name,
        "url": f"{base}/yazar/{user.username}",
    }
    if user.bio:
        data["description"] = user.bio
    if avatar:
        data["image"] = f"{base}{avatar}"
    if user.website:
        data["sameAs"] = [user.website]
    return data


def blog_posting(base: str, post: Post, image: str, site_name: str, avatar: str | None) -> dict:
    url = f"{base}/yazi/{post.slug}"
    author: dict[str, Any] = (
        person(base, post.author, avatar)
        if post.author is not None and post.author.username
        else {"@type": "Organization", "name": site_name, "url": f"{base}/"}
    )
    data: dict[str, Any] = {
        "@type": "BlogPosting",
        "@id": f"{url}#article",
        "mainEntityOfPage": url,
        "url": url,
        "headline": post.title[:110],
        "description": post.meta_description or post.excerpt,
        "image": [image],
        "datePublished": _iso(post.published_at),
        "dateModified": _iso(post.content_updated_at or post.published_at),
        "author": author,
        "publisher": {"@id": f"{base}/#organization"},
        "inLanguage": "tr-TR",
        "articleSection": post.category.name,
        "wordCount": len(post.content_text.split()),
        "timeRequired": f"PT{post.reading_minutes}M",
    }
    if post.tags:
        data["keywords"] = [t.name for t in post.tags]
    if post.comment_count:
        data["commentCount"] = post.comment_count
    if post.like_count:
        data["interactionStatistic"] = {
            "@type": "InteractionCounter",
            "interactionType": "https://schema.org/LikeAction",
            "userInteractionCount": post.like_count,
        }
    return data


def collection(base: str, path: str, name: str, description: str, posts: list[Post]) -> dict:
    return {
        "@type": "CollectionPage",
        "url": f"{base}{path}",
        "name": name,
        "description": description,
        "inLanguage": "tr-TR",
        "isPartOf": {"@id": f"{base}/#website"},
        "mainEntity": {
            "@type": "ItemList",
            "itemListElement": [
                {"@type": "ListItem", "position": i, "url": f"{base}/yazi/{p.slug}"}
                for i, p in enumerate(posts, start=1)
            ],
        },
    }
