"""Make the site's WOFF2 fonts from the upstream variable fonts (run by hand, rarely).

The files it writes are committed in frontend/static/fonts, so neither the app
nor CI runs this. It needs fonttools and brotli, which are not app dependencies:

    python -m venv /tmp/fontvenv && /tmp/fontvenv/bin/pip install fonttools brotli
    /tmp/fontvenv/bin/python scripts/build_fonts.py SOURCE_DIR frontend/static/fonts

SOURCE_DIR holds the variable TTFs from https://github.com/google/fonts (OFL):
ofl/inter/Inter[opsz,wght].ttf saved as Inter.ttf, ofl/rubik/Rubik[wght].ttf as Rubik.ttf.

Each font keeps only the weights the CSS uses and the characters Turkish text
needs (Basic Latin, Latin-1, ğĞ ıİ şŞ and common punctuation), so one small file
per family covers every page.
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

UNICODES = [
    *range(0x20, 0x7F),  # Basic Latin
    *range(0xA0, 0x100),  # Latin-1: ç ö ü â î û, «», ·
    0x11E, 0x11F, 0x130, 0x131, 0x15E, 0x15F,  # Ğ ğ İ ı Ş ş
    0x2013, 0x2014, 0x2018, 0x2019, 0x201A, 0x201C, 0x201D, 0x201E,  # dashes and quotes
    0x2022, 0x2026, 0x2032, 0x2033, 0x20BA, 0x2122, 0x2190, 0x2192,  # • … ′ ″ ₺ ™ ← →
]  # fmt: skip

FONTS = {
    # file: (output name, axis limits)
    "Inter.ttf": ("inter-var.woff2", {"wght": (400, 700), "opsz": None}),  # opsz pinned to its default
    "Rubik.ttf": ("rubik-var.woff2", {"wght": (500, 800)}),
}


def build(source: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (out_name, limits) in FONTS.items():
        font = TTFont(source / name)
        options = subset.Options()
        options.flavor = "woff2"
        options.layout_features = ["kern", "liga", "calt", "locl", "tnum", "case"]
        options.name_IDs = ["*"]  # keep the copyright and licence names
        options.notdef_outline = True
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=UNICODES)
        subsetter.subset(font)
        # Subset first: instancing a lazily loaded font and then subsetting it fails.
        font = instancer.instantiateVariableFont(font, limits)
        target = out_dir / out_name
        subset.save_font(font, str(target), options)
        print(f"{target}: {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(Path(sys.argv[1]), Path(sys.argv[2]))
