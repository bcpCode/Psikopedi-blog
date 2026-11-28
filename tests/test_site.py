"""The server-rendered public site: pages, visibility, redirects, previews, errors and assets."""

import re

import pytest
from fastapi.testclient import TestClient

from backend.routers import site
from backend.seed import SAMPLE_ARTICLES

from .conftest import publishable

POSTS = "/api/v1/admin/posts"
SAMPLE = SAMPLE_ARTICLES[0]  # kaygi-ve-uyku-iliskisi, uyku-ve-beden


def _create(client, **fields):
    res = client.post(POSTS, json=publishable(**{"title": "Site Yazısı", "category": "farkindalik", **fields}))
    assert res.status_code == 201, res.text
    return res.json()


def _act(client, post, action, **extra):
    res = client.post(f"{POSTS}/{post['id']}/transition", json={"action": action, **extra})
    assert res.status_code == 200, res.text
    return res.json()


def _published(client, **fields):
    return _act(client, _create(client, **fields), "publish")


def _html(res) -> str:
    assert res.status_code == 200, res.text[:500]
    assert res.headers["content-type"].startswith("text/html")
    return res.text


# --- Pages readers see -----------------------------------------------------


def test_home_is_rendered_on_the_server(client):
    page = _html(client.get("/"))
    # The posts are in the HTML itself: no JavaScript needed to read or navigate.
    assert SAMPLE["title"] in page and f'href="/yazi/{SAMPLE["slug"]}"' in page
    assert 'href="/kategori/uyku-ve-beden"' in page
    assert "/api/" not in page  # nothing is fetched from the API
    assert '<link rel="canonical" href="https://testserver/">' in page


def test_featured_posts_lead_the_home_page(client, auth_headers):
    first = _published(client, title="Birinci Öne Çıkan")
    second = _published(client, title="İkinci Öne Çıkan")
    assert client.put("/api/v1/admin/featured", json={"post_ids": [second["id"], first["id"]]}).status_code == 200
    page = _html(client.get("/"))
    featured = page.split("Öne çıkanlar")[1].split("Son yazılar")[0]
    assert featured.index("İkinci Öne Çıkan") < featured.index("Birinci Öne Çıkan")
    assert "card-lead" in featured and 'fetchpriority="high"' not in featured.split("card-compact")[1]


def test_post_page_has_everything_on_it(client, auth_headers, editor):
    post = _published(
        client,
        title="Uyku Düzeni <script>",
        category="uyku-ve-beden",
        tags=["Uyku"],
        excerpt="Düzenli uyku için küçük adımlar ve bunların neden işe yaradığı üzerine kısa bir özet.",
        content_html="<h2>Bir</h2><p>Akşam rutini.</p><h2>İki</h2><p>Sabah ışığı.</p><h2>Üç</h2><p>Kafein.</p>",
        sources=[{"citation": "Walker, M. Neden Uyuruz?", "url": "https://example.org/kitap"}],
    )
    page = _html(client.get(f"/yazi/{post['slug']}"))
    assert '<h1 class="post-title">Uyku Düzeni &lt;script&gt;</h1>' in page  # titles are escaped
    assert "<script>" not in page.split("<body")[1].replace('<script type="module"', "")
    assert "<p>Akşam rutini.</p>" in page  # sanitized body, as stored
    assert 'aria-label="Konum"' in page and 'href="/kategori/uyku-ve-beden"' in page  # breadcrumb
    assert page.count('href="#bir"') == 2  # table of contents: side column and the folding one
    assert "Walker, M. Neden Uyuruz?" in page and 'href="https://example.org/kitap"' in page
    assert 'href="/etiket/uyku"' in page
    assert f'href="/yazar/{editor.username}"' in page
    assert "dk okuma" in page and "bilgi amaçlıdır" in page
    assert f'<link rel="canonical" href="https://testserver/yazi/{post["slug"]}">' in page
    assert 'name="description" content="Arama motorları için kısa bir açıklama."' in page  # meta_description wins
    assert "https://wa.me/?text=" in page and "linkedin.com/sharing" in page
    assert 'name="robots"' not in page
    assert "Benzer yazılar" in page and SAMPLE["title"] in page  # same category


def test_noindex_posts_say_so(client, auth_headers):
    post = _published(client, noindex=True)
    res = client.get(f"/yazi/{post['slug']}")
    assert '<meta name="robots" content="noindex, nofollow">' in _html(res)
    assert res.headers["x-robots-tag"] == "noindex, nofollow"


def test_previous_and_next_posts(client, auth_headers):
    older = _published(client, title="Eski Yazı")
    newer = _published(client, title="Yeni Yazı")
    page = _html(client.get(f"/yazi/{older['slug']}"))
    assert f'href="/yazi/{newer["slug"]}" rel="next"' in page
    assert f'href="/yazi/{older["slug"]}" rel="prev"' in _html(client.get(f"/yazi/{newer['slug']}"))


def test_youtube_loads_only_on_click(client, auth_headers):
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Videoyu izle."}]},
            {"type": "youtube", "attrs": {"videoId": "dQw4w9WgXcQ"}},
        ],
    }
    post = _published(client, content_json=doc)
    page = _html(client.get(f"/yazi/{post['slug']}"))
    assert 'data-youtube-id="dQw4w9WgXcQ"' in page and "<iframe" not in page


@pytest.mark.parametrize("state", ["draft", "in_review", "scheduled", "archived", "trash"])
def test_unpublished_posts_never_reach_a_page(client, auth_headers, editor, state):
    post = _create(client, title="Görünmez Benzersiz Başlık", tags=["Gizliler"])
    if state == "in_review":
        _act(client, post, "submit")
    elif state == "scheduled":
        _act(client, post, "schedule", scheduled_at="2099-01-01T09:00:00+03:00")
    elif state == "archived":
        _act(client, _act(client, post, "publish"), "archive")
    elif state == "trash":
        _act(client, post, "publish")
        assert client.delete(f"{POSTS}/{post['id']}").status_code == 204

    for url in (f"/yazi/{post['slug']}", f"/yazi/{post['id']}", "/etiket/gizliler", f"/yazar/{editor.username}"):
        assert client.get(url).status_code == 404, url
    for url in ("/", "/kategori/farkindalik", "/arsiv", "/ara?q=benzersiz"):
        assert "Görünmez Benzersiz" not in _html(client.get(url)), url
    for _ in range(10):
        assert client.get("/rastgele", follow_redirects=False).headers["location"] != f"/yazi/{post['slug']}"


# --- Lists -----------------------------------------------------------------


def test_home_pages_through_older_posts(client, auth_headers):
    for i in range(12):
        _published(client, title=f"Sayfalama Yazısı {i:02d}")
    total = len(SAMPLE_ARTICLES) + 12
    first = _html(client.get("/"))
    assert first.count('class="card ') - first.count("card-lead") - first.count("card-compact") == site.HOME_LATEST
    assert 'href="/?sayfa=2"' in first
    second = _html(client.get("/?sayfa=2"))
    assert second.count('<article class="card') == min(site.PER_PAGE, total - site.HOME_LATEST)
    assert "Sayfa 2 /" in second and 'rel="prev" href' not in second and 'href="/" rel="prev"' in second
    assert client.get("/?sayfa=50").status_code == 404
    assert client.get("/?sayfa=abc").status_code == 404


def test_category_tag_and_author_pages(client, auth_headers, editor):
    post = _published(client, title="Etiketli Yazı", tags=["Nefes"], category="kaygi-ve-stres")
    category = _html(client.get("/kategori/kaygi-ve-stres"))
    assert "Etiketli Yazı" in category and SAMPLE["title"] not in category
    assert "Etiketli Yazı" in _html(client.get("/etiket/nefes"))
    author = _html(client.get(f"/yazar/{editor.username}"))
    assert "Etiketli Yazı" in author and editor.username.split("-")[0].title() in author
    for missing in ("/kategori/yok-boyle", "/etiket/yok-boyle", "/yazar/kimse", "/kategori/BÜYÜK"):
        assert client.get(missing).status_code == 404, missing
    assert post["slug"]


def test_search_marks_matches_and_escapes_the_text(client, auth_headers):
    _published(
        client,
        title="Sınav Dönemi",
        content_html='<p>Sınav kaygısı &amp; "baskı" çoğu öğrencinin yaşadığı bir şeydir.</p>',
    )
    page = _html(client.get("/ara", params={"q": "kaygısı"}))
    # The snippet comes from the post's plain text: matches marked, the rest escaped.
    assert "<mark>kaygısı</mark> &amp; &#34;baskı&#34;" in page
    assert 'name="robots" content="noindex, nofollow"' in page
    assert "sonuç bulundu" in page


def test_search_without_results_suggests_something(client):
    page = _html(client.get("/ara", params={"q": "zzzyyyxxx"}))
    assert "bulunamadı" in page and 'href="/kategori/' in page
    assert "Yazılarda ara" in _html(client.get("/ara"))
    assert client.get("/ara", params={"q": "x" * 101}).status_code == 404


def test_snippets_never_turn_markers_into_html():
    marked = f"a {site.repository.MARK_START}<b>{site.repository.MARK_END} {site.repository.MARK_END}c<"
    assert str(site.highlight(marked)) == "a <mark>&lt;b&gt;</mark> c&lt;"


def test_archive_groups_by_month(client):
    page = _html(client.get("/arsiv"))
    assert "2026" in page and "Mart" in page and f'href="/yazi/{SAMPLE["slug"]}"' in page


def test_pages_answer_head_requests(client):
    for url in ("/", f"/yazi/{SAMPLE['slug']}", "/arsiv", "/kategori/uyku-ve-beden"):
        res = client.head(url)
        assert res.status_code == 200 and res.headers["content-type"].startswith("text/html"), url
    assert client.head(f"/article.html?id={SAMPLE['slug']}", follow_redirects=False).status_code == 301
    assert client.head("/yok-boyle").status_code == 404


def test_random_post(client):
    res = client.get("/rastgele", follow_redirects=False)
    assert res.status_code == 302 and res.headers["location"].startswith("/yazi/")
    assert res.headers["cache-control"] == "no-store"


def test_random_post_on_an_empty_site(make_client):
    assert make_client(seed=False).get("/rastgele", follow_redirects=False).headers["location"] == "/"


def test_static_pages(client, make_member, make_client):
    admin = make_client()
    from .conftest import sign_in

    sign_in(admin, make_member("admin"))
    res = admin.put("/api/v1/admin/pages/hakkinda", json={"title": "Hakkımızda", "content_html": "<p>Biz kimiz?</p>"})
    assert res.status_code == 200, res.text
    page = _html(client.get("/hakkinda"))
    assert "<h1>Hakkımızda</h1>" in page and "<p>Biz kimiz?</p>" in page
    assert 'href="/hakkinda"' in _html(client.get("/"))  # footer link
    assert client.get("/gizlilik").status_code == 404


# --- Old addresses and previews ---------------------------------------------


def test_old_and_alternative_addresses_redirect(client, auth_headers):
    first = client.get("/api/articles").json()[0]
    for old in (f"/article.html?id={first['slug']}", f"/article.html?id={first['id']}", f"/yazi/{first['id']}"):
        res = client.get(old, follow_redirects=False)
        assert res.status_code == 301 and res.headers["location"] == f"/yazi/{first['slug']}", old
    assert client.get("/index.html", follow_redirects=False).headers["location"] == "/"
    assert client.get("/article.html?id=yok-boyle").status_code == 404
    assert client.get("/article.html").status_code == 404
    res = client.get("/article.html?onizleme=1.2.abc", follow_redirects=False)
    assert res.headers["location"] == "/onizleme/1.2.abc"

    post = _published(client, title="Eski Başlık")
    client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "slug": "yeni-adres"})
    res = client.get(f"/yazi/{post['slug']}", follow_redirects=False)
    assert res.status_code == 301 and res.headers["location"] == "/yazi/yeni-adres"


def test_preview_page_shows_a_draft_without_indexing(client, auth_headers, make_client):
    post = _create(client, title="Taslak Önizleme")
    link = client.post(f"{POSTS}/{post['id']}/preview-link").json()
    res = make_client().get(f"/onizleme/{link['token']}")
    page = _html(res)
    assert "Taslak Önizleme" in page and "Önizleme:" in page
    assert '<meta name="robots" content="noindex, nofollow">' in page and 'rel="canonical"' not in page
    assert res.headers["x-robots-tag"] == "noindex, nofollow" and res.headers["cache-control"] == "no-store"
    bad = client.get("/onizleme/1.1.AAAA")
    assert bad.status_code == 404 and "Önizleme bağlantısı geçersiz" in bad.text


# --- Errors ----------------------------------------------------------------


def test_missing_pages_get_a_helpful_404(client):
    res = client.get("/yok/boyle/bir/yer")
    assert res.status_code == 404 and res.headers["content-type"].startswith("text/html")
    assert "Bu sayfa bulunamadı" in res.text and 'action="/ara"' in res.text
    assert SAMPLE["title"] in res.text or "Son yazılar" in res.text
    assert 'name="robots" content="noindex"' in res.text


@pytest.mark.parametrize("url", ["/api/nope", "/api/articles/yok", "/media/abc/def.webp", "/static/nope.css"])
def test_api_and_files_keep_plain_errors(client, url):
    res = client.get(url)
    assert res.status_code == 404 and not res.headers["content-type"].startswith("text/html")


def test_server_errors_get_a_page_without_details(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(site.repository, "featured", broken)
    res = TestClient(client.app, raise_server_exceptions=False).get("/")
    assert res.status_code == 500 and "Bir şeyler ters gitti" in res.text
    assert "secret internal detail" not in res.text
    monkeypatch.setattr(site.repository, "list_public", broken)
    api = TestClient(client.app, raise_server_exceptions=False).get("/api/articles")
    assert api.status_code == 500 and api.json() == {"detail": "Internal Server Error"}


# --- Assets and headers ----------------------------------------------------


def test_assets_have_hashed_urls_and_long_caching(client):
    page = _html(client.get("/"))
    css = re.search(r'href="(/static/site\.[0-9a-f]{12}\.css)"', page).group(1)
    js = re.search(r'src="(/static/js/site\.js\?v=[0-9a-f]{12})"', page).group(1)
    font = re.search(r'href="(/static/fonts/rubik-var\.woff2\?v=[0-9a-f]{12})"', page).group(1)
    for url in (css, js, font):
        res = client.get(url)
        assert res.status_code == 200 and res.headers["cache-control"] == "public, max-age=31536000, immutable", url
    stylesheet = client.get(css).text
    assert f'url("{font}")' in stylesheet  # the preloaded font is the one the CSS uses
    assert "--ink:" in stylesheet and ".post-title" in stylesheet  # all parts are bundled
    assert client.get("/static/site.000000000000.css").status_code == 404
    assert client.get("/static/js/site.js").headers["cache-control"] == "public, max-age=3600"


def test_site_loads_nothing_from_other_hosts(client, auth_headers):
    post = _published(client)
    for url in ("/", f"/yazi/{post['slug']}", "/arsiv", "/ara?q=uyku"):
        page = _html(client.get(url))
        head = page.split("<body")[0]
        for found in re.findall(r'(?:src|href)="(https?://[^"]+)"', head):
            assert found.startswith("https://testserver/"), f"{url} loads {found}"
        assert '<script src="http' not in page
    csp = client.get("/").headers["Content-Security-Policy"]
    assert "script-src 'self';" in csp and "img-src 'self' data:;" in csp and "font-src 'self';" in csp
    assert "cdn" not in csp and "googleapis" not in csp
