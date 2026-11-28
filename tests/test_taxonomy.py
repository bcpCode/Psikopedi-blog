"""Categories, tags, static pages, site settings and the public read API around them."""

import pytest

from .conftest import publishable, sign_in

ADMIN = "/api/v1/admin"


def _post(client, **fields):
    res = client.post(
        f"{ADMIN}/posts", json=publishable(**{"title": "Etiketli Yazı", "category": "iliskiler", **fields})
    )
    assert res.status_code == 201, res.text
    post = res.json()
    published = client.post(f"{ADMIN}/posts/{post['id']}/transition", json={"action": "publish"})
    assert published.status_code == 200, published.text
    return post


# --- Turkish search --------------------------------------------------------


@pytest.mark.parametrize("q", ["kaygi", "KAYGI", "Kaygı", "kaygılar", "kaygıların", "uyku", "ilişkiler"])
def test_turkish_search_finds_the_article(client, q):
    slugs = [a["slug"] for a in client.get("/api/articles", params={"q": q}).json()]
    assert "kaygi-ve-uyku-iliskisi" in slugs, (q, slugs)


def test_search_ranks_title_matches_first(client):
    slugs = [a["slug"] for a in client.get("/api/articles", params={"q": "kaygı"}).json()]
    assert slugs[0] in ("kaygi-ve-uyku-iliskisi", "kaygi-bir-alarm-sistemidir")


def test_search_tolerates_a_typo_in_the_title(client):
    slugs = [a["slug"] for a in client.get("/api/articles", params={"q": "sinir koymk"}).json()]
    assert "sinir-koymak-sevgisizlik-degildir" in slugs


def test_search_without_matches(client):
    res = client.get("/api/articles", params={"q": "zxqwv"})
    assert res.json() == [] and res.headers["X-Total-Count"] == "0"
    assert client.get("/api/articles", params={"q": "ve"}).status_code == 200  # stop words only


def test_filter_by_tag_and_author(client, auth_headers, editor):
    post = _post(client, tags=["Uyku Düzeni"])
    assert [a["slug"] for a in client.get("/api/articles", params={"tag": "uyku-duzeni"}).json()] == [post["slug"]]
    by_author = client.get("/api/articles", params={"author": editor.username}).json()
    assert [a["slug"] for a in by_author] == [post["slug"]]
    tags = client.get("/api/tags").json()
    assert tags == [{"slug": "uyku-duzeni", "name": "Uyku Düzeni", "id": tags[0]["id"], "count": 1}]


def test_article_detail_has_the_new_fields(client, auth_headers):
    post = _post(
        client,
        content_html="<h2>Bir</h2><p>Metin</p><h3>İki</h3>",
        sources=[{"citation": "Neff, K. (2011). Self-Compassion.", "url": "https://self-compassion.org"}],
        meta_description="Kısa açıklama",
    )
    detail = client.get(f"/api/articles/{post['slug']}").json()
    assert [t["id"] for t in detail["toc"]] == ["bir", "iki"]
    assert detail["sources"][0]["citation"].startswith("Neff")
    assert detail["author_info"]["name"] == "Editor 1"
    assert detail["meta_description"] == "Kısa açıklama"
    assert detail["content"].startswith('<h2 id="bir">')


def test_related_articles(client):
    related = client.get("/api/articles/kaygi-bir-alarm-sistemidir/related").json()
    assert related and all(a["category"] == "kaygi-ve-stres" for a in related)
    assert "kaygi-bir-alarm-sistemidir" not in [a["slug"] for a in related]


# --- Categories ------------------------------------------------------------


def test_categories_come_from_the_table(client):
    cats = client.get("/api/categories").json()
    assert [c["slug"] for c in cats] == [
        "kaygi-ve-stres",
        "kisisel-gelisim",
        "iliskiler",
        "uyku-ve-beden",
        "farkindalik",
    ]
    assert cats[0]["color"] == "#dfe7ff" and cats[0]["illustration"] == "kaygi-ve-stres"


def test_editors_manage_categories(client, auth_headers):
    created = client.post(f"{ADMIN}/categories", json={"name": "Çocuk Gelişimi", "color": "#ffe4cc", "sort_order": 6})
    assert created.status_code == 201 and created.json()["slug"] == "cocuk-gelisimi"
    cat_id = created.json()["id"]
    assert client.post(f"{ADMIN}/categories", json={"name": "Çocuk Gelişimi"}).status_code == 409
    patched = client.patch(
        f"{ADMIN}/categories/{cat_id}", json={"description": "Ebeveynler için", "illustration": "iliskiler"}
    )
    assert patched.json()["description"] == "Ebeveynler için"
    assert client.patch(f"{ADMIN}/categories/{cat_id}", json={"color": "red"}).status_code == 422
    assert client.patch(f"{ADMIN}/categories/{cat_id}", json={"illustration": "unicorn"}).status_code == 422

    _post(client, category="cocuk-gelisimi")
    assert client.delete(f"{ADMIN}/categories/{cat_id}").status_code == 409  # still has posts
    assert client.delete(f"{ADMIN}/categories/{client.get('/api/categories').json()[0]['id']}").status_code == 409


def test_empty_category_can_be_deleted(client, auth_headers):
    cat = client.post(f"{ADMIN}/categories", json={"name": "Geçici"}).json()
    assert client.delete(f"{ADMIN}/categories/{cat['id']}").status_code == 204


@pytest.mark.parametrize(
    "method,path",
    [
        ("post", f"{ADMIN}/categories"),
        ("patch", f"{ADMIN}/categories/1"),
        ("delete", f"{ADMIN}/categories/1"),
        ("post", f"{ADMIN}/tags"),
        ("patch", f"{ADMIN}/tags/1"),
        ("delete", f"{ADMIN}/tags/1"),
        ("get", f"{ADMIN}/pages"),
        ("put", f"{ADMIN}/pages/hakkinda"),
        ("delete", f"{ADMIN}/pages/hakkinda"),
        ("get", f"{ADMIN}/settings"),
        ("put", f"{ADMIN}/settings/identity"),
        ("put", f"{ADMIN}/featured"),
    ],
)
def test_authors_cannot_manage_the_site(client, make_member, method, path):
    sign_in(client, make_member("author"))
    kwargs = (
        {}
        if method in ("get", "delete")
        else {"json": {"name": "x", "title": "x", "content_html": "<p>x</p>", "post_ids": []}}
    )
    res = getattr(client, method)(path, **kwargs)
    assert res.status_code == 403, (path, res.status_code)


def test_authors_can_read_categories_and_tags(client, make_member):
    sign_in(client, make_member("author"))
    assert client.get(f"{ADMIN}/categories").status_code == 200
    assert client.get(f"{ADMIN}/tags").status_code == 200


# --- Tags ------------------------------------------------------------------


def test_tag_management(client, auth_headers):
    tag = client.post(f"{ADMIN}/tags", json={"name": "  Öz   Şefkat "}).json()
    assert tag["name"] == "Öz Şefkat" and tag["slug"] == "oz-sefkat"
    assert client.post(f"{ADMIN}/tags", json={"name": "öz şefkat"}).status_code == 409  # case-insensitive
    renamed = client.patch(f"{ADMIN}/tags/{tag['id']}", json={"name": "Şefkat"}).json()
    assert renamed["slug"] == "sefkat"
    post = _post(client, tags=["Şefkat"])
    assert client.delete(f"{ADMIN}/tags/{tag['id']}").status_code == 204
    assert client.get(f"/api/articles/{post['slug']}").json()["tags"] == []


# --- Pages -----------------------------------------------------------------


def test_static_pages(client, auth_headers):
    assert client.get("/api/pages/hakkinda").status_code == 404
    saved = client.put(
        f"{ADMIN}/pages/hakkinda",
        json={"title": "Hakkında", "content_html": "<h2>Biz kimiz?</h2><p>Bir blog.</p><script>x</script>"},
    )
    assert saved.status_code == 200
    page = client.get("/api/pages/hakkinda").json()
    assert page["title"] == "Hakkında" and "<script" not in page["content"] and 'id="biz-kimiz"' in page["content"]
    client.put(f"{ADMIN}/pages/hakkinda", json={"title": "Hakkımızda", "content_html": "<p>Yeni</p>"})
    assert client.get("/api/pages/hakkinda").json()["title"] == "Hakkımızda"
    assert client.put(f"{ADMIN}/pages/Kötü Adres", json={"title": "x", "content_html": "<p>x</p>"}).status_code == 422
    assert client.put(f"{ADMIN}/pages/x", json={"title": "x"}).status_code == 422  # no content
    assert client.delete(f"{ADMIN}/pages/hakkinda").status_code == 204


# --- Site settings ---------------------------------------------------------


def test_site_settings(client, make_member):
    defaults = client.get("/api/settings").json()
    assert defaults["identity"]["title"] == "Psikopedi" and defaults["announcement"]["active"] is False

    sign_in(client, make_member("admin"))
    res = client.put(
        f"{ADMIN}/settings/announcement", json={"active": True, "text": "Yeni yazı serisi!", "link": "/yazi/x"}
    )
    assert res.status_code == 200
    assert client.get("/api/settings").json()["announcement"]["text"] == "Yeni yazı serisi!"
    social = client.put(f"{ADMIN}/settings/social", json={"instagram": "https://instagram.com/psikopedi"})
    assert social.json()["instagram"] == "https://instagram.com/psikopedi"


@pytest.mark.parametrize(
    "key,value",
    [
        ("social", {"instagram": "javascript:alert(1)"}),
        ("social", {"instagram": "http://instagram.com/x"}),
        ("announcement", {"link": "//evil.example"}),
        ("menu", {"links": [{"label": "x", "url": "javascript:alert(1)"}]}),
        ("identity", {"contact_email": "not-an-email"}),
        ("identity", {"title": ""}),
    ],
)
def test_invalid_settings_are_refused(client, make_member, key, value):
    sign_in(client, make_member("admin"))
    assert client.put(f"{ADMIN}/settings/{key}", json=value).status_code == 422


def test_unknown_setting(client, make_member):
    sign_in(client, make_member("admin"))
    assert client.put(f"{ADMIN}/settings/secret_backdoor", json={}).status_code == 404


def test_editors_cannot_change_settings(client, auth_headers):
    assert client.put(f"{ADMIN}/settings/identity", json={"title": "X"}).status_code == 403
