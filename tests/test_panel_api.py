"""Backend pieces the admin panel relies on: checklist, preview links, directory, serving /panel."""

import time

import pytest

from backend.crypto import preview_token
from backend.routers import panel

from .conftest import SECRET_KEY, publishable, sign_in

POSTS = "/api/v1/admin/posts"


def _post(client, **fields):
    res = client.post(POSTS, json={"title": "Kontrol", "category": "iliskiler", **fields})
    assert res.status_code == 201, res.text
    return res.json()


def _checks(client, post) -> dict[str, dict]:
    return {c["key"]: c for c in client.get(f"{POSTS}/{post['id']}/checklist").json()["checks"]}


# --- Publishing checklist --------------------------------------------------


def test_empty_post_fails_the_checklist_and_cannot_be_published(client, auth_headers):
    post = _post(client)
    report = client.get(f"{POSTS}/{post['id']}/checklist").json()
    assert report["ready"] is False
    failing = {c["key"] for c in report["checks"] if not c["ok"] and c["level"] == "error"}
    assert failing == {"excerpt", "body", "meta_description"}
    for action, extra in (("publish", {}), ("schedule", {"scheduled_at": "2099-01-01T09:00:00+03:00"})):
        res = client.post(f"{POSTS}/{post['id']}/transition", json={"action": action, **extra})
        assert res.status_code == 409
        assert {c["key"] for c in res.json()["detail"]["checklist"]} == failing


def test_complete_post_passes(client, auth_headers):
    post = _post(client, **publishable())
    report = client.get(f"{POSTS}/{post['id']}/checklist").json()
    assert report["ready"] is True
    warnings = {c["key"] for c in report["checks"] if not c["ok"]}
    assert warnings == {"cover"}  # no cover: a warning, the category drawing is used
    assert client.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"}).status_code == 200


@pytest.mark.parametrize("length,ok", [(49, False), (50, True), (160, True), (161, False)])
def test_excerpt_length(client, auth_headers, length, ok):
    post = _post(client, **publishable(excerpt="a" * length))
    assert _checks(client, post)["excerpt"]["ok"] is ok


def test_images_need_alt_text(client, auth_headers):
    doc = {
        "type": "doc",
        "content": [
            {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "Başlık"}]},
            {"type": "image", "attrs": {"src": "/ornek/a.jpg", "alt": ""}},
            {"type": "image", "attrs": {"src": "/ornek/b.jpg", "alt": "Açıklama"}},
        ],
    }
    post = _post(client, **publishable(content_json=doc))
    check = _checks(client, post)["alt_text"]
    assert check["ok"] is False and "1 görsel" in check["message"]
    html_post = _post(client, **publishable(content_html='<h2>B</h2><p>x</p><img src="/ornek/a.jpg">'))
    assert _checks(client, html_post)["alt_text"]["ok"] is False


def test_broken_internal_links(client, auth_headers):
    body = (
        '<h2>Kaynaklar</h2><p><a href="/yazi/kaygi-ve-uyku-iliskisi">var olan</a> '
        '<a href="/yazi/boyle-bir-yazi-yok">olmayan</a> <a href="https://example.com">dış</a></p>'
    )
    post = _post(client, **publishable(content_html=body))
    check = _checks(client, post)["links"]
    assert check["ok"] is False and "/yazi/boyle-bir-yazi-yok" in check["message"]
    assert "kaygi-ve-uyku" not in check["message"]


def test_authors_get_403_not_the_checklist(client, make_member):
    sign_in(client, make_member("author"))
    post = _post(client)
    assert client.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"}).status_code == 403


# --- Preview links ---------------------------------------------------------


def test_preview_link_shows_a_draft_to_anyone(client, auth_headers, make_client):
    post = _post(client, **publishable(title="Henüz Taslak"))
    link = client.post(f"{POSTS}/{post['id']}/preview-link").json()
    assert link["url"].startswith("https://testserver/article.html?onizleme=")
    stranger = make_client()
    res = stranger.get(f"/api/preview/{link['token']}")
    assert res.status_code == 200 and res.json()["title"] == "Henüz Taslak"
    assert res.headers["x-robots-tag"] == "noindex, nofollow"
    assert stranger.get(f"/api/articles/{post['slug']}").status_code == 404  # still not public


@pytest.mark.parametrize(
    "token",
    [
        lambda pid: preview_token(SECRET_KEY, pid, int(time.time()) - 1),  # expired
        lambda pid: preview_token("another-secret-key-that-is-long-enough", pid, int(time.time()) + 60),
        lambda pid: preview_token(SECRET_KEY, pid, int(time.time()) + 60)[:-2] + "AA",  # tampered
        lambda pid: f"{pid}.9999999999.forged",
    ],
)
def test_bad_preview_tokens(client, auth_headers, token):
    post = _post(client)
    assert client.get(f"/api/preview/{token(post['id'])}").status_code in (404, 422)


def test_preview_token_cannot_be_moved_to_another_post(client, auth_headers):
    a, b = _post(client, title="A"), _post(client, title="B")
    token = client.post(f"{POSTS}/{a['id']}/preview-link").json()["token"]
    _, expires, mac = token.split(".")
    assert client.get(f"/api/preview/{b['id']}.{expires}.{mac}").status_code == 404


def test_deleted_posts_have_no_preview(client, auth_headers):
    post = _post(client)
    token = client.post(f"{POSTS}/{post['id']}/preview-link").json()["token"]
    client.delete(f"{POSTS}/{post['id']}")
    assert client.get(f"/api/preview/{token}").status_code == 404


def test_authors_can_only_share_their_own_posts(client, make_member, make_client):
    other = make_client()
    sign_in(other, make_member("author"))
    theirs = _post(other)
    sign_in(client, make_member("author"))
    assert client.post(f"{POSTS}/{theirs['id']}/preview-link").status_code == 404


# --- Directory and filters -------------------------------------------------


def test_directory_for_editors(client, make_member):
    author = make_member("author")
    sign_in(client, make_member("editor"))
    names = client.get("/api/v1/team/directory").json()
    assert {n["display_name"] for n in names} >= {"Author 1"}
    assert all(set(n) == {"id", "display_name", "role"} for n in names)  # no e-mail addresses
    _post(client)
    assert client.get(POSTS, params={"author_id": author.id}).json() == []


def test_directory_is_closed_to_authors(client, make_member):
    sign_in(client, make_member("author"))
    assert client.get("/api/v1/team/directory").status_code == 403


# --- Serving the panel -----------------------------------------------------


def test_panel_routes_fall_back_to_index(client, tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Panel</title>", encoding="utf-8")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(panel, "PANEL_DIST", dist)

    for path in ("/panel", "/panel/", "/panel/yazilar/12", "/panel/davet"):
        res = client.get(path)
        assert res.status_code == 200 and "<title>Panel</title>" in res.text
        assert res.headers["x-robots-tag"] == "noindex, nofollow"
        assert res.headers["cache-control"] == "no-cache"
    asset = client.get("/panel/assets/index-abc123.js")
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert client.get("/panel/assets/missing.js").status_code == 404
    assert client.get("/panel/assets/../../backend/config.py").status_code in (200, 404)
    assert "SECRET" not in client.get("/panel/assets/..%2F..%2F.env").text


def test_unbuilt_panel_says_so(client, tmp_path, monkeypatch):
    monkeypatch.setattr(panel, "PANEL_DIST", tmp_path / "nothing")
    res = client.get("/panel")
    assert res.status_code == 404 and "npm run build" in res.json()["detail"]
