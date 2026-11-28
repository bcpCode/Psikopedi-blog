"""Article content: editor JSON in, safe HTML out.

The panel's editor (Tiptap/ProseMirror, goal H5) sends a JSON document. This
module renders it to HTML on the server, escaping every text value, so the
stored HTML never contains markup a writer typed by hand. The result then
passes through nh3 (an allow-list HTML sanitizer) as a second line of
defense, and the same sanitizer cleans HTML that arrives directly (imports,
API scripts).

Alongside the HTML it produces plain text (for search and reading time) and
a table of contents from the headings.
"""

import html
import re
from dataclasses import dataclass, field
from typing import Any

import nh3

from .utils import slugify

WORDS_PER_MINUTE = 200
MAX_DEPTH = 20
MAX_NODES = 20_000

# --- The sanitizer ---------------------------------------------------------

ALIGNMENTS = ("left", "center", "right", "wide")
SIZES = ("small", "medium", "large", "full")
CALLOUTS = ("info", "warning", "exercise")

TAGS = {
    "p", "br", "h2", "h3", "h4", "strong", "em", "u", "s", "code", "pre", "a",
    "ul", "ol", "li", "blockquote", "hr", "figure", "figcaption", "img",
    "table", "thead", "tbody", "tr", "th", "td", "aside", "div", "span", "picture", "source",
}  # fmt: skip
ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "srcset", "sizes", "alt", "width", "height", "loading", "decoding"},
    "source": {"srcset", "sizes", "type"},
    "h2": {"id"},
    "h3": {"id"},
    "h4": {"id"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
    "ol": {"start"},
    "div": {"data-youtube-id"},
    "aside": {"role"},
}
CLASSES = {
    "figure": {f"align-{a}" for a in ALIGNMENTS} | {f"size-{s}" for s in SIZES} | {"gallery"},
    "aside": {"callout"} | {f"callout-{c}" for c in CALLOUTS},
    "blockquote": {"pull-quote"},
    "div": {"video-embed"},
    "span": {"figure-credit"},
}
URL_SCHEMES = {"http", "https", "mailto"}


def _site_path(value: str) -> bool:
    return value.startswith("/") and not value.startswith("//") and "\\" not in value


def _only_own_images(tag: str, attribute: str, value: str) -> str | None:
    """Images come from this site only: a page cannot track readers through a third-party image."""
    if tag in ("img", "source") and attribute == "src":
        return value if _site_path(value) else None
    if tag in ("img", "source") and attribute == "srcset":
        candidates = [c.strip().split(" ")[0] for c in value.split(",") if c.strip()]
        return value if candidates and all(_site_path(c) for c in candidates) else None
    if tag == "source" and attribute == "type":
        return value if value in ("image/webp", "image/jpeg", "image/png") else None
    return value


def sanitize_html(raw: str) -> str:
    """Keep only the allowed tags, attributes, classes and URL schemes."""
    return nh3.clean(
        raw,
        tags=TAGS,
        attributes=ATTRIBUTES,
        allowed_classes=CLASSES,
        url_schemes=URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
        attribute_filter=_only_own_images,
    )


# --- Rendering the editor's JSON -------------------------------------------


class ContentError(ValueError):
    """The document has a node or attribute the site does not support."""


@dataclass
class Rendered:
    html: str
    text: str
    toc: list[dict[str, Any]] = field(default_factory=list)

    @property
    def reading_minutes(self) -> int:
        return max(1, round(len(self.text.split()) / WORDS_PER_MINUTE))


_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_SAFE_URL = re.compile(r"^(https?://|mailto:|/(?!/)|#)", re.IGNORECASE)
_SITE_IMAGE = re.compile(r"^/(?!/)[^\\]*$")

# How wide an image is shown, per size option, for the browser to pick a file.
SIZE_HINTS = {
    "small": "(max-width: 640px) 100vw, 320px",
    "medium": "(max-width: 640px) 100vw, 480px",
    "large": "(max-width: 760px) 100vw, 720px",
    "full": "100vw",
}


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


class _Renderer:
    def __init__(self, media=None) -> None:
        self.media = media  # callable: media id -> media.ImageRef | None
        self.text: list[str] = []
        self.toc: list[dict[str, Any]] = []
        self._ids: set[str] = set()
        self._nodes = 0

    def _heading_id(self, text: str) -> str:
        base = slugify(text)[:60].strip("-") or "baslik"
        slug, k = base, 2
        while slug in self._ids:
            slug, k = f"{base}-{k}", k + 1
        self._ids.add(slug)
        return slug

    def children(self, node: dict, depth: int) -> str:
        content = node.get("content", [])
        if not isinstance(content, list):
            raise ContentError("content must be a list")
        return "".join(self.node(child, depth + 1) for child in content)

    def plain(self, node: dict) -> str:
        if node.get("type") == "text":
            return str(node.get("text", ""))
        return "".join(self.plain(c) for c in node.get("content", []) if isinstance(c, dict))

    def node(self, node: Any, depth: int) -> str:
        self._nodes += 1
        if depth > MAX_DEPTH or self._nodes > MAX_NODES:
            raise ContentError("document is too large or too deeply nested")
        if not isinstance(node, dict):
            raise ContentError("every node must be an object")
        kind = node.get("type")
        attrs = node.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise ContentError("attrs must be an object")
        method = getattr(self, f"n_{kind}", None) if isinstance(kind, str) else None
        if method is None:
            raise ContentError(f"unsupported node type: {kind!r}")
        return method(node, attrs, depth)

    # Inline ----------------------------------------------------------------

    def n_text(self, node, attrs, depth) -> str:
        text = node.get("text", "")
        if not isinstance(text, str):
            raise ContentError("text must be a string")
        self.text.append(text)
        out = html.escape(text, quote=False)
        for mark in reversed(node.get("marks") or []):
            out = self.mark(mark, out)
        return out

    def mark(self, mark: Any, inner: str) -> str:
        if not isinstance(mark, dict):
            raise ContentError("marks must be objects")
        kind = mark.get("type")
        simple = {"bold": "strong", "italic": "em", "underline": "u", "strike": "s", "code": "code"}
        if kind in simple:
            tag = simple[kind]
            return f"<{tag}>{inner}</{tag}>"
        if kind == "link":
            href = str((mark.get("attrs") or {}).get("href", ""))
            if not _SAFE_URL.match(href):
                raise ContentError("links must be http(s), mailto, a site path or #anchor")
            return f'<a href="{_attr(href)}">{inner}</a>'
        raise ContentError(f"unsupported mark: {kind!r}")

    def n_hardBreak(self, node, attrs, depth) -> str:
        self.text.append("\n")
        return "<br>"

    # Blocks ----------------------------------------------------------------

    def n_doc(self, node, attrs, depth) -> str:
        return self.children(node, depth)

    def n_paragraph(self, node, attrs, depth) -> str:
        self.text.append("\n")
        return f"<p>{self.children(node, depth)}</p>"

    def n_heading(self, node, attrs, depth) -> str:
        level = attrs.get("level", 2)
        if level not in (2, 3, 4):
            raise ContentError("headings must be level 2, 3 or 4 (the title is the h1)")
        title = self.plain(node).strip()
        anchor = self._heading_id(title)
        if level in (2, 3):
            self.toc.append({"level": level, "id": anchor, "text": title})
        self.text.append("\n")
        return f'<h{level} id="{anchor}">{self.children(node, depth)}</h{level}>'

    def n_bulletList(self, node, attrs, depth) -> str:
        return f"<ul>{self.children(node, depth)}</ul>"

    def n_orderedList(self, node, attrs, depth) -> str:
        start = attrs.get("start", 1)
        if not isinstance(start, int) or not 0 < start < 10_000:
            raise ContentError("invalid list start")
        opening = "<ol>" if start == 1 else f'<ol start="{start}">'
        return f"{opening}{self.children(node, depth)}</ol>"

    def n_listItem(self, node, attrs, depth) -> str:
        return f"<li>{self.children(node, depth)}</li>"

    def n_blockquote(self, node, attrs, depth) -> str:
        return f"<blockquote>{self.children(node, depth)}</blockquote>"

    def n_pullQuote(self, node, attrs, depth) -> str:
        return f'<blockquote class="pull-quote">{self.children(node, depth)}</blockquote>'

    def n_horizontalRule(self, node, attrs, depth) -> str:
        return "<hr>"

    def n_codeBlock(self, node, attrs, depth) -> str:
        code = html.escape(self.plain(node), quote=False)
        self.text.append(self.plain(node))
        return f"<pre><code>{code}</code></pre>"

    def n_callout(self, node, attrs, depth) -> str:
        variant = attrs.get("variant", "info")
        if variant not in CALLOUTS:
            raise ContentError(f"callout variant must be one of {CALLOUTS}")
        return f'<aside class="callout callout-{variant}" role="note">{self.children(node, depth)}</aside>'

    def n_image(self, node, attrs, depth) -> str:
        align = attrs.get("align", "center")
        size = attrs.get("size", "large")
        if align not in ALIGNMENTS or size not in SIZES:
            raise ContentError("invalid image alignment or size")
        media_id = attrs.get("mediaId")
        found = self.media(str(media_id)) if media_id and self.media else None
        if media_id and found is None:
            raise ContentError("a picture in the text is not in the media library (deleted?)")
        alt = str(attrs.get("alt") or (found.alt if found else ""))
        caption = str(attrs.get("caption") or (found.caption if found else "")).strip()
        credit = str(attrs.get("credit") or (found.credit if found else "")).strip()
        if found:
            dims = f' width="{found.width}" height="{found.height}"'
            img = (
                f'<picture><source type="image/webp" srcset="{_attr(found.webp_srcset)}" sizes="{SIZE_HINTS[size]}">'
                f'<img src="{_attr(found.src)}" alt="{_attr(alt)}"{dims} loading="lazy" decoding="async"></picture>'
            )
        else:
            src = str(attrs.get("src", ""))
            if not _SITE_IMAGE.match(src):
                raise ContentError("pictures must come from the media library (or a path on this site)")
            dims = ""
            for name in ("width", "height"):
                value = attrs.get(name)
                if isinstance(value, int) and 0 < value <= 10_000:
                    dims += f' {name}="{value}"'
            img = f'<img src="{_attr(src)}" alt="{_attr(alt)}"{dims} loading="lazy" decoding="async">'
        extra = ""
        if caption or credit:
            self.text.append(f" {caption} ")
            credit_html = f' <span class="figure-credit">{html.escape(credit)}</span>' if credit else ""
            extra = f"<figcaption>{html.escape(caption)}{credit_html}</figcaption>"
        return f'<figure class="align-{align} size-{size}">{img}{extra}</figure>'

    def n_gallery(self, node, attrs, depth) -> str:
        images = node.get("content", [])
        if not (isinstance(images, list) and 2 <= len(images) <= 3):
            raise ContentError("a gallery holds two or three images")
        if any(not isinstance(i, dict) or i.get("type") != "image" for i in images):
            raise ContentError("a gallery holds only images")
        return f'<figure class="gallery">{self.children(node, depth)}</figure>'

    def n_youtube(self, node, attrs, depth) -> str:
        video = str(attrs.get("videoId", ""))
        if not _YOUTUBE_ID.match(video):
            raise ContentError("invalid YouTube video id")
        # No iframe in the stored HTML: the page swaps in a youtube-nocookie.com
        # player only when the reader clicks, so nothing loads from YouTube before.
        link = f"https://www.youtube-nocookie.com/embed/{video}"
        return f'<div class="video-embed" data-youtube-id="{video}"><a href="{link}">Videoyu izle</a></div>'

    def n_table(self, node, attrs, depth) -> str:
        return f"<table><tbody>{self.children(node, depth)}</tbody></table>"

    def n_tableRow(self, node, attrs, depth) -> str:
        return f"<tr>{self.children(node, depth)}</tr>"

    def _cell(self, tag: str, node, attrs, depth) -> str:
        spans = ""
        for name in ("colspan", "rowspan"):
            value = attrs.get(name, 1)
            if not isinstance(value, int) or not 0 < value <= 20:
                raise ContentError("invalid table span")
            if value != 1:
                spans += f' {name}="{value}"'
        return f"<{tag}{spans}>{self.children(node, depth)}</{tag}>"

    def n_tableHeader(self, node, attrs, depth) -> str:
        return self._cell("th", node, attrs, depth)

    def n_tableCell(self, node, attrs, depth) -> str:
        return self._cell("td", node, attrs, depth)


def render_document(doc: Any, media=None) -> Rendered:
    """Render editor JSON. Raises ContentError for anything unsupported.

    `media` looks up library images by id (media.resolver); without it, only
    images by site path can be rendered.
    """
    if not isinstance(doc, dict) or doc.get("type") != "doc":
        raise ContentError("the document must be an object of type 'doc'")
    r = _Renderer(media)
    out = r.node(doc, 0)
    return Rendered(html=sanitize_html(out), text=_squash("".join(r.text)), toc=r.toc)


# --- HTML that arrives directly --------------------------------------------

_HEADING = re.compile(r"<h([234])(?: id=\"[^\"]*\")?>(.*?)</h\1>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def render_html(raw: str) -> Rendered:
    """Sanitize HTML and give its headings stable ids for the table of contents."""
    clean = sanitize_html(raw)
    r = _Renderer()

    def number(match: re.Match) -> str:
        level, inner = int(match.group(1)), match.group(2)
        title = html.unescape(_TAG.sub("", inner)).strip()
        anchor = r._heading_id(title)
        if level in (2, 3):
            r.toc.append({"level": level, "id": anchor, "text": title})
        return f'<h{level} id="{anchor}">{inner}</h{level}>'

    clean = _HEADING.sub(number, clean)
    text = html.unescape(_TAG.sub(" ", clean))
    return Rendered(html=clean, text=_squash(text), toc=r.toc)
