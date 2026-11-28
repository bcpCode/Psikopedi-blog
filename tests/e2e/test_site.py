"""End-to-end: the public site in a real browser. Readable without JavaScript, accessible (axe), fits phones."""

import io

import pytest
from PIL import Image

from ..conftest import publishable, sign_in
from .conftest import watch

playwright = pytest.importorskip("playwright.sync_api")
axe_sync = pytest.importorskip("axe_playwright_python.sync_playwright")
pytestmark = pytest.mark.e2e

POSTS = "/api/v1/admin/posts"
# Uncaught errors and CSP violations on any page these tests open (see _browser).
PAGE_ERRORS: list[str] = []
PHONE = {"width": 375, "height": 812}
DESKTOP = {"width": 1280, "height": 900}


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1600, 1000), (90, 140, 200)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def content(server, make_client, make_member, tmp_path):
    """A published post with a cover, headings (so a table of contents), a video, tags and sources."""
    api = make_client(media_root=tmp_path / "media")
    sign_in(api, make_member("editor"))
    cover = api.post(
        "/api/v1/admin/media", files={"file": ("deniz.jpg", _photo(), "image/jpeg")}, data={"alt": "Sakin bir deniz"}
    ).json()
    doc = {
        "type": "doc",
        "content": [
            *(
                node
                for title in ("Nefesi fark et", "Dört saniye", "Her gün biraz")
                for node in (
                    {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": title}]},
                    {"type": "paragraph", "content": [{"type": "text", "text": "Uzun bir paragraf. " * 30}]},
                )
            ),
            {"type": "youtube", "attrs": {"videoId": "dQw4w9WgXcQ"}},
        ],
    }
    post = api.post(
        POSTS,
        json=publishable(
            title="Kutu Nefesi Rehberi",
            category="kaygi-ve-stres",
            content_json=doc,
            cover_media_id=cover["id"],
            tags=["Nefes"],
            sources=[{"citation": "Örnek Kaynak, 2024", "url": "https://example.org"}],
        ),
    ).json()
    published = api.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"})
    assert published.status_code == 200, published.text
    return post["slug"]


def _browser(server, *, javascript=True, viewport=DESKTOP):
    p = playwright.sync_playwright().start()
    browser = p.chromium.launch()
    context = browser.new_context(
        base_url=server, locale="tr-TR", viewport=viewport, java_script_enabled=javascript, is_mobile=viewport == PHONE
    )
    page = context.new_page()
    watch(page, PAGE_ERRORS)
    return p, browser, page


@pytest.fixture(autouse=True)
def _no_page_errors():
    PAGE_ERRORS.clear()
    yield
    assert not PAGE_ERRORS, PAGE_ERRORS


def test_the_site_works_without_javascript(server, content):
    p, browser, page = _browser(server, javascript=False)
    try:
        page.goto("/")
        page.get_by_role("link", name="Kutu Nefesi Rehberi").first.click()
        page.get_by_role("heading", level=1, name="Kutu Nefesi Rehberi").wait_for()
        assert "Uzun bir paragraf." in page.locator(".prose").inner_text()
        assert page.locator(".toc-side a").count() == 3
        assert page.get_by_role("button", name="Bağlantıyı kopyala").is_hidden()  # needs JavaScript, so hidden

        page.locator(".post-header .chip").click()
        page.get_by_role("heading", level=1, name="Kaygı & Stres").wait_for()

        page.get_by_role("link", name="Yazılarda ara").click()
        page.get_by_role("searchbox", name="Yazılarda ara").fill("nefes")
        page.get_by_role("button", name="Ara").click()
        page.get_by_role("heading", level=1, name="“nefes” için sonuçlar").wait_for()
        assert page.locator(".result-list mark").count() >= 1

        # The category menu is a <details> element: it opens without scripts.
        page.get_by_text("Kategoriler").first.click()
        page.locator(".menu-panel").get_by_role("link", name="Farkındalık").click()
        page.get_by_role("heading", level=1, name="Farkındalık").wait_for()
    finally:
        browser.close()
        p.stop()


@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_pages_have_no_serious_accessibility_problems(server, content, viewport):
    pages = ["/", f"/yazi/{content}", "/kategori/kaygi-ve-stres", "/etiket/nefes", "/ara?q=nefes", "/ara", "/arsiv"]
    pages.append("/yok-boyle-bir-sayfa")
    axe = axe_sync.Axe()
    p, browser, page = _browser(server, viewport=viewport)
    problems = []
    try:
        for url in pages:
            page.goto(url)
            violations = axe.run(page).response["violations"]
            for v in violations:
                if v["impact"] in ("serious", "critical"):
                    targets = [n["target"] for n in v["nodes"][:3]]
                    problems.append(f"{url}: {v['id']} ({v['impact']}) {v['help']} {targets}")
            # Nothing is wider than the screen (no sideways scrolling on phones).
            overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            if overflow > 0:
                problems.append(f"{url}: {overflow}px wider than the viewport")
    finally:
        browser.close()
        p.stop()
    assert not problems, "\n".join(problems)


def test_reading_conveniences(server, content):
    p, browser, page = _browser(server)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # No request to YouTube until the reader clicks; answer it locally then.
    youtube: list[str] = []
    page.route(
        "https://www.youtube-nocookie.com/**", lambda route: (youtube.append(route.request.url), route.fulfill(body=""))
    )
    try:
        page.goto(f"/yazi/{content}")
        assert page.locator("img[fetchpriority=high]").count() == 1  # the cover, for a fast LCP
        assert page.get_by_role("button", name="Bağlantıyı kopyala").is_visible()

        bar = page.locator("[data-progress]")
        before = bar.evaluate("e => e.style.transform")
        page.mouse.wheel(0, 2500)
        page.wait_for_function("b => document.querySelector('[data-progress]').style.transform !== b", arg=before)

        assert youtube == []
        page.get_by_role("button", name="Videoyu oynat (YouTube)").click()
        page.locator(".video-embed iframe").wait_for()
        assert youtube and youtube[0].startswith("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")
    finally:
        browser.close()
        p.stop()
    assert not errors, errors
