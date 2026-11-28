"""Server-rendered pages: the Jinja environment, static assets and template helpers.

Static files live in frontend/static and are served at /static. Their URLs
carry a content hash (`?v=…`, or in the file name for the CSS bundle), so
browsers may cache them for a year and still pick up every change.

The CSS is written as several files (tokens, base, components, pages) and
served as one bundle; there are too few files to need a bundler.
"""

import datetime as dt
import hashlib
import re
from functools import cache
from pathlib import Path
from typing import Any

from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.types import Scope

from .comments import render as comment_html
from .config import BASE_DIR
from .media import ref as media_ref
from .seo import site_image

STATIC_DIR = BASE_DIR / "frontend" / "static"
TEMPLATE_DIR = Path(__file__).parent / "templates"
CSS_PARTS = ("tokens.css", "base.css", "components.css", "pages.css")
IMMUTABLE = "public, max-age=31536000, immutable"
_STATIC_URL = re.compile(r"""url\(["']?/static/([^"')?]+)["']?\)""")

# Turkey has used UTC+3 all year since 2016 (zoneinfo needs tzdata on Windows).
ISTANBUL = dt.timezone(dt.timedelta(hours=3))
MONTHS = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)  # fmt: skip


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def minify_css(css: str) -> str:
    """Drop comments and layout whitespace. Our CSS has no strings where that would matter."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};,>])\s*", r"\1", css)
    return css.replace(";}", "}").strip()


class Assets:
    """Hashed URLs for static files. `reload` re-reads files on every call (development)."""

    def __init__(self, root: Path = STATIC_DIR, *, reload: bool = False) -> None:
        self.root = root
        self.reload = reload
        self._versions: dict[str, str] = {}
        self._css: tuple[str, bytes] | None = None

    def url(self, path: str) -> str:
        version = None if self.reload else self._versions.get(path)
        if version is None:
            version = self._versions[path] = _digest((self.root / path).read_bytes())
        return f"/static/{path}?v={version}"

    def css_bundle(self) -> tuple[str, bytes]:
        """(file name with hash, contents) of all CSS parts joined in order."""
        if self._css is None or self.reload:
            css = "\n".join((self.root / "css" / part).read_text(encoding="utf-8") for part in CSS_PARTS)
            # url(/static/…) in the CSS gets the same hashed URL the templates use (fonts are preloaded).
            css = _STATIC_URL.sub(lambda m: f'url("{self.url(m.group(1))}")', css)
            body = minify_css(css).encode()
            self._css = (f"site.{_digest(body)}.css", body)
        return self._css

    def css_url(self) -> str:
        return f"/static/{self.css_bundle()[0]}"


class CachedStaticFiles(StaticFiles):
    """Static files; long-lived caching when the URL names a version (`?v=`)."""

    async def get_response(self, path: str, scope: Scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            versioned = b"v=" in scope.get("query_string", b"")
            response.headers["Cache-Control"] = IMMUTABLE if versioned else "public, max-age=3600"
        return response


@cache
def _illustration(name: str) -> str:
    return (TEMPLATE_DIR / "illustrations" / f"{name}.svg").read_text(encoding="utf-8").strip()


ILLUSTRATION_NAMES = frozenset(p.stem for p in (TEMPLATE_DIR / "illustrations").glob("*.svg"))


def illustration(name: str | None) -> Markup:
    """One of the blog's own drawings as inline SVG (static files from this repository)."""
    if name not in ILLUSTRATION_NAMES:
        name = "kisisel-gelisim"
    return Markup(_illustration(name))  # noqa: S704 - trusted files, never user input


def local(value: dt.datetime | dt.date | None) -> dt.date | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.astimezone(ISTANBUL).date()
    return value


def date_tr(value: dt.datetime | dt.date | None) -> str:
    day = local(value)
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}" if day else ""


def iso_date(value: dt.datetime | dt.date | None) -> str:
    day = local(value)
    return day.isoformat() if day else ""


def image(media) -> Any:
    return media_ref(media) if media is not None else None


def current_year() -> int:
    return dt.datetime.now(ISTANBUL).year


FOCAL_STEP = 5  # percent; components.css has a class for every step


def focal_classes(focal_x: float, focal_y: float) -> str:
    """Classes placing an image's focal point (0..1 each way), to the nearest 5 %.

    The CSP refuses style attributes, so `object-position` comes from fixed classes.
    """

    def step(value: float) -> int:
        return round(min(max(value, 0.0), 1.0) * 100 / FOCAL_STEP) * FOCAL_STEP

    return f"fx-{step(focal_x)} fy-{step(focal_y)}"


def make_templates(assets: Assets, base_url: str) -> Jinja2Templates:
    templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
    env = templates.env
    env.trim_blocks = True
    env.lstrip_blocks = True
    env.globals.update(
        asset=assets.url,
        css_url=assets.css_url,
        illustration=illustration,
        image=image,
        focal_classes=focal_classes,
        current_year=current_year,
        base_url=base_url,
        share_image=lambda identity: site_image(base_url, identity),
    )
    env.filters.update(date_tr=date_tr, iso_date=iso_date, comment_html=comment_html)
    return templates
