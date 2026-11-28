"""H9 hardening: the strict CSP, violation reports, request size limits and the other headers."""

import datetime as dt
import logging
import re

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from backend import default_pages, og, worker
from backend.headers import REPORT_PATH
from backend.logs import redact
from backend.models import EmailToken, Page, UserSession
from backend.templating import focal_classes

from .conftest import APP_URL, BASE_URL, make_settings, sign_in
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
        # Case-insensitive, like HTML itself (<STYLE>, onClick=).
        assert not re.search(r"<[^>]+\sstyle\s*=", page, re.I), f"{url} has a style attribute"
        assert not re.search(r"<[^>]+\son[a-z]+\s*=", page, re.I), f"{url} has an inline event handler"
        for tag in re.findall(r"<style\b[^>]*>", page, re.I):
            assert f'nonce="{nonce}"' in tag, url
        for tag in re.findall(r"<script\b[^>]*>", page, re.I):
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
    assert client.get("/media/yok/yok.jpg").headers["Cross-Origin-Resource-Policy"] == "cross-origin"


def test_https_sites_upgrade_requests_and_may_preload_hsts(make_client):
    plain = make_client().get("/").headers["Content-Security-Policy"]
    assert "upgrade-insecure-requests" not in plain
    https = make_client(**PRODUCTION)
    res = https.get("/", headers={"host": "example.com"})
    assert "upgrade-insecure-requests" in res.headers["Content-Security-Policy"]
    assert "preload" not in res.headers["Strict-Transport-Security"]
    preload = make_client(**PRODUCTION, hsts_preload=True).get("/", headers={"host": "example.com"})
    assert preload.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains; preload"


# --- Logs ------------------------------------------------------------------


def test_redaction_of_personal_data_and_secrets():
    token = "q8Zr4kP2wX9mN7vB3cL6tY1uI5oE0aS8dF2gH4jK6lZ"
    line = (
        f"login failed for ayse.yilmaz@example.com from 85.105.12.34 and 2001:db8:85a3:0:0:8a2e:370:7334; "
        f"GET /panel/sifre?token={token}&x=1; cookie __Host-psikopedi_session={token}; "
        f'{{"password": "hunter2", "code": "123456"}}; Authorization: Bearer eyJhbGciOi.abc.def; bare {token}'
    )
    out = redact(line)
    for secret in ("ayse.yilmaz", "example.com", "85.105.12.34", "8a2e", token, "hunter2", "123456", "eyJhbGciOi"):
        assert secret not in out, secret
    assert "85.105.12.x" in out and "2001:db8:85a3::x" in out and "[email]" in out
    # What makes logs useful stays: slugs, hex digests (asset names), times.
    kept = "GET /yazi/kaygi-ve-uyku-iliskisi-hakkinda-bilmeniz-gerekenler-2024 /static/site.3f9a2b7c4d5e6f708192a3b4c5d6e7f8.css 12:34:56"
    assert redact(kept) == kept


def test_every_log_record_is_redacted(client, caplog):
    """Installed by create_app: application loggers, uvicorn's access log and tracebacks."""
    from uvicorn.logging import AccessFormatter

    with caplog.at_level(logging.INFO):
        logging.getLogger("psikopedi.test").warning("user %s signed in", "ali@example.org")
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "85.105.12.34:5151",
            "GET",
            "/onizleme?token=Abc123Abc123Abc123Abc123Abc123Abc12",
            "1.1",
            200,
        )
        try:
            raise ValueError("duplicate key (email)=(veli@example.org)")
        except ValueError:
            logging.getLogger("psikopedi.test").exception("could not save")
    app, access, failed = caplog.records[-3:]
    assert app.getMessage() == "user [email] signed in"
    formatted = AccessFormatter(fmt="%(client_addr)s %(request_line)s %(status_code)s").format(access)
    assert "85.105.12.x" in formatted and "Abc123" not in formatted and "200" in formatted
    assert "veli@" not in caplog.text and "[email]" in failed.exc_text


def test_console_e_mails_keep_their_links(capsys):
    """Local development reads invitation links from the console, so they are printed, not logged."""
    from backend.mail import Mail, Mailer

    Mailer(make_settings(mail_backend="console")).send(
        Mail(
            to="yeni@example.org",
            subject="Davet",
            body="https://x/panel/davet?token=Abc123Abc123Abc123Abc123Abc123Abc12",
        )
    )
    assert "token=Abc123Abc123Abc123Abc123Abc123Abc12" in capsys.readouterr().out


# --- Cleanup ---------------------------------------------------------------


def test_cleanup_deletes_ended_sessions_and_spent_links(client, editor, clean_db):
    sign_in(client, editor)
    now = dt.datetime.now(dt.UTC)
    old = now - dt.timedelta(days=8)
    with Session(clean_db) as db, db.begin():
        db.add_all(
            [
                UserSession(user_id=editor.id, token_hash="a" * 64, expires_at=old),
                UserSession(
                    user_id=editor.id, token_hash="b" * 64, expires_at=now + dt.timedelta(days=1), revoked_at=old
                ),
                UserSession(user_id=editor.id, token_hash="c" * 64, expires_at=now - dt.timedelta(days=1)),  # recent
                EmailToken(user_id=editor.id, purpose="reset", token_hash="d" * 64, expires_at=old),
                EmailToken(user_id=editor.id, purpose="invite", token_hash="e" * 64, expires_at=now, used_at=old),
                EmailToken(
                    user_id=editor.id, purpose="reset", token_hash="f" * 64, expires_at=now + dt.timedelta(hours=1)
                ),
            ]
        )
    # As the application role, the way the worker runs.
    engine = create_engine(APP_URL)
    try:
        assert worker.clean_up(sessionmaker(bind=engine)) == {"sessions": 2, "email_tokens": 2}
    finally:
        engine.dispose()
    with Session(clean_db) as db:
        hashes = set(db.scalars(select(UserSession.token_hash))) | set(db.scalars(select(EmailToken.token_hash)))
    assert {"c" * 64, "f" * 64} <= hashes and not {"a" * 64, "b" * 64, "d" * 64, "e" * 64} & hashes
    assert len(client.get("/api/v1/auth/sessions").json()) == 1  # the live session is untouched


def test_queries_have_a_time_limit(clean_db):
    from backend.database import make_engine

    engine = make_engine(APP_URL)
    try:
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SHOW statement_timeout").scalar() == "15s"
    finally:
        engine.dispose()


# --- Privacy, comment rules, security.txt ------------------------------------


def test_default_pages_are_added_once_and_never_overwritten(client, clean_db):
    with Session(clean_db) as db:
        assert default_pages.add_missing(db) == ["gizlilik", "yorum-kurallari", "guvenlik"]
        db.commit()
        db.execute(update(Page).where(Page.slug == "gizlilik").values(title="Gizlilik politikamız"))
        db.commit()
        assert default_pages.add_missing(db) == []
        db.commit()
        assert db.scalar(select(Page.title).where(Page.slug == "gizlilik")) == "Gizlilik politikamız"
    privacy = client.get("/gizlilik")
    assert privacy.status_code == 200 and "localStorage" in privacy.text and "Turnstile" in privacy.text
    assert "[" not in re.sub(r"<[^>]+>", "", privacy.text.split("<main")[1].split("</main>")[0])  # no placeholders
    footer = client.get("/").text.split("<footer")[1]
    assert 'href="/gizlilik"' in footer and 'href="/yorum-kurallari"' in footer
    post = client.get("/yazi/kaygi-ve-uyku-iliskisi").text
    assert 'href="/yorum-kurallari"' in post  # next to the comment form


def test_security_txt(make_client, clean_db):
    assert make_client().get("/.well-known/security.txt").status_code == 404  # no contact configured
    c = make_client(security_contact="guvenlik@example.com")
    res = c.get("/.well-known/security.txt")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/plain")
    fields = dict(line.split(": ", 1) for line in res.text.strip().splitlines())
    assert fields["Contact"] == "mailto:guvenlik@example.com"
    assert fields["Canonical"] == f"{BASE_URL}/.well-known/security.txt"
    expires = dt.datetime.strptime(fields["Expires"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    assert dt.timedelta(days=30) < expires - dt.datetime.now(dt.UTC) < dt.timedelta(days=365)
    assert "Policy" not in fields
    with Session(clean_db) as db:
        default_pages.add_missing(db)
        db.commit()
    assert f"Policy: {BASE_URL}/guvenlik" in c.get("/.well-known/security.txt").text
    assert c.get("/guvenlik").status_code == 200


def test_share_image_follows_the_site_tagline():
    assert og.site_tagline({"tagline": "Kendi sözümüz"}) == "Kendi sözümüz"
    assert og.site_tagline({"tagline": ""}) == og.DEFAULT_TAGLINE
    assert og.version("a") != og.version("b")


def test_api_answers_are_never_cached_or_rendered(client, auth_headers):
    for url in ("/api/v1/auth/session", "/api/articles", "/api/v1/admin/posts"):
        headers = client.get(url).headers
        assert headers["Cache-Control"] == "no-store", url
        assert headers["Content-Disposition"] == 'attachment; filename="api.json"', url
    assert client.get("/").headers["Cache-Control"] != "no-store"  # pages keep their CDN cache


# --- Notices after sign-in changes (ASVS 2.2.3, 2.5.5) -----------------------


def test_the_owner_is_told_about_every_sign_in_change(client, make_member, make_client):
    from backend.mail import SECURITY_NOTICES

    member = make_member()
    headers = {"X-CSRF-Token": sign_in(client, member)}
    outbox = client.app.state.mailer.outbox

    def notices() -> list[str]:
        return [m.body for m in outbox if m.to == member.email and m.subject.endswith("güvenlik değişikliği")]

    new = member.password + "-yeni"
    assert (
        client.post(
            "/api/v1/auth/password", json={"current_password": member.password, "new_password": new}, headers=headers
        ).status_code
        == 200
    )
    assert SECURITY_NOTICES["password.changed"] in notices()[-1]
    assert "/panel/sifremi-unuttum" in notices()[-1]

    admin = make_client()
    sign_in(admin, make_member("admin"))
    assert admin.post(f"/api/v1/team/users/{member.id}/reset-2fa").status_code == 204
    assert any(
        SECURITY_NOTICES["2fa.reset"] in body
        for body in [m.body for m in admin.app.state.mailer.outbox if m.to == member.email]
    )


def test_values_cannot_forge_log_lines(client, caplog):
    with caplog.at_level(logging.INFO):
        logging.getLogger("psikopedi.test").warning("name %s", "ali\n2026-01-01 ERROR fake record")
        logging.getLogger("psikopedi.test").warning("count %d of %s", 3, {"a": 1})
    forged, counted = caplog.records[-2:]
    assert forged.getMessage() == r"name ali\n2026-01-01 ERROR fake record"  # one line, the break shown as \n
    assert counted.getMessage() == "count 3 of {'a': 1}"


def test_refused_access_is_logged(client, make_member, caplog):
    from backend.permissions import Role

    sign_in(client, make_member(Role.AUTHOR))
    with caplog.at_level(logging.WARNING, logger="psikopedi"):
        assert client.get("/api/v1/team/users").status_code == 403
    assert "access denied: GET /api/v1/team/users" in caplog.text
