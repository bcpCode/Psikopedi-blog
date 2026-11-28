"""Render the blog's SVG drawings to PNGs for social images and the logo (run by hand, rarely).

The outputs are committed: backend/og/*.png (transparent, used by backend/og.py
to compose 1200x630 images with Pillow) and frontend/static/logo.png and
apple-touch-icon.png. Needs Playwright's Chromium (a dev dependency):

    python scripts/build_og_images.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DRAWINGS = ROOT / "backend" / "templates" / "illustrations"
OG_DIR = ROOT / "backend" / "og"
STATIC = ROOT / "frontend" / "static"

SIZES = {"brand": 120, "hero": 560}  # every other drawing: 440
LOGO = """
<div style="width:{size}px;height:{size}px;display:grid;place-items:center;background:#ffd23f;
            border:{line}px solid #1f1b2e;border-radius:{radius}px;box-sizing:border-box">
  <div style="width:72%;height:72%">{svg}</div>
</div>"""


def main() -> None:
    OG_DIR.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=1)
        for svg_file in sorted(DRAWINGS.glob("*.svg")):
            size = SIZES.get(svg_file.stem, 440)
            svg = svg_file.read_text(encoding="utf-8")
            page.set_viewport_size({"width": size, "height": size})
            page.set_content(
                f'<body style="margin:0;background:transparent"><div style="width:{size}px;height:{size}px">{svg}</div></body>'
            )
            page.locator("div").first.screenshot(path=OG_DIR / f"{svg_file.stem}.png", omit_background=True)
            print(OG_DIR / f"{svg_file.stem}.png")
        brand = (DRAWINGS / "brand.svg").read_text(encoding="utf-8")
        for name, size in (("logo.png", 512), ("apple-touch-icon.png", 180)):
            page.set_viewport_size({"width": size, "height": size})
            html = LOGO.format(size=size, line=max(4, size // 40), radius=size // 5, svg=brand)
            page.set_content(f'<body style="margin:0;background:transparent">{html}</body>')
            page.locator("div").first.screenshot(path=STATIC / name, omit_background=name == "logo.png")
            print(STATIC / name)
        browser.close()


if __name__ == "__main__":
    main()
