"""Readers' likes and comments (H7): no accounts, pre-moderation, spam checks, moderation in the panel."""

import asyncio
import hashlib
import time

import httpx
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from backend import likes
from backend.crypto import comment_form_token
from backend.models import AuditLog, Comment, PostLike

from .conftest import SECRET_KEY, publishable, sign_in

POSTS = "/api/v1/admin/posts"
MOD = "/api/v1/admin/comments"
VISITOR = hashlib.sha256(b"random id kept by one browser").hexdigest()


def _published(client, **fields):
    res = client.post(POSTS, json=publishable(**{"title": "Etkileşim Yazısı", "category": "farkindalik", **fields}))
    assert res.status_code == 201, res.text
    post = res.json()
    res = client.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"})
    assert res.status_code == 200, res.text
    return res.json()


def _token(age: int = 10) -> str:
    return comment_form_token(SECRET_KEY, int(time.time()) - age)


def _comment(client, post, *, name="Okur", body="Çok iyi bir yazı, teşekkürler.", **extra):
    payload = {"name": name, "body": body, "form_token": _token(), **extra}
    return client.post(f"/api/posts/{post['id']}/comments", json=payload)


def _queue(client, status="pending"):
    return client.get(MOD, params={"status": status}).json()


def _like(client, post, liked=True, visitor=VISITOR):
    return client.post(f"/api/posts/{post['id']}/like", json={"visitor": visitor, "liked": liked})


@pytest.fixture
def post(client, auth_headers):
    return _published(client)


# --- Likes -----------------------------------------------------------------


def test_one_like_per_browser(client, post, clean_db):
    assert _like(client, post).json() == {"liked": True, "count": 1}
    assert _like(client, post).json() == {"liked": True, "count": 1}  # the same browser again
    other = hashlib.sha256(b"another browser").hexdigest()
    assert _like(client, post, visitor=other).json()["count"] == 2
    assert _like(client, post, liked=False).json() == {"liked": False, "count": 1}
    assert _like(client, post, liked=False).json()["count"] == 1  # nothing to take back twice
    assert client.get(f"/api/articles/{post['slug']}").json()["like_count"] == 1
    # The database keeps a keyed hash, not what the browser sent.
    with Session(clean_db) as db:
        stored = db.scalars(select(PostLike.visitor)).all()
    assert stored and VISITOR not in stored and other not in stored


def test_likes_do_not_touch_the_post_version(client, post):
    _like(client, post)
    res = client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "title": "Yeni Başlık"})
    assert res.status_code == 200, res.text  # no 409: a like is not an edit


def test_twenty_simultaneous_likes_from_one_browser_count_once(client, post):
    async def burst():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as c:
            return await asyncio.gather(
                *[c.post(f"/api/posts/{post['id']}/like", json={"visitor": VISITOR, "liked": True}) for _ in range(20)]
            )

    responses = asyncio.run(burst())
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses if r.status_code != 200]
    assert client.get(f"/api/articles/{post['slug']}").json()["like_count"] == 1


@pytest.mark.parametrize("visitor", ["", "x" * 64, VISITOR.upper(), VISITOR[:-1]])
def test_visitor_must_be_a_sha256(client, post, visitor):
    assert _like(client, post, visitor=visitor).status_code == 422


def test_only_published_posts_can_be_liked(client, auth_headers):
    draft = client.post(POSTS, json=publishable(title="Taslak", category="farkindalik")).json()
    assert _like(client, draft).status_code == 404
    assert client.post("/api/posts/99999/like", json={"visitor": VISITOR, "liked": True}).status_code == 404


def test_likes_are_rate_limited_per_ip(make_client, auth_headers, client, post):
    limited = make_client(likes_per_minute=3)
    for i in range(3):
        assert _like(limited, post, visitor=hashlib.sha256(str(i).encode()).hexdigest()).status_code == 200
    res = _like(limited, post)
    assert res.status_code == 429 and int(res.headers["retry-after"]) > 0


def test_like_spikes_show_on_the_dashboard(client, auth_headers, post, clean_db, monkeypatch):
    monkeypatch.setattr(likes, "SPIKE_PER_HOUR", 2)
    for i in range(3):
        _like(client, post, visitor=hashlib.sha256(str(i).encode()).hexdigest())
    stats = client.get(f"{MOD}/stats").json()
    assert stats["like_spikes"] == [{"post_id": post["id"], "title": post["title"], "likes_last_hour": 3}]


# --- Submitting comments ---------------------------------------------------


def test_comments_wait_for_moderation(client, post):
    res = _comment(client, post)
    assert res.status_code == 202 and "onaylandıktan sonra" in res.json()["message"]
    # Not on the page, not in the public API, not counted.
    page = client.get(f"/yazi/{post['slug']}").text
    assert "Çok iyi bir yazı" not in page and "Henüz yorum yok" in page
    assert client.get(f"/api/posts/{post['id']}/comments").json() == []
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 0
    assert "1 yorum" not in client.get("/").text

    pending = _queue(client)
    assert [(c["author_name"], c["status"]) for c in pending] == [("Okur", "pending")]
    assert client.post(f"{MOD}/{pending[0]['id']}/approve").status_code == 200
    assert "Çok iyi bir yazı, teşekkürler." in client.get(f"/yazi/{post['slug']}").text
    assert [c["body"] for c in client.get(f"/api/posts/{post['id']}/comments").json()] == [
        "Çok iyi bir yazı, teşekkürler."
    ]
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 1


def test_comments_are_plain_text(client, post):
    body = (
        'Bak: <img src=x onerror=alert(1)> ve <script>alert("x")</script>\nikinci satır https://example.org/a?b=1&c=2.'
    )
    _comment(client, post, body=body, name="<b>Kalın</b>")
    client.post(f"{MOD}/{_queue(client)[0]['id']}/approve")
    page = client.get(f"/yazi/{post['slug']}").text
    assert "&lt;img src=x onerror=alert(1)&gt;" in page and "<img src=x" not in page
    assert "&lt;script&gt;" in page and '<script>alert("x")' not in page
    assert "&lt;b&gt;Kalın&lt;/b&gt;" in page
    assert '<a href="https://example.org/a?b=1&amp;c=2" rel="nofollow ugc noopener">' in page  # the dot stays outside
    assert "<br>\nikinci satır" in page


def test_names_and_bodies_are_checked(client, post):
    assert _comment(client, post, name="   ").status_code == 422
    assert _comment(client, post, name="x" * 41).status_code == 422
    assert _comment(client, post, body=" \n ").status_code == 422
    assert _comment(client, post, body="x" * 2001).status_code == 422
    assert _comment(client, post, name="  İki   Boşluk  ").status_code == 202
    assert _queue(client)[0]["author_name"] == "İki Boşluk"


@pytest.mark.parametrize(
    "extra",
    [
        lambda: {"website": "http://spam.example"},  # the honeypot is filled
        lambda: {"form_token": _token(age=0)},  # sent the moment the page loaded
        lambda: {"form_token": _token(age=3 * 86400)},  # page open for days
        lambda: {"form_token": "1700000000.forged"},
        lambda: {"form_token": ""},
    ],
    ids=["honeypot", "too-fast", "too-old", "forged", "missing"],
)
def test_bot_like_submissions_are_refused(client, post, extra):
    res = _comment(client, post, **extra())  # tokens made now, not at collection time
    assert res.status_code == 400, res.text
    assert _queue(client) == []


class FakeTurnstile:
    site_key = "test-site-key"

    def verify(self, token):
        return token == "good-token"


def test_the_bot_check_token_is_required_when_enabled(client, post):
    client.app.state.bot_check = FakeTurnstile()
    assert _comment(client, post).status_code == 400  # no token
    assert _comment(client, post, bot_token="forged").status_code == 400
    assert _comment(client, post, bot_token="good-token").status_code == 202
    assert 'data-bot-key="test-site-key"' in client.get(f"/yazi/{post['slug']}").text


def test_turnstile_is_allowed_by_the_csp_only_when_used(make_client):
    plain = make_client().get("/").headers["Content-Security-Policy"]
    assert "cloudflare" not in plain
    on = make_client(bot_check="turnstile", turnstile_site_key="k", turnstile_secret_key="s").get("/")
    csp = on.headers["Content-Security-Policy"]
    assert "script-src 'self' https://challenges.cloudflare.com" in csp
    assert "frame-src 'self' https://challenges.cloudflare.com" in csp


def test_comments_are_rate_limited_per_ip(make_client, client, post):
    limited = make_client(comments_per_minute=2)
    assert [_comment(limited, post, body=f"Yorum {i}").status_code for i in range(3)] == [202, 202, 429]


def test_closed_posts_take_no_comments(client, auth_headers, make_member, make_client, clean_db):
    closed = _published(client, title="Kapalı Yazı", allow_comments=False)
    assert _comment(client, closed).status_code == 403
    assert "yeni yorumlara kapalı" in client.get(f"/yazi/{closed['slug']}").text

    admin = make_client()
    sign_in(admin, make_member("admin"))
    assert admin.put("/api/v1/admin/settings/comments", json={"close_after_days": 30}).status_code == 200
    old = _published(client, title="Eski Yazı")
    with Session(clean_db) as db:
        db.execute(text("UPDATE posts SET published_at = now() - interval '40 days' WHERE id = :id"), {"id": old["id"]})
        db.commit()
    assert _comment(client, old).status_code == 403
    assert _comment(client, _published(client, title="Yeni Yazı")).status_code == 202


def test_only_published_posts_take_comments(client, auth_headers):
    draft = client.post(POSTS, json=publishable(title="Taslak", category="farkindalik")).json()
    assert _comment(client, draft).status_code == 404


# --- Flags -----------------------------------------------------------------


def test_suspicious_comments_are_flagged_and_listed_first(client, post):
    _comment(client, post, name="Normal", body="Güzel yazı.")
    _comment(client, post, name="Kaba", body="Bu ne Şerefsiz bir yazı")
    _comment(client, post, name="Bağlantıcı", body="https://a.example https://b.example https://c.example")
    _comment(client, post, name="Tekrar", body="güzel   YAZI.")  # same text as the first one
    queue = _queue(client)
    assert [c["author_name"] for c in queue[:3]] == ["Kaba", "Bağlantıcı", "Tekrar"]  # flagged, oldest first
    assert {c["author_name"]: c["flags"] for c in queue} == {
        "Normal": [],
        "Kaba": ["words"],
        "Bağlantıcı": ["links"],
        "Tekrar": ["duplicate"],
    }
    assert client.get(f"{MOD}/stats").json() | {"like_spikes": []} == {
        "pending": 4,
        "flagged": 3,
        "like_spikes": [],
        "spike_threshold": likes.SPIKE_PER_HOUR,
    }


def test_harmless_words_are_not_flagged(client, post):
    _comment(client, post, body="Sıkıntılı günlerde maliyet hesabı yapmak zor; gotik müzik dinliyorum.")
    assert _queue(client)[0]["flags"] == []


# --- Replies and moderation -----------------------------------------------


def test_reader_replies_join_an_approved_comment(client, post):
    _comment(client, post, name="İlk")
    first = _queue(client)[0]
    assert _comment(client, post, name="Yanıt", parent_id=first["id"]).status_code == 422  # not approved yet
    client.post(f"{MOD}/{first['id']}/approve")
    assert _comment(client, post, name="Yanıt", parent_id=first["id"]).status_code == 202
    assert _comment(client, post, parent_id=999999).status_code == 422
    answer = _queue(client)[0]
    assert answer["parent_id"] == first["id"] and answer["parent_excerpt"].startswith("Çok iyi")


def test_team_replies_are_published_with_a_badge(client, post, editor):
    _comment(client, post, name="Soran")
    question = _queue(client)[0]
    res = client.post(f"{MOD}/{question['id']}/reply", json={"body": "Teşekkür ederiz!"})
    assert res.status_code == 201 and res.json()["is_team"] and res.json()["status"] == "approved"
    # Replying to a waiting comment approves it as well.
    assert _queue(client) == [] and len(_queue(client, "approved")) == 2
    page = client.get(f"/yazi/{post['slug']}").text
    assert "Teşekkür ederiz!" in page and f'<a class="team-badge" href="/yazar/{editor.username}">Yazar</a>' in page
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 2
    # A reply to the team's reply joins the same thread (one level).
    again = client.post(f"{MOD}/{res.json()['id']}/reply", json={"body": "Bir ek daha."}).json()
    assert again["parent_id"] == question["id"]


def test_deleting_a_comment_takes_its_replies_and_is_audited(client, post, clean_db):
    _comment(client, post)
    top = _queue(client)[0]
    client.post(f"{MOD}/{top['id']}/reply", json={"body": "Yanıt."})
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 2
    assert client.delete(f"{MOD}/{top['id']}").status_code == 204
    assert client.get(f"/api/posts/{post['id']}/comments").json() == []
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 0
    with Session(clean_db) as db:
        actions = db.scalars(select(AuditLog.action).where(AuditLog.target_type == "comment")).all()
    assert {"comment.approved", "comment.replied", "comment.deleted"} <= set(actions)
    assert client.delete(f"{MOD}/{top['id']}").status_code == 404


def test_bulk_moderation(client, post):
    for i in range(3):
        _comment(client, post, body=f"Toplu yorum {i}")
    ids = [c["id"] for c in _queue(client)]
    assert client.post(f"{MOD}/bulk", json={"ids": ids[:2], "action": "approve"}).json()["done"] == ids[:2]
    assert client.post(f"{MOD}/bulk", json={"ids": ids[2:], "action": "delete"}).json()["done"] == ids[2:]
    assert _queue(client) == [] and len(_queue(client, "approved")) == 2
    assert client.get(f"/api/articles/{post['slug']}").json()["comment_count"] == 2


def test_authors_cannot_moderate(client, post, make_member, make_client):
    _comment(client, post)
    author = make_client()
    sign_in(author, make_member("author"))
    comment_id = _queue(client)[0]["id"]
    for method, path in [
        ("get", MOD),
        ("get", f"{MOD}/stats"),
        ("post", f"{MOD}/{comment_id}/approve"),
        ("delete", f"{MOD}/{comment_id}"),
        ("post", f"{MOD}/{comment_id}/reply"),
        ("post", f"{MOD}/bulk"),
    ]:
        kwargs = {"json": {"body": "x", "ids": [comment_id], "action": "delete"}} if method == "post" else {}
        assert getattr(author, method)(path, **kwargs).status_code == 403, path


# --- What is stored ---------------------------------------------------------


def test_no_reader_email_or_ip_is_stored(clean_db):
    columns = inspect(clean_db)
    for table in ("comments", "post_likes"):
        names = {c["name"] for c in columns.get_columns(table)}
        assert not {n for n in names if any(w in n for w in ("mail", "ip", "address", "agent", "cookie"))}, table


def test_pending_comments_never_leak_through_the_home_page_or_listings(client, post, clean_db):
    _comment(client, post, body="Gizli bekleyen yorum metni")
    for url in ("/", f"/yazi/{post['slug']}", "/kategori/farkindalik", f"/api/articles/{post['slug']}"):
        assert "Gizli bekleyen" not in client.get(url).text, url
    with Session(clean_db) as db:
        assert db.scalar(select(Comment.status)) == "pending"
