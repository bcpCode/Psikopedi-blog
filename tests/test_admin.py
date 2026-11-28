import pytest

from backend.utils import slugify

NEW_ARTICLE = {"title": "Yalnızlık ve İnternet İlişkisi", "summary": "Kısa özet", "content": "İçerik"}


@pytest.mark.parametrize("headers", [{}, {"Cookie": "__Host-psikopedi_session=forged-session-token"}])
def test_admin_rejects_missing_or_forged_session(client, headers):
    assert client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=headers).status_code == 401
    assert client.patch("/api/v1/admin/articles/1", json={"title": "x"}, headers=headers).status_code == 401
    assert client.delete("/api/v1/admin/articles/1", headers=headers).status_code == 401


def test_create_update_delete_article(client, auth_headers):
    created = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers)
    assert created.status_code == 201
    art = created.json()
    assert art["slug"] == "yalnizlik-ve-internet-iliskisi"
    assert art["author"] == "Editor 1"  # the signed-in member's display name

    updated = client.patch(
        f"/api/v1/admin/articles/{art['id']}", json={"title": "Yeni Başlık"}, headers=auth_headers
    ).json()
    assert updated["slug"] == "yeni-baslik"
    assert updated["summary"] == "Kısa özet"  # untouched fields are kept

    assert client.delete(f"/api/v1/admin/articles/{art['id']}", headers=auth_headers).status_code == 204
    assert client.get(f"/api/articles/{art['id']}").status_code == 404


def test_duplicate_titles_get_unique_slugs(client, auth_headers):
    a = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers).json()
    b = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers).json()
    c = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers).json()
    assert [a["slug"], b["slug"], c["slug"]] == [
        "yalnizlik-ve-internet-iliskisi",
        "yalnizlik-ve-internet-iliskisi-2",
        "yalnizlik-ve-internet-iliskisi-3",
    ]


def test_update_cannot_steal_existing_slug(client, auth_headers):
    first = client.get("/api/articles").json()[0]
    new = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers).json()
    res = client.patch(f"/api/v1/admin/articles/{new['id']}", json={"slug": first["slug"]}, headers=auth_headers)
    assert res.json()["slug"] == f"{first['slug']}-2"


def test_update_keeps_own_slug(client, auth_headers):
    art = client.post("/api/v1/admin/articles", json=NEW_ARTICLE, headers=auth_headers).json()
    res = client.patch(
        f"/api/v1/admin/articles/{art['id']}",
        json={"title": NEW_ARTICLE["title"], "content": "x"},
        headers=auth_headers,
    )
    assert res.json()["slug"] == art["slug"]


def test_missing_article_returns_404(client, auth_headers):
    assert client.patch("/api/v1/admin/articles/9999", json={"title": "x"}, headers=auth_headers).status_code == 404
    assert client.delete("/api/v1/admin/articles/9999", headers=auth_headers).status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "x" * 201},
        {"title": "ok", "image_url": "javascript:alert(1)"},
        {"title": "ok", "date": "not-a-date"},
    ],
)
def test_create_validates_input(client, auth_headers, payload):
    assert client.post("/api/v1/admin/articles", json=payload, headers=auth_headers).status_code == 422


def test_slugify_handles_turkish_characters():
    assert slugify("Çocuklarda Öğrenme Güçlüğü") == "cocuklarda-ogrenme-guclugu"
    assert slugify("İstanbul'da Işık") == "istanbul-da-isik"
    assert slugify("!!!") == "makale"


def test_create_with_category_and_reject_unknown(client, auth_headers):
    ok = client.post("/api/v1/admin/articles", json={**NEW_ARTICLE, "category": "iliskiler"}, headers=auth_headers)
    assert ok.json()["category"] == "iliskiler"
    bad = client.post("/api/v1/admin/articles", json={**NEW_ARTICLE, "category": "spor"}, headers=auth_headers)
    assert bad.status_code == 422
    patched = client.patch(
        f"/api/v1/admin/articles/{ok.json()['id']}", json={"category": "farkindalik"}, headers=auth_headers
    )
    assert patched.json()["category"] == "farkindalik"


def test_huge_item_ids_are_rejected(client, auth_headers):
    too_big = 2**31
    assert (
        client.patch(f"/api/v1/admin/articles/{too_big}", json={"title": "x"}, headers=auth_headers).status_code == 422
    )
    assert client.delete(f"/api/v1/admin/articles/{too_big}", headers=auth_headers).status_code == 422


@pytest.mark.parametrize("field", ["title", "summary", "content", "author"])
def test_nul_characters_in_body_are_rejected(client, auth_headers, field):
    payload = {"title": "ok", field: "a\x00b"}
    assert client.post("/api/v1/admin/articles", json=payload, headers=auth_headers).status_code == 422


def test_long_titles_get_slugs_that_fit_the_column(client, auth_headers):
    title = "Çok uzun bir başlık " * 10  # 200 characters
    slugs = [
        client.post("/api/v1/admin/articles", json={"title": title[:200]}, headers=auth_headers).json()["slug"]
        for _ in range(2)
    ]
    assert all(len(s) <= 200 for s in slugs)
    assert slugs[1] == f"{slugs[0]}-2"
