"""Social share images (1200x630) for pages without a photo, drawn with Pillow.

A white card with the title on the category's color, the category's drawing
beside it and the brand underneath. The drawings and fonts in backend/og are
made by scripts/build_og_images.py and scripts/build_fonts.py.
"""

import hashlib
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OG_DIR = Path(__file__).parent / "og"
WIDTH, HEIGHT = 1200, 630
INK = (31, 27, 46)
WHITE = (255, 255, 255)
CARD = (48, 48, 812, 574)  # left, top, right, bottom
PAD = 52
TITLE_SIZES = (76, 68, 60, 52, 46)
MAX_LINES = 4
LINE = 1.12
TITLE_TOP = CARD[1] + PAD + 48 + 30  # under the kicker
TITLE_BOTTOM = CARD[3] - PAD - 76  # above the brand


@lru_cache(maxsize=16)
def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(OG_DIR / name), size)


@lru_cache(maxsize=16)
def _drawing(name: str, size: int) -> Image.Image:
    path = OG_DIR / f"{name}.png"
    if not path.is_file():
        path = OG_DIR / "kisisel-gelisim.png"
    return Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)) if len(color) == 6 else (230, 220, 255)


def tr_upper(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str] | None:
    """Lines that fit `width`, or None if the text needs more than MAX_LINES."""
    lines: list[str] = []
    for word in text.split():
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(candidate, font=font) <= width:
            lines[-1] = candidate
        elif draw.textlength(word, font=font) <= width:
            lines.append(word)
        else:
            return None  # one word wider than the card at this size
        if len(lines) > MAX_LINES:
            return None
    return lines


def _title_lines(draw: ImageDraw.ImageDraw, text: str, width: int) -> tuple[list[str], ImageFont.FreeTypeFont]:
    for size in TITLE_SIZES:
        font = _font("rubik-800.ttf", size)
        lines = _wrap(draw, text, font, width)
        if lines and len(lines) * int(size * LINE) <= TITLE_BOTTOM - TITLE_TOP:
            return lines, font
    font = _font("rubik-800.ttf", TITLE_SIZES[-1])
    words, lines = text.split(), []
    for word in words:  # last resort: cut the text and end with an ellipsis
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(candidate, font=font) <= width:
            lines[-1] = candidate
        else:
            lines.append(word)
    lines = lines[: (TITLE_BOTTOM - TITLE_TOP) // int(font.size * LINE)]
    while draw.textlength(lines[-1] + "…", font=font) > width and " " in lines[-1]:
        lines[-1] = lines[-1].rsplit(" ", 1)[0]
    lines[-1] += "…"
    return lines, font


@lru_cache(maxsize=256)
def render(title: str, kicker: str, color: str, drawing: str, site_name: str) -> bytes:
    """A JPEG share image. Cached per input, so each distinct page is drawn once per process."""
    image = Image.new("RGB", (WIDTH, HEIGHT), _rgb(color))
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = CARD
    draw.rounded_rectangle((left + 12, top + 12, right + 12, bottom + 12), radius=36, fill=INK)  # hard shadow
    draw.rounded_rectangle(CARD, radius=36, fill=WHITE, outline=INK, width=6)

    art = _drawing(drawing, 360)
    image.paste(art, (right + (WIDTH - right - 360) // 2 + 6, (HEIGHT - 360) // 2), art)

    # Kicker: the category (or site) name in a pill.
    x, y = left + PAD, top + PAD
    kicker_font = _font("rubik-600.ttf", 26)
    label = tr_upper(kicker)
    pill_w = int(draw.textlength(label, font=kicker_font)) + 40
    draw.rounded_rectangle((x, y, x + pill_w, y + 48), radius=24, fill=_rgb(color), outline=INK, width=3)
    draw.text((x + 20, y + 24), label, font=kicker_font, fill=INK, anchor="lm")

    # Title.
    lines, font = _title_lines(draw, " ".join(title.split()), right - left - 2 * PAD)
    line_height = int(font.size * LINE)
    y = TITLE_TOP
    for line in lines:
        draw.text((x, y), line, font=font, fill=INK)
        y += line_height

    # Brand at the bottom of the card.
    mark = _drawing("brand", 56)
    image.paste(mark, (x - 4, bottom - PAD - 52), mark)
    draw.text((x + 62, bottom - PAD - 24), site_name, font=_font("rubik-800.ttf", 34), fill=INK, anchor="lm")

    out = BytesIO()
    image.save(out, "JPEG", quality=88, optimize=True, progressive=True)
    return out.getvalue()


# Bump when the drawing itself changes (layout, fonts, colors in this file), so share
# images cached for a year under the old ?v= address are drawn again.
DESIGN_VERSION = "1"
DEFAULT_TAGLINE = "Zihnini anlamanın en samimi hâli"


def site_tagline(identity: dict) -> str:
    """The line drawn on the site's share image: the site's tagline, or ours."""
    return identity.get("tagline") or DEFAULT_TAGLINE


def version(*parts: str) -> str:
    """Changes when anything drawn changes, so share images can be cached for a long time."""
    return hashlib.sha256("\x1f".join((DESIGN_VERSION, *parts)).encode()).hexdigest()[:12]
