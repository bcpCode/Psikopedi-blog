"""End-to-end: a reader likes a post and leaves a comment; an editor approves it in the panel."""

import pytest

from backend.routers.panel import PANEL_DIST

from ..conftest import publishable, sign_in
from .test_panel import _sign_in

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not (PANEL_DIST / "index.html").is_file(), reason="panel is not built"),
]


@pytest.fixture
def post_slug(server, make_client, make_member):
    api = make_client()
    sign_in(api, make_member("editor"))
    post = api.post("/api/v1/admin/posts", json=publishable(title="Okurla Konuşan Yazı", category="iliskiler")).json()
    assert api.post(f"/api/v1/admin/posts/{post['id']}/transition", json={"action": "publish"}).status_code == 200
    return post["slug"]


def test_like_comment_and_moderate(page, server, post_slug, make_member):
    page.goto(f"/yazi/{post_slug}")
    like = page.get_by_role("button", name="Beğen")
    like.click()
    page.get_by_role("button", name="Beğendin").wait_for()
    assert page.locator("[data-like-count]").inner_text() == "1"
    assert like.get_attribute("aria-pressed") == "true"
    page.reload()  # the browser remembers its like; the count comes from the server
    assert page.get_by_role("button", name="Beğendin").get_attribute("aria-pressed") == "true"
    assert page.locator("[data-like-count]").inner_text() == "1"

    page.get_by_label("Takma ad").fill("Meraklı Okur")
    page.get_by_label("Yorumun").fill("Bu yazı çok işime yaradı.\nTeşekkürler!")
    page.wait_for_timeout(3200)  # the server refuses forms sent within 3 seconds of loading
    page.get_by_role("button", name="Gönder").click()
    page.get_by_text("Yorumun onaylandıktan sonra yayınlanacak.").wait_for()
    page.reload()
    assert "Bu yazı çok işime yaradı." not in page.locator("#yorumlar").inner_text()  # waiting for the team
    assert page.get_by_label("Takma ad").input_value() == "Meraklı Okur"  # remembered for next time

    # A reader who browsed, liked and commented has no cookie from this site (no consent banner needed).
    for url in ("/", "/kategori/iliskiler", "/ara?q=uyku", "/arsiv", "/yok-boyle"):
        page.goto(url)
    assert page.context.cookies() == []

    editor = make_member("editor")
    _sign_in(page, editor)
    page.get_by_role("navigation", name="Panel menüsü").get_by_role("link", name="Yorumlar").click()
    card = page.locator(".comment-card", has_text="Meraklı Okur")
    card.get_by_role("button", name="Yanıtla").click()
    card.get_by_label("Yanıtın (senin adınla yayınlanır)").fill("Ne güzel, sevindik!")
    card.get_by_role("button", name="Yanıtı yayınla").click()
    page.get_by_text("Onay bekleyen yorum yok.").wait_for()  # replying approved it

    page.goto(f"/yazi/{post_slug}")
    comments = page.locator("#yorumlar")
    comments.get_by_text("Bu yazı çok işime yaradı.").wait_for()
    assert "Ne güzel, sevindik!" in comments.inner_text()
    assert comments.locator(".comment.is-team .team-badge").text_content() == "Yazar"
    assert page.locator("#yorumlar-baslik .side-count").inner_text() == "2"
