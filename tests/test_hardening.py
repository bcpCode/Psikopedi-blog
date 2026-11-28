"""H9 hardening: the strict CSP, violation reports, request size limits and the other headers."""

import logging
import re

from backend.headers import REPORT_PATH
from backend.templating import focal_classes

from .conftest import BASE_URL
from .test_seo import PRODUCTION

POSTS = "/api/v1/admin/posts"
PAGES = ("/", "/yazi/kaygi-ve-uyku-iliskisi", "/kategori/iliskiler", "/ara?q=uyku", "/arsiv", "/yok-boyle")


def _directive(csp: str, name: str) -> str:
    return next(part.strip() for part in csp.split(";") if part.strip().startswith(name + " "))


def test_pages_have_no_inline_styles_or_scripts(client):
    for url in PAGES:
        res = client.get(url)
        csp = res.headers["Content-Security-Policy"]
        assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp, url
        nonce = re.search(r"'nonce-([^']+)'", _directive(csp, "style-src")).group(1)
        page = res.text
        assert not re.search(r"<[^>]+\sstyle=", page), f"{url} has a style attribute"
        assert not re.search(r"<[^>]+\son[a-z]+=", page), f"{url} has an inline event handler"
        for tag in re.findall(r"<style[^>]*>", page):
            assert f'nonce="{nonce}"' in tag, url
        for tag in re.findall(r"<script[^>]*>", page):
            # External scripts, or data blocks (JSON-LD) that never run.
            assert " src=" in tag or 'type="application/ld+json"' in tag, f"{url}: {tag}"


def test_category_colors_come_from_the_nonced_style(client):
    res = client.get("/")
    nonce = re.search(r"'nonce-([^']+)'", res.headers["Content-Security-Policy"]).group(1)
    style = re.search(rf'<style nonce="{nonce}">(.*?)</style>', res.text, re.S).group(1)
    assert re.search(r"\.cat-\d+\{--cat:#[0-9a-f]{6}\}", style)
    assert 'class="category-card cat-' in res.text


def test_each_response_gets_its_own_nonce(client):
    nonces = {re.search(r"'nonce-([^']+)'", client.get("/").headers["Content-Security-Policy"]).group(1) for _ in "ab"}
    assert len(nonces) == 2


def test_the_panel_has_the_strict_policy_too(client):
    csp = client.get("/panel/").headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp


def test_focal_point_classes():
    assert focal_classes(0.5, 0.5) == "fx-50 fy-50"
    assert focal_classes(0.0, 1.0) == "fx-0 fy-100"
    assert focal_classes(0.33, 0.87) == "fx-35 fy-85"
    assert focal_classes(-1, 7) == "fx-0 fy-100"


def test_violation_reports_are_logged_without_query_strings(client, caplog):
    csp = client.get("/").headers["Content-Security-Policy"]
    assert f"report-uri {REPORT_PATH}" in csp and "report-to csp" in csp
    assert client.get("/").headers["Reporting-Endpoints"] == f'csp="{REPORT_PATH}"'
    legacy = {
        "csp-report": {
            "document-uri": f"{BASE_URL}/ara?q=gizli+arama",
            "violated-directive": "style-src-attr",
            "blocked-uri": "inline",
        }
    }
    modern = [{"type": "csp-violation", "body": {"documentURL": f"{BASE_URL}/", "effectiveDirective": "img-src"}}]
    with caplog.at_level(logging.WARNING, logger="psikopedi.csp"):
        res = client.post(REPORT_PATH, json=legacy, headers={"content-type": "application/csp-report"})
        assert res.status_code == 204
        res = client.post(REPORT_PATH, json=modern, headers={"content-type": "application/reports+json"})
        assert res.status_code == 204
        assert client.post(REPORT_PATH, content=b"not json").status_code == 204
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "style-src-attr" in logged and "img-src" in logged
    assert "gizli" not in logged  # a reader's search never reaches the log
    assert client.post(REPORT_PATH, content=b"x" * 20_000).status_code == 413


def test_violation_reports_are_rate_limited(client, caplog):
    body = {"csp-report": {"violated-directive": "script-src"}}
    with caplog.at_level(logging.WARNING, logger="psikopedi.csp"):
        for _ in range(15):
            assert client.post(REPORT_PATH, json=body).status_code == 204
    assert len([r for r in caplog.records if r.name == "psikopedi.csp"]) == 10


def test_request_bodies_are_limited(client, auth_headers):
    big = {"padding": "x" * (1024 * 1024 + 10)}
    assert client.post("/api/v1/auth/login", json=big).status_code == 413
    assert client.post("/api/posts/1/like", json=big).status_code == 413
    # A post may be larger (long documents); this one is refused for its fields, not its size.
    assert client.post(POSTS, json=big).status_code == 422
    assert client.post(POSTS, json={"padding": "x" * (5 * 1024 * 1024)}).status_code == 413


def test_resource_and_permissions_policies(client):
    page = client.get("/").headers
    assert page["Cross-Origin-Resource-Policy"] == "same-origin"
    for feature in ("camera=()", "payment=()", "usb=()", "browsing-topics=()"):
        assert feature in page["Permissions-Policy"]
    assert "fullscreen" not in page["Permissions-Policy"]  # the YouTube player may go fullscreen
    # Share images may be shown by other sites (RSS readers, social previews).
    og = client.get(re.search(r'property="og:image" content="[^"]*?(/og/[^"?]+)', client.get("/").text).group(1))
    assert og.headers["Cross-Origin-Resource-Policy"] == "cross-origin"


def test_https_sites_upgrade_requests_and_may_preload_hsts(make_client):
    plain = make_client().get("/").headers["Content-Security-Policy"]
    assert "upgrade-insecure-requests" not in plain
    https = make_client(**PRODUCTION)
    res = https.get("/", headers={"host": "example.com"})
    assert "upgrade-insecure-requests" in res.headers["Content-Security-Policy"]
    assert "preload" not in res.headers["Strict-Transport-Security"]
    preload = make_client(**PRODUCTION, hsts_preload=True).get("/", headers={"host": "example.com"})
    assert preload.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains; preload"
