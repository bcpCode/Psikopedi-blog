import pytest

from backend.seed import SAMPLE_ARTICLES

from .conftest import publishable


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_sample_articles_are_seeded_newest_first(client):
    res = client.get("/api/articles")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == len(SAMPLE_ARTICLES)
    assert res.headers["X-Total-Count"] == str(len(SAMPLE_ARTICLES))
    assert data[0]["date"] >= data[1]["date"]


def test_get_article_by_id_and_slug(client):
    first = client.get("/api/articles").json()[0]
    assert client.get(f"/api/articles/{first['id']}").json()["slug"] == first["slug"]
    assert client.get(f"/api/articles/{first['slug']}").json()["id"] == first["id"]


def test_get_missing_article_returns_404(client):
    assert client.get("/api/articles/does-not-exist").status_code == 404
    assert client.get("/api/articles/9999").status_code == 404


def test_pagination(client):
    page = client.get("/api/articles", params={"limit": 1, "offset": 1})
    assert len(page.json()) == 1
    assert page.headers["X-Total-Count"] == str(len(SAMPLE_ARTICLES))
    assert client.get("/api/articles", params={"limit": 0}).status_code == 422


def test_search(client):
    res = client.get("/api/articles", params={"q": "nefes"})
    assert [a["slug"] for a in res.json()] == ["stresle-basa-cikmanin-yollari"]
    assert client.get("/api/articles", params={"q": "yokboyle"}).json() == []


def test_data_persists_across_app_restarts(make_client, auth_headers, client):
    created = client.post("/api/v1/admin/posts", json=publishable(title="Kalıcı Yazı", category="iliskiler")).json()
    client.post(f"/api/v1/admin/posts/{created['id']}/transition", json={"action": "publish"})
    restarted = make_client()
    assert restarted.get(f"/api/articles/{created['slug']}").status_code == 200
    assert restarted.get("/api/articles").headers["X-Total-Count"] == str(len(SAMPLE_ARTICLES) + 1)


def test_empty_database(make_client):
    c = make_client(seed=False)
    assert c.get("/api/articles").json() == []
    assert all(cat["count"] == 0 for cat in c.get("/api/categories").json())


def test_frontend_is_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]


def test_categories_with_counts(client):
    cats = client.get("/api/categories").json()
    assert [c["slug"] for c in cats][:2] == ["kaygi-ve-stres", "kisisel-gelisim"]
    expected = {}
    for a in SAMPLE_ARTICLES:
        expected[a["category"]] = expected.get(a["category"], 0) + 1
    assert {c["slug"]: c["count"] for c in cats if c["count"]} == expected


def test_filter_by_category(client):
    res = client.get("/api/articles", params={"category": "iliskiler"})
    assert res.json() and all(a["category"] == "iliskiler" for a in res.json())
    assert client.get("/api/articles", params={"category": "nope"}).json() == []


def test_reading_time_ignores_html(client):
    art = client.get("/api/articles/oz-sefkat-nedir").json()
    assert art["reading_minutes"] >= 1


def test_security_headers(client):
    res = client.get("/")
    csp = res.headers["Content-Security-Policy"]
    # Public pages: framed only by this site (the panel's preview); the panel and API: never.
    assert "frame-ancestors 'self'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "SAMEORIGIN"
    for private in ("/panel/", "/api/health"):
        headers = client.get(private).headers
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"] and headers["X-Frame-Options"] == "DENY"
    assert "Strict-Transport-Security" not in res.headers
    # Swagger UI needs its inline bootstrap script.
    assert "'unsafe-inline'" in client.get("/docs").headers["Content-Security-Policy"]


def test_hsts_when_enabled(make_client):
    c = make_client(enable_hsts=True)
    assert c.get("/api/health").headers["Strict-Transport-Security"].startswith("max-age=")


def test_api_docs_are_hidden_when_deployed(make_client):
    c = make_client(
        environment="staging",
        mail_backend="smtp",
        smtp_host="smtp.example.com",
        bot_check="turnstile",
        turnstile_site_key="site-key",
        turnstile_secret_key="secret-key",
    )
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "/api/articles/99999999999999999999",  # beyond PostgreSQL integer range
        "/api/articles/2147483648",
    ],
)
def test_huge_ids_are_not_found(client, url):
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("url", ["/api/articles?q=a%00b", "/api/articles?category=a%00b", "/api/articles/a%00b"])
def test_nul_characters_are_rejected(client, url):
    assert client.get(url).status_code == 422
