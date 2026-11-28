"""SEO and discovery (H8): meta tags, JSON-LD, sitemap, RSS, robots.txt, share images, caching, reads."""

import io
import json
import re
import xml.etree.ElementTree as ET

import pytest
from PIL import Image
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from backend.models import PostView
from backend.routers import site

from .conftest import BASE_URL, publishable, sign_in

POSTS = "/api/v1/admin/posts"
SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
PRODUCTION = {
    "environment": "production",
    "public_base_url": "https://example.com",
    "mail_backend": "smtp",
    "smtp_host": "smtp.example.com",
    "bot_check": "turnstile",
    "turnstile_site_key": "site",
    "turnstile_secret_key": "secret",
    "enable_hsts": True,
}


def _create(client, **fields):
    res = client.post(POSTS, json=publishable(**{"title": "SEO Yazısı", "category": "farkindalik", **fields}))
    assert res.status_code == 201, res.text
    return res.json()


def _published(client, **fields):
    post = _create(client, **fields)
    res = client.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"})
    assert res.status_code == 200, res.text
    return res.json()


def _xml(data: bytes) -> ET.Element:
    return ET.fromstring(data)  # noqa: S314 - the app's own output in a test


def _meta(page: str, prop: str) -> str | None:
    match = re.search(rf'<meta (?:property|name)="{re.escape(prop)}" content="([^"]*)"', page)
    return match.group(1) if match else None


def _ld(page: str) -> list[dict]:
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]


def _by_type(page: str, kind: str) -> dict:
    found = [d for d in _ld(page) if d["@type"] == kind]
    assert found, f"no {kind} in {[d['@type'] for d in _ld(page)]}"
    return found[0]


# --- Meta tags and structured data -------------------------------------------


def test_post_page_describes_itself(client, auth_headers, editor):
    post = _published(client, title="Uyku </script> Düzeni", tags=["Uyku"], category="uyku-ve-beden")
    page = client.get(f"/yazi/{post['slug']}").text
    url = f"{BASE_URL}/yazi/{post['slug']}"
    assert _meta(page, "og:type") == "article" and _meta(page, "og:url") == url
    assert _meta(page, "og:title") == "Uyku &lt;/script&gt; Düzeni"
    assert _meta(page, "og:description") == "Arama motorları için kısa bir açıklama."
    assert _meta(page, "og:image").startswith(f"{BASE_URL}/og/yazi/{post['slug']}.jpg?v=")  # drawn: no cover
    assert _meta(page, "twitter:card") == "summary_large_image"
    assert _meta(page, "article:published_time").startswith(post["published_at"][:10])
    assert _meta(page, "article:tag") == "Uyku"

    article = _by_type(page, "BlogPosting")
    assert article["headline"] == "Uyku </script> Düzeni"  # parsed back from the escaped JSON
    assert "</script> Düzeni" not in page.split("<body")[0]  # the title cannot close the JSON-LD block
    assert article["mainEntityOfPage"] == url and article["image"] == [_meta(page, "og:image")]
    assert article["author"]["@type"] == "Person" and article["author"]["url"] == f"{BASE_URL}/yazar/{editor.username}"
    assert (
        article["datePublished"] and article["dateModified"] and article["publisher"]["@id"].endswith("#organization")
    )
    crumbs = _by_type(page, "BreadcrumbList")["itemListElement"]
    assert [c["name"] for c in crumbs] == ["Ana sayfa", "Uyku & Beden", "Uyku </script> Düzeni"]
    assert [c["position"] for c in crumbs] == [1, 2, 3]


def test_home_has_website_and_organization(client):
    page = client.get("/").text
    website = _by_type(page, "WebSite")
    assert website["potentialAction"]["target"]["urlTemplate"] == f"{BASE_URL}/ara?q={{search_term_string}}"
    org = _by_type(page, "Organization")
    assert org["logo"]["url"] == f"{BASE_URL}/static/logo.png"
    assert client.get("/static/logo.png").status_code == 200
    assert _meta(page, "og:image").startswith(f"{BASE_URL}/og/site.jpg?v=")
    assert '<link rel="alternate" type="application/rss+xml" title="Psikopedi" href="/rss.xml">' in page


def test_category_page_is_a_collection(client):
    page = client.get("/kategori/uyku-ve-beden").text
    collection = _by_type(page, "CollectionPage")
    assert collection["url"] == f"{BASE_URL}/kategori/uyku-ve-beden"
    assert collection["mainEntity"]["itemListElement"][0]["url"].startswith(f"{BASE_URL}/yazi/")
    assert _meta(page, "og:image").startswith(f"{BASE_URL}/og/kategori/uyku-ve-beden.jpg?v=")
    assert 'href="/kategori/uyku-ve-beden/rss.xml"' in page


def test_author_profile_and_person(client, auth_headers, editor):
    _published(client)
    res = client.patch(
        "/api/v1/auth/profile", json={"bio": "  Kitap kurdu, uyku meraklısı. ", "website": "https://ornek.example"}
    )
    assert res.status_code == 200 and res.json()["bio"] == "Kitap kurdu, uyku meraklısı."
    assert client.patch("/api/v1/auth/profile", json={"website": "http://insecure.example"}).status_code == 422
    page = client.get(f"/yazar/{editor.username}").text
    assert "Kitap kurdu, uyku meraklısı." in page and 'href="https://ornek.example" rel="me noopener"' in page
    person = _by_type(page, "Person")
    assert person["description"] == "Kitap kurdu, uyku meraklısı." and person["sameAs"] == ["https://ornek.example"]
    assert "Kitap kurdu" in client.get(f"/yazi/{client.get('/api/articles').json()[0]['slug']}").text  # author box


def test_profile_needs_a_session(make_client):
    assert make_client().patch("/api/v1/auth/profile", json={"bio": "x"}).status_code == 401


def test_thin_tag_pages_are_noindex(client, auth_headers):
    _published(client, title="Tek", tags=["Tekil"])
    one = client.get("/etiket/tekil")
    assert (
        '<meta name="robots" content="noindex, follow">' in one.text
        and one.headers["x-robots-tag"] == "noindex, follow"
    )
    _published(client, title="İki", tags=["Tekil"])
    assert 'name="robots"' not in client.get("/etiket/tekil").text


# --- Sitemap, RSS, robots ------------------------------------------------------


def test_sitemap_lists_only_what_should_be_found(client, auth_headers, make_member, make_client):
    visible = _published(client, title="Görünür", tags=["Çift"])
    _published(client, title="Görünür İki", tags=["Çift"])
    hidden = _published(client, title="Gizli Noindex", noindex=True)
    elsewhere = _published(client, title="Başka Yerde", canonical_url="https://baska.example/yazi")
    draft = _create(client, title="Taslak Yazı")
    admin = make_client()
    sign_in(admin, make_member("admin"))
    admin.put("/api/v1/admin/pages/hakkinda", json={"title": "Hakkında", "content_html": "<p>Biz</p>"})

    res = client.get("/sitemap.xml")
    assert res.status_code == 200 and res.headers["content-type"].startswith("application/xml")
    root = _xml(res.content)
    locs = {u.find(f"{SM}loc").text for u in root.findall(f"{SM}url")}
    assert f"{BASE_URL}/yazi/{visible['slug']}" in locs
    for post in (hidden, elsewhere, draft):
        assert f"{BASE_URL}/yazi/{post['slug']}" not in locs, post["title"]
    assert {f"{BASE_URL}/", f"{BASE_URL}/arsiv", f"{BASE_URL}/kategori/farkindalik", f"{BASE_URL}/hakkinda"} <= locs
    assert f"{BASE_URL}/etiket/cift" in locs  # two posts
    assert not any("/etiket/" in loc and "cift" not in loc for loc in locs)
    assert all(
        u.find(f"{SM}lastmod") is not None for u in root.findall(f"{SM}url") if "/yazi/" in u.find(f"{SM}loc").text
    )
    assert client.head("/sitemap.xml").status_code == 200


def test_rss_feeds(client, auth_headers):
    _published(client, title="Akıştaki <Yazı>", category="iliskiler")
    _published(client, title="Akışta Olmayan", noindex=True)
    feed = _xml(client.get("/rss.xml").content)
    titles = [i.find("title").text for i in feed.iter("item")]
    assert titles[0] == "Akıştaki <Yazı>" and "Akışta Olmayan" not in titles
    item = next(feed.iter("item"))
    assert item.find("link").text.startswith(f"{BASE_URL}/yazi/") and item.find("pubDate").text.endswith("+0000")
    category = _xml(client.get("/kategori/iliskiler/rss.xml").content)
    assert {i.find("category").text for i in category.iter("item")} == {"İlişkiler"}
    assert client.get("/kategori/yok/rss.xml").status_code == 404
    assert client.get("/rss.xml").headers["content-type"].startswith("application/rss+xml")


def test_robots_txt(make_client):
    staging = {**PRODUCTION, "environment": "staging"}
    closed = make_client(**staging).get("/robots.txt", headers={"host": "example.com"}).text
    assert closed == "User-agent: *\nDisallow: /\n"  # a public copy that must not be indexed
    prod = make_client(**PRODUCTION).get("/robots.txt", headers={"host": "example.com"}).text
    for line in ("Disallow: /panel", "Disallow: /api/", "Disallow: /ara", "Sitemap: https://example.com/sitemap.xml"):
        assert line in prod
    # Local and test sites show the real rules (Lighthouse checks them); they are not public.
    assert make_client().get("/robots.txt").text.startswith("User-agent: *\nDisallow: /panel\n")


# --- Share images ---------------------------------------------------------


def test_drawn_share_images(client, auth_headers):
    post = _published(client, title="Paylaşım Görseli Olan Yazı")
    url = _meta(client.get(f"/yazi/{post['slug']}").text, "og:image").removeprefix(BASE_URL)
    res = client.get(url)
    assert res.status_code == 200 and res.headers["content-type"] == "image/jpeg"
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert Image.open(io.BytesIO(res.content)).size == (1200, 630)
    for other in ("/og/site.jpg", "/og/kategori/farkindalik.jpg"):
        assert Image.open(io.BytesIO(client.get(other).content)).size == (1200, 630)
    draft = _create(client, title="Taslak Görsel")
    assert client.get(f"/og/yazi/{draft['slug']}.jpg").status_code == 404
    # A new title changes the address, so caches never show the old picture.
    client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "title": "Yeni Başlık"})
    assert _meta(client.get(f"/yazi/{post['slug']}").text, "og:image").removeprefix(BASE_URL) != url


# --- Addresses and caching ------------------------------------------------------


def test_first_page_has_one_address(client):
    for url, target in [
        ("/?sayfa=1", "/"),
        ("/kategori/uyku-ve-beden?sayfa=1", "/kategori/uyku-ve-beden"),
        ("/ara?q=uyku&sayfa=1", "/ara?q=uyku"),
    ]:
        res = client.get(url, follow_redirects=False)
        assert res.status_code == 301 and res.headers["location"] == target, url


def test_public_pages_are_briefly_cacheable(client, auth_headers):
    for url in ("/", "/kategori/uyku-ve-beden", "/arsiv"):
        assert client.get(url).headers["cache-control"] == site.PAGE_CACHE, url
    post = _create(client)
    link = client.post(f"{POSTS}/{post['id']}/preview-link").json()
    assert client.get(f"/onizleme/{link['token']}").headers["cache-control"] == "no-store"
    assert (
        "cache-control" not in client.get("/yok-boyle").headers
        or client.get("/yok-boyle").headers["cache-control"] != site.PAGE_CACHE
    )


def test_deployed_sites_answer_on_one_address(make_client):
    c = make_client(**PRODUCTION)
    res = c.get("/kategori/iliskiler?sayfa=2", headers={"host": "www.example.com"}, follow_redirects=False)
    assert res.status_code == 301 and res.headers["location"] == "https://example.com/kategori/iliskiler?sayfa=2"
    assert c.post("/api/v1/auth/login", headers={"host": "www.example.com"}, follow_redirects=False).status_code == 308
    assert c.get("/", headers={"host": "example.com"}).status_code == 200
    assert c.get("/api/health", headers={"host": "10.0.0.5:8000"}).status_code == 200  # container health check
    # A Host nobody configured is refused, so no link or e-mail is ever built from it.
    assert c.get("/", headers={"host": "evil.example"}, follow_redirects=False).status_code == 400
    other = make_client(**PRODUCTION, redirect_hosts="psikopedi.net, www.psikopedi.net")
    res = other.get("/arsiv", headers={"host": "psikopedi.net"}, follow_redirects=False)
    assert res.status_code == 301 and res.headers["location"] == "https://example.com/arsiv"
    http = make_client(**PRODUCTION)
    http.base_url = http.base_url.copy_with(scheme="http")
    res = http.get("/arsiv", headers={"host": "example.com"}, follow_redirects=False)
    assert res.status_code == 301 and res.headers["location"] == "https://example.com/arsiv"


def test_staging_is_never_indexed(make_client):
    staging = make_client(**{**PRODUCTION, "environment": "staging", "public_base_url": BASE_URL, "enable_hsts": False})
    assert staging.get("/").headers["x-robots-tag"] == "noindex, nofollow"
    assert staging.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"


# --- Reads ------------------------------------------------------------------


def test_reads_are_counted_once_per_reader_and_shown(client, auth_headers, clean_db):
    post = _published(client, title="Çok Okunan")
    assert client.post(f"/api/posts/{post['id']}/view").status_code == 204
    assert client.post(f"/api/posts/{post['id']}/view").status_code == 204  # same reader again
    draft = _create(client, title="Okunmayan")
    assert client.post(f"/api/posts/{draft['id']}/view").status_code == 204  # no error, but not counted
    with Session(clean_db) as db:
        counts = {row.post_id: row.count for row in db.scalars(select(PostView))}
    assert counts == {post["id"]: 1}
    assert "En çok okunanlar" in client.get("/").text
    assert client.get("/api/v1/admin/stats/reads").json()["posts"] == [
        {"id": post["id"], "title": "Çok Okunan", "slug": post["slug"], "reads": 1}
    ]
    assert f'data-view="{post["id"]}"' in client.get(f"/yazi/{post['slug']}").text


def test_reads_store_nothing_about_readers(clean_db):
    names = {c["name"] for c in inspect(clean_db).get_columns("post_views")}
    assert names == {"post_id", "day", "count"}


def test_old_reads_drop_out_of_the_list(client, auth_headers, clean_db):
    post = _published(client, title="Eskiden Okunan")
    with Session(clean_db) as db:
        db.execute(
            text("INSERT INTO post_views (post_id, day, count) VALUES (:id, current_date - 60, 500)"),
            {"id": post["id"]},
        )
        db.commit()
    assert client.get("/api/v1/admin/stats/reads").json()["posts"] == []


# --- Internal links -----------------------------------------------------------


def test_link_suggestions_prefer_shared_tags(client, auth_headers):
    current = _published(client, title="Şimdiki", tags=["Nefes", "Uyku"], category="kaygi-ve-stres")
    two_tags = _published(client, title="İki Ortak Etiket", tags=["Nefes", "Uyku"], category="iliskiler")
    one_tag = _published(client, title="Bir Ortak Etiket", tags=["Nefes"], category="iliskiler")
    draft = _create(client, title="Taslak Öneri", tags=["Nefes", "Uyku"])
    titles = [s["title"] for s in client.get(f"{POSTS}/{current['id']}/link-suggestions").json()]
    assert titles[:2] == [two_tags["title"], one_tag["title"]] and draft["title"] not in titles


@pytest.mark.parametrize("url", ["/robots.txt", "/rss.xml", "/og/site.jpg"])
def test_machine_files_answer_head(client, url):
    assert client.head(url).status_code == 200
