"""The checks a post must pass before it is published or scheduled.

The panel shows the list next to the publish button; the server applies the
same list, so a post cannot skip it through the API. Errors block
publishing, warnings only inform.
"""

import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Post
from .repository import is_public

EXCERPT_MIN, EXCERPT_MAX = 50, 160


@dataclass
class Check:
    key: str
    ok: bool
    level: Literal["error", "warning"]
    message: str
    field: str  # the panel focuses this field when the check is clicked


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for child in node.get("content") or []:
            yield from _walk(child)


_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_ALT = re.compile(r'\salt="([^"]*)"')
_HREF = re.compile(r'<a\b[^>]*\shref="(/[^"#?]*)(?:[?#][^"]*)?"', re.IGNORECASE)
_POST_PATH = re.compile(r"^/(?:yazi|api/articles)/([a-z0-9-]+)/?$")


def _images_without_alt(post: Post) -> int:
    if post.content_json is not None:
        missing = 0
        for node in _walk(post.content_json):
            if node.get("type") == "image":
                alt = (node.get("attrs") or {}).get("alt")
                if not (alt or "").strip() and not _library_alt(post, node):
                    missing += 1
        return missing
    return sum(1 for tag in _IMG.findall(post.content_html) if not _alt_of(tag).strip())


def _alt_of(tag: str) -> str:
    found = _ALT.search(tag)
    return found.group(1) if found else ""


def _library_alt(post: Post, node: dict) -> bool:
    """Library images fall back to their own alt text; the rendered HTML has the result."""
    media_id = (node.get("attrs") or {}).get("mediaId")
    if not media_id:
        return False
    marker = f"/media/{str(media_id).replace('-', '')}/"
    for tag in _IMG.findall(post.content_html):
        if marker in tag:
            found = _ALT.search(tag)
            return bool(found and found.group(1).strip())
    return False


def _broken_links(db: Session, post: Post) -> list[str]:
    """Links to other posts of this site that would not open for a reader."""
    wanted = {}
    for path in _HREF.findall(post.content_html):
        match = _POST_PATH.match(path)
        if match:
            wanted[match.group(1)] = path
    if not wanted:
        return []
    live = set(db.scalars(select(Post.slug).where(Post.slug.in_(wanted), is_public())))
    return sorted(path for slug, path in wanted.items() if slug not in live)


def run(db: Session, post: Post) -> list[Check]:
    excerpt = post.excerpt.strip()
    missing_alt = _images_without_alt(post)
    broken = _broken_links(db, post)
    has_h2 = any(item.get("level") == 2 for item in post.toc)
    return [
        Check("title", bool(post.title.strip()), "error", "Başlık var.", "title"),
        Check(
            "excerpt",
            EXCERPT_MIN <= len(excerpt) <= EXCERPT_MAX,
            "error",
            f"Özet {EXCERPT_MIN}–{EXCERPT_MAX} karakter (şu an {len(excerpt)}).",
            "excerpt",
        ),
        Check("body", bool(post.content_text.strip()), "error", "Yazının metni var.", "content"),
        Check(
            "alt_text",
            missing_alt == 0,
            "error",
            "Tüm görsellerin alt metni var." if not missing_alt else f"{missing_alt} görselin alt metni eksik.",
            "content",
        ),
        Check(
            "links",
            not broken,
            "error",
            "Site içi bağlantılar çalışıyor." if not broken else "Açılmayan bağlantılar: " + ", ".join(broken),
            "content",
        ),
        Check(
            "meta_description",
            bool(post.meta_description.strip()),
            "error",
            "Arama motoru açıklaması dolu.",
            "meta_description",
        ),
        Check(
            "heading",
            has_h2,
            "warning",
            "En az bir ara başlık (H2) var; uzun yazılar böyle daha kolay okunur.",
            "content",
        ),
        Check(
            "cover",
            post.cover_media_id is not None,
            "warning",
            "Kapak görseli seçildi (seçilmezse kategorinin çizimi kullanılır).",
            "cover",
        ),
    ]


def blocking(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.level == "error" and not c.ok]


def as_dicts(checks: list[Check]) -> list[dict]:
    return [asdict(c) for c in checks]
