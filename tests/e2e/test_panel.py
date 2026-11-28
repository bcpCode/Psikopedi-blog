"""End-to-end: the built admin panel in a real browser (Playwright, headless Chromium).

Needs the panel built (`cd panel && npm ci && npm run build`) and Playwright's
browser (`python -m playwright install chromium`); skipped otherwise. Run
alone with `pytest -m e2e`.
"""

import datetime as dt
import socket
import threading
import time

import pytest
import uvicorn
from PIL import Image

from backend.main import create_app
from backend.routers.panel import PANEL_DIST

from ..conftest import make_settings, totp_code

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not (PANEL_DIST / "index.html").is_file(), reason="panel is not built"),
]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(make_client, tmp_path):
    """The app on a real port (browsers need one), with seeded data."""
    make_client()  # cleans and seeds the database
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    app = create_app(make_settings(public_base_url=base, session_cookie_secure=False, media_root=tmp_path / "media"))
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield base
    srv.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            base_url=server, locale="tr-TR", timezone_id="Europe/Istanbul", viewport={"width": 1280, "height": 900}
        )
        tab = context.new_page()
        errors: list[str] = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        yield tab
        browser.close()
        assert not errors, errors  # no uncaught JavaScript errors anywhere in the flow


def _photo(path, color) -> str:
    Image.new("RGB", (1600, 1000), color).save(path, "JPEG")
    return str(path)


def _sign_in(page, member):
    page.goto("/panel/")
    page.get_by_label("E-posta").fill(member.email)
    page.get_by_label("Parola").fill(member.password)
    page.get_by_role("button", name="Giriş yap").click()
    page.get_by_label("Kod").fill(totp_code(member.totp_secret))
    page.get_by_role("button", name="Doğrula").click()
    page.get_by_role("heading", name="Merhaba").wait_for()


def _insert_image(page, file_path, align, size, alt, caption):
    figures = page.locator(".ed-figure")
    before = figures.count()
    page.get_by_role("button", name="Kütüphaneden görsel").click()
    page.locator("dialog input[type=file]").set_input_files(file_path)
    page.locator("dialog[open]").wait_for(state="detached")  # closes once uploaded and inserted
    figure = figures.nth(before)
    figure.wait_for()
    # Click once the picture has its size; before that the click can miss the figure.
    figure.locator("img").evaluate("img => img.complete || new Promise(done => img.addEventListener('load', done))")
    tools = figure.locator(".ed-figure-tools")
    # The first click on the first inserted image sometimes does not select it (KNOWN_ISSUES K17).
    for _ in range(4):
        if tools.is_visible():
            break
        figure.click()
        try:
            tools.wait_for(timeout=1500)
        except playwright.TimeoutError:
            continue
    tools.get_by_role("button", name=align, exact=True).click()
    tools.get_by_role("button", name=size, exact=True).click()
    tools.get_by_label("Alt metin").fill(alt)
    tools.get_by_label("Altyazı").fill(caption)


def test_write_preview_and_schedule_a_post_with_two_images(page, server, make_member, tmp_path):
    """The plan's scenario: two captioned images (left, full width), preview, checklist, schedule for 09:00 tomorrow."""
    editor = make_member("editor")
    _sign_in(page, editor)

    page.get_by_role("link", name="+ Yeni yazı").first.click()
    page.get_by_label("Başlık", exact=True).fill("Uçtan Uca Görselli Yazı")
    page.get_by_label("Özet").fill(
        "Panelin tarayıcıda baştan sona denendiği, iki görselli ve zamanlanmış bir deneme yazısı."
    )
    body = page.get_by_label("Yazının metni")
    body.click()
    page.get_by_label("Paragraf türü").select_option("h2")
    page.keyboard.type("Giriş")
    page.keyboard.press("Enter")
    page.keyboard.type("Bu yazı Playwright testinde yazıldı.")
    page.get_by_label("Açıklama (aramada görünen iki satır)").fill(
        "Panelde iki görselle yazılıp zamanlanan deneme yazısı."
    )

    _insert_image(
        page, _photo(tmp_path / "a.jpg", (200, 90, 60)), "Sola", "Küçük", "Turuncu bir yüzey", "Sola yaslanmış görsel"
    )
    body.press("End")
    _insert_image(
        page, _photo(tmp_path / "b.jpg", (60, 90, 200)), "Ortaya", "Tam", "Mavi bir yüzey", "Tam genişlikte görsel"
    )

    page.get_by_role("button", name="Kaydet", exact=True).click()
    page.get_by_text("Kaydedildi").wait_for()
    page.get_by_text("Yayına hazır ✓").wait_for()

    # Preview in an iframe, the way readers will see it.
    page.get_by_role("button", name="Önizle / paylaş").click()
    frame = page.frame_locator("iframe.preview-frame")
    frame.get_by_role("heading", name="Uçtan Uca Görselli Yazı").wait_for()
    assert frame.locator("figure.align-left.size-small figcaption").inner_text().startswith("Sola yaslanmış")
    assert frame.locator("figure.size-full figcaption").inner_text().startswith("Tam genişlikte")
    page.keyboard.press("Escape")

    # Schedule for tomorrow 09:00, Istanbul time.
    tomorrow = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=3) + dt.timedelta(days=1)).date()
    page.get_by_role("button", name="Zamanla…").click()
    page.locator("dialog input[type=datetime-local]").fill(f"{tomorrow.isoformat()}T09:00")
    page.locator("dialog").get_by_role("button", name="Zamanla", exact=True).click()
    page.locator(".post-side .badge", has_text="Zamanlandı").wait_for()
    page.get_by_text("Yayın zamanı:").wait_for()
    assert "09:00" in page.get_by_text("Yayın zamanı:").inner_text()

    # Not public yet.
    assert page.request.get("/api/articles/uctan-uca-gorselli-yazi").status == 404


def test_publish_and_see_it_on_the_site(page, server, make_member):
    _sign_in(page, make_member("editor"))
    page.get_by_role("link", name="+ Yeni yazı").first.click()
    page.get_by_label("Başlık", exact=True).fill("Hemen Yayınlanan Yazı")
    page.get_by_label("Özet").fill(
        "Panelden yazılıp aynı anda yayınlanan ve sitede görünmesi beklenen bir deneme yazısı."
    )
    page.get_by_label("Yazının metni").click()
    page.keyboard.type("Okurlar bu cümleyi sitede görmeli.")
    page.get_by_label("Açıklama (aramada görünen iki satır)").fill("Hemen yayınlanan deneme yazısı.")
    page.get_by_role("button", name="Kaydet", exact=True).click()
    page.get_by_text("Yayına hazır ✓").wait_for()
    page.get_by_role("button", name="Yayınla", exact=True).click()
    page.locator(".post-side .badge", has_text="Yayında").wait_for()

    # Opening it again shows no unsaved changes: loading is not editing.
    page.reload()
    page.get_by_text("Yayına hazır ✓").wait_for()
    page.wait_for_timeout(500)
    assert page.locator(".save-state").count() == 0 or "Kaydedilmemiş" not in page.locator(".save-state").inner_text()

    page.goto("/article.html?id=hemen-yayinlanan-yazi")
    page.get_by_role("heading", name="Hemen Yayınlanan Yazı").wait_for()
    assert "Okurlar bu cümleyi sitede görmeli." in page.locator("[data-body]").inner_text()


def test_author_cannot_publish_but_can_submit(page, server, make_member):
    _sign_in(page, make_member("author"))
    page.get_by_role("link", name="+ Yeni yazı").first.click()
    page.get_by_label("Başlık", exact=True).fill("Yazarın Taslağı")
    page.get_by_role("button", name="Kaydet", exact=True).click()
    page.get_by_text("Kaydedildi").wait_for()
    assert page.get_by_role("button", name="Yayınla", exact=True).count() == 0
    page.get_by_role("button", name="İncelemeye gönder").click()
    page.locator(".post-side .badge", has_text="İncelemede").wait_for()
    # Authors see no team, settings or audit pages.
    nav = page.get_by_role("navigation", name="Panel menüsü")
    for hidden in ("Ekip", "Site ayarları", "Denetim kaydı", "Öne çıkanlar"):
        assert nav.get_by_role("link", name=hidden).count() == 0


def test_signed_out_panel_shows_sign_in_without_request_loops(page, server):
    page.goto("/panel/")
    page.get_by_role("heading", name="Panele giriş").wait_for()
    requests: list[str] = []
    page.on("request", lambda r: requests.append(r.url))
    page.wait_for_timeout(1500)
    assert requests == []
