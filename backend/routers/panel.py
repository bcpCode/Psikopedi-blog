"""Serving the admin panel (a single-page app built into panel/dist).

Built assets have content hashes in their names and are cached for good;
every other path under /panel returns index.html, and the panel's own router
takes over. Nothing here is indexed by search engines.
"""

import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import BASE_DIR

PANEL_DIST = BASE_DIR / "panel" / "dist"
router = APIRouter(include_in_schema=False)

_ASSET = re.compile(r"^assets/[A-Za-z0-9._-]+\.(js|css|woff2|svg|png)$")
_NOINDEX = {"X-Robots-Tag": "noindex, nofollow"}


def _index() -> FileResponse:
    index = PANEL_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="The panel is not built (cd panel && npm ci && npm run build).")
    # Always revalidated, so a new deploy's assets are picked up at once.
    return FileResponse(index, media_type="text/html", headers={**_NOINDEX, "Cache-Control": "no-cache"})


@router.get("/panel")
@router.get("/panel/")
def panel_root():
    return _index()


@router.get("/panel/{path:path}")
def panel(path: str):
    if _ASSET.match(path):
        file = PANEL_DIST / path
        if file.is_file():
            return FileResponse(file, headers={**_NOINDEX, "Cache-Control": "public, max-age=31536000, immutable"})
        raise HTTPException(status_code=404)
    return _index()
