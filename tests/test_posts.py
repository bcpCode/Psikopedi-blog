"""Posts: writing, the publishing workflow, revisions, slugs, featuring, trash and visibility."""

import datetime as dt

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend import publishing
from backend.models import Post, PostStatus
from backend.utils import slugify
from backend.worker import run_once

from .conftest import publishable, sign_in

POSTS = "/api/v1/admin/posts"

DOC = {
    "type": "doc",
    "content": [
        {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "Neden önemli?"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "Öz şefkat, kendine bir dost gibi davranmaktır."}]},
        {
            "type": "image",
            "attrs": {
                "src": "/ornek/kedi.jpg",
                "alt": "Pencerede kedi",
                "align": "left",
                "size": "small",
                "caption": "Sakin bir an",
            },
        },
    ],
}


def _create(client, **fields):
    res = client.post(POSTS, json=publishable(**{"title": "Yeni Yazı", "category": "farkindalik", **fields}))
    assert res.status_code == 201, res.text
    return res.json()


def _act(client, post, action, **extra):
    return client.post(f"{POSTS}/{post['id']}/transition", json={"action": action, **extra})


def _publish(client, post):
    res = _act(client, post, "publish")
    assert res.status_code == 200, res.text
    return res.json()


def _public(client, slug):
    return client.get(f"/api/articles/{slug}", follow_redirects=False)


# --- Writing ---------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"Cookie": "__Host-psikopedi_session=forged-session-token"}])
def test_post_endpoints_need_a_session(client, headers):
    assert client.post(POSTS, json={"title": "x"}, headers=headers).status_code == 401
    assert client.patch(f"{POSTS}/1", json={"title": "x", "version": 1}, headers=headers).status_code == 401
    assert client.delete(f"{POSTS}/1", headers=headers).status_code == 401
    assert client.get(POSTS, headers=headers).status_code == 401


def test_new_posts_are_drafts_rendered_from_editor_json(client, auth_headers):
    post = _create(client, content_json=DOC, excerpt="Kısa özet", tags=["öz şefkat", "Kaygı"])
    assert post["status"] == "draft" and post["version"] == 1
    assert post["slug"] == "yeni-yazi"
    assert '<h2 id="neden-onemli">' in post["content_html"]
    assert 'class="align-left size-small"' in post["content_html"]
    assert post["toc"] == [{"level": 2, "id": "neden-onemli", "text": "Neden önemli?"}]
    assert {t["name"] for t in post["tags"]} == {"Kaygı", "öz şefkat"}
    assert post["author"]["name"] == "Editor 1"


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "x" * 201},
        {"title": "ok", "cover_media_id": "not-a-uuid"},
        {"title": "ok", "cover_media_id": "00000000-0000-0000-0000-000000000000"},
        {
            "title": "ok",
            "content_json": {
                "type": "doc",
                "content": [{"type": "image", "attrs": {"src": "https://tracker.example/p.gif"}}],
            },
        },
        {"title": "ok", "category": "spor"},
        {"title": "ok", "content_json": {"type": "doc", "content": [{"type": "iframe"}]}},
        {"title": "ok", "content_json": DOC, "content_html": "<p>both</p>"},
        {"title": "ok", "tags": ["x"] * 11},
        {"title": "ok", "canonical_url": "http://example.com"},
        {"title": "ok", "slug": "Büyük Harf"},
    ],
)
def test_invalid_posts_are_refused(client, auth_headers, payload):
    payload.setdefault("category", "farkindalik")
    assert client.post(POSTS, json=payload).status_code == 422


@pytest.mark.parametrize("field", ["title", "excerpt", "content_html"])
def test_nul_characters_are_refused(client, auth_headers, field):
    assert client.post(POSTS, json={"title": "ok", "category": "iliskiler", field: "a\x00b"}).status_code == 422


def test_nul_characters_inside_editor_json_are_refused(client, auth_headers):
    doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "a\x00b"}]}]}
    assert client.post(POSTS, json={"title": "ok", "category": "iliskiler", "content_json": doc}).status_code == 422


@pytest.mark.parametrize(
    "dirty",
    [
        "<script>alert(1)</script>",
        '<img src=x onerror="alert(1)">',
        '<a href="javascript:alert(1)">tıkla</a>',
        '<a href="JaVaScRiPt:alert(1)">tıkla</a>',
        '<p style="background:url(javascript:alert(1))">x</p>',
        '<svg onload="alert(1)"></svg>',
        '<iframe src="https://evil.example"></iframe>',
        "<object data=evil.swf></object>",
        '<div style="width: expression(alert(1))">x</div>',
        '<form action="https://evil.example"><input name=x></form>',
        "<math><mtext><table><mglyph><style><img src=x onerror=alert(1)></style></mglyph></table></mtext></math>",
        '<a href="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==">x</a>',
    ],
)
def test_dangerous_html_never_reaches_content(client, auth_headers, dirty):
    post = _create(client, content_html=f"<p>Merhaba</p>{dirty}")
    html = post["content_html"].lower()
    for bad in (
        "<script",
        "onerror",
        "onload",
        "javascript:",
        "<iframe",
        "<object",
        "style=",
        "<form",
        "<svg",
        "data:",
    ):
        assert bad not in html, (bad, html)


def test_new_tags_need_an_editor(client, make_member, make_client):
    editor_client = make_client()
    sign_in(editor_client, make_member())
    _create(editor_client, tags=["Uyku"])
    sign_in(client, make_member("author"))
    assert _create(client, tags=["uyku"])["tags"][0]["name"] == "Uyku"  # existing tag, case-insensitive
    res = client.post(POSTS, json={"title": "x", "category": "iliskiler", "tags": ["Yepyeni"]})
    assert res.status_code == 422 and "editör" in res.json()["detail"]


def test_duplicate_titles_get_unique_slugs(client, auth_headers):
    slugs = [_create(client, title="Yalnızlık ve İnternet İlişkisi")["slug"] for _ in range(3)]
    assert slugs == [
        "yalnizlik-ve-internet-iliskisi",
        "yalnizlik-ve-internet-iliskisi-2",
        "yalnizlik-ve-internet-iliskisi-3",
    ]


def test_long_titles_get_slugs_that_fit_the_column(client, auth_headers):
    title = ("Çok uzun bir başlık " * 10)[:200]
    slugs = [_create(client, title=title)["slug"] for _ in range(2)]
    assert all(len(s) <= 200 for s in slugs) and slugs[1] == f"{slugs[0]}-2"


def test_slugify_handles_turkish_characters():
    assert slugify("Çocuklarda Öğrenme Güçlüğü") == "cocuklarda-ogrenme-guclugu"
    assert slugify("İstanbul'da Işık") == "istanbul-da-isik"
    assert slugify("!!!") == "makale"


def test_huge_ids_are_refused(client, auth_headers):
    too_big = 2**31
    assert client.patch(f"{POSTS}/{too_big}", json={"title": "x", "version": 1}).status_code == 422
    assert client.delete(f"{POSTS}/{too_big}").status_code == 422
    assert client.get(f"{POSTS}/9999").status_code == 404


# --- Updating --------------------------------------------------------------


def test_update_needs_the_current_version(client, auth_headers):
    post = _create(client)
    first = client.patch(f"{POSTS}/{post['id']}", json={"version": 1, "excerpt": "Bir"})
    assert first.status_code == 200 and first.json()["version"] == 2
    stale = client.patch(f"{POSTS}/{post['id']}", json={"version": 1, "excerpt": "İki"})
    assert stale.status_code == 409  # someone else saved in between
    assert client.get(f"{POSTS}/{post['id']}").json()["excerpt"] == "Bir"


def test_draft_slug_follows_the_title_until_published(client, auth_headers):
    post = _create(client, title="İlk Başlık")
    post = client.patch(f"{POSTS}/{post['id']}", json={"version": 1, "title": "İkinci Başlık"}).json()
    assert post["slug"] == "ikinci-baslik"
    post = _publish(client, post)
    post = client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "title": "Üçüncü Başlık"}).json()
    assert post["slug"] == "ikinci-baslik"  # published links must not break


def test_changed_slug_of_a_published_post_redirects(client, auth_headers):
    post = _publish(client, _create(client, title="Eski Adres"))
    moved = client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "slug": "yeni-adres"}).json()
    assert moved["slug"] == "yeni-adres"
    res = _public(client, "eski-adres")
    assert res.status_code == 301 and res.headers["location"] == "/api/articles/yeni-adres"
    assert _public(client, "yeni-adres").status_code == 200
    # Another post cannot take the old address while it still redirects.
    assert _create(client, title="Eski Adres")["slug"] == "eski-adres-2"


def test_minor_edits_keep_the_update_date(client, auth_headers):
    post = _publish(client, _create(client))
    first_date = post["content_updated_at"]
    post = client.patch(
        f"{POSTS}/{post['id']}", json={"version": post["version"], "excerpt": "Yazım düzeltmesi", "minor": True}
    ).json()
    assert post["content_updated_at"] == first_date
    post = client.patch(
        f"{POSTS}/{post['id']}", json={"version": post["version"], "excerpt": "Yeni bölüm eklendi"}
    ).json()
    assert post["content_updated_at"] > first_date


# --- Revisions -------------------------------------------------------------


def test_revisions_can_be_listed_and_restored(client, auth_headers, clean_db):
    post = _create(client, title="Taslak", content_html="<p>Birinci hâli</p>")
    # Rapid saves by the same person merge into one revision (autosave)...
    post = client.patch(f"{POSTS}/{post['id']}", json={"version": 1, "content_html": "<p>İkinci hâli</p>"}).json()
    assert len(client.get(f"{POSTS}/{post['id']}/revisions").json()) == 1
    # ...a save by someone else, or after a while, starts a new one.
    with Session(clean_db) as db:
        db.execute(
            __import__("sqlalchemy").text("UPDATE post_revisions SET updated_at = updated_at - interval '1 hour'")
        )
        db.commit()
    post = client.patch(
        f"{POSTS}/{post['id']}", json={"version": post["version"], "content_html": "<p>Üçüncü hâli</p>"}
    ).json()
    revisions = client.get(f"{POSTS}/{post['id']}/revisions").json()
    assert len(revisions) == 2
    oldest = client.get(f"{POSTS}/{post['id']}/revisions/{revisions[-1]['id']}").json()
    assert "İkinci" in oldest["content_html"]

    restored = client.post(f"{POSTS}/{post['id']}/revisions/{revisions[-1]['id']}/restore").json()
    assert "İkinci" in restored["content_html"]
    assert len(client.get(f"{POSTS}/{post['id']}/revisions").json()) == 3  # the restore is recorded too


# --- Workflow --------------------------------------------------------------


def test_author_workflow(client, make_member, make_client):
    sign_in(client, make_member("author"))
    post = _create(client)
    assert _act(client, post, "publish").status_code == 403  # authors cannot publish
    assert _act(client, post, "schedule", scheduled_at="2099-01-01T09:00:00+03:00").status_code == 403
    submitted = _act(client, post, "submit")
    assert submitted.status_code == 200 and submitted.json()["status"] == "in_review"
    # Still editable while in review, and can be withdrawn.
    assert (
        client.patch(
            f"{POSTS}/{post['id']}",
            json={
                "version": submitted.json()["version"],
                "excerpt": "İncelemedeyken yazarın düzelttiği, yayın için yeterince uzun bir özet.",
            },
        ).status_code
        == 200
    )
    assert _act(client, post, "withdraw").json()["status"] == "draft"
    _act(client, post, "submit")

    editor = make_client()
    sign_in(editor, make_member())
    published = _publish(editor, post)
    assert published["status"] == "published" and published["published_at"]
    # Once published, only an editor changes it.
    res = client.patch(f"{POSTS}/{post['id']}", json={"version": published["version"], "excerpt": "sızma"})
    assert res.status_code == 403
    assert client.delete(f"{POSTS}/{post['id']}").status_code == 403


@pytest.mark.parametrize(
    "start,action,allowed",
    [
        ("draft", "unpublish", False),
        ("draft", "archive", False),
        ("draft", "withdraw", False),
        ("published", "submit", False),
        ("published", "schedule", False),
        ("published", "archive", True),
        ("published", "unpublish", True),
    ],
)
def test_transitions_follow_the_workflow(client, auth_headers, start, action, allowed):
    post = _create(client)
    if start == "published":
        _publish(client, post)
    res = _act(client, post, action, scheduled_at="2099-01-01T09:00:00+03:00")
    assert (res.status_code == 200) is allowed, res.text


def test_republishing_keeps_the_first_publication_date(client, auth_headers):
    post = _publish(client, _create(client))
    _act(client, post, "unpublish")
    again = _publish(client, post)
    assert again["published_at"] == post["published_at"]


def test_scheduling_needs_a_future_time(client, auth_headers):
    post = _create(client)
    assert _act(client, post, "schedule").status_code == 409
    assert _act(client, post, "schedule", scheduled_at="2020-01-01T09:00:00+03:00").status_code == 409
    assert _act(client, post, "schedule", scheduled_at="2099-01-01T09:00:00").status_code == 409  # no time zone
    ok = _act(client, post, "schedule", scheduled_at="2099-01-01T09:00:00+03:00")
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"


def test_scheduled_post_goes_live_at_its_time(client, auth_headers, clean_db):
    post = _create(client, title="Zamanlı Yazı")
    soon = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=10)
    _act(client, post, "schedule", scheduled_at=soon.isoformat())
    factory = sessionmaker(bind=clean_db, expire_on_commit=False)

    with factory() as db:
        assert publishing.publish_due(db, when=soon - dt.timedelta(seconds=1)) == []
    assert _public(client, post["slug"]).status_code == 404

    with factory() as db:  # the clock reaches the scheduled minute
        published = publishing.publish_due(db, when=soon)
        db.commit()
    assert [p.id for p in published] == [post["id"]]
    with Session(clean_db) as db:
        stored = db.get(Post, post["id"])
        assert stored.status == PostStatus.PUBLISHED and stored.published_at == soon
        stored.published_at = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)  # make it visible now
        db.commit()
    assert _public(client, post["slug"]).status_code == 200


def test_worker_round_publishes_due_posts(client, auth_headers, clean_db):
    post = _create(client)
    _act(client, post, "schedule", scheduled_at=(dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)).isoformat())
    with Session(clean_db) as db:
        db.get(Post, post["id"]).scheduled_at = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
        db.commit()
    assert run_once(sessionmaker(bind=clean_db)) == 1
    assert _public(client, post["slug"]).status_code == 200
    assert run_once(sessionmaker(bind=clean_db)) == 0


# --- What readers can see --------------------------------------------------


@pytest.mark.parametrize("state", ["draft", "in_review", "scheduled", "archived", "trash"])
def test_unpublished_posts_are_invisible(client, auth_headers, state):
    post = _create(client, title="Gizli Benzersiz Kelime", tags=["Gizlilik"])
    if state == "in_review":
        _act(client, post, "submit")
    elif state == "scheduled":
        _act(client, post, "schedule", scheduled_at="2099-01-01T09:00:00+03:00")
    elif state == "archived":
        _publish(client, post)
        _act(client, post, "archive")
    elif state == "trash":
        _publish(client, post)
        assert client.delete(f"{POSTS}/{post['id']}").status_code == 204

    assert _public(client, post["slug"]).status_code == 404
    assert _public(client, str(post["id"])).status_code == 404
    listed = [a["slug"] for a in client.get("/api/articles", params={"limit": 100}).json()]
    assert post["slug"] not in listed
    assert client.get("/api/articles", params={"q": "benzersiz"}).json() == []
    assert client.get("/api/articles", params={"tag": "gizlilik"}).json() == []
    assert "gizlilik" not in [t["slug"] for t in client.get("/api/tags").json()]
    counts = {c["slug"]: c["count"] for c in client.get("/api/categories").json()}
    assert counts["farkindalik"] == 1  # only the published sample


def test_trash_and_restore(client, auth_headers, make_member, make_client):
    post = _publish(client, _create(client))
    client.delete(f"{POSTS}/{post['id']}")
    trash = client.get(POSTS, params={"trash": True}).json()
    assert [p["id"] for p in trash] == [post["id"]]
    assert client.post(f"{POSTS}/{post['id']}/undelete").status_code == 200
    assert _public(client, post["slug"]).status_code == 200

    # Permanent deletion: admins only, and only from the trash.
    client.delete(f"{POSTS}/{post['id']}")
    assert client.delete(f"{POSTS}/{post['id']}", params={"permanent": True}).status_code == 403
    admin = make_client()
    sign_in(admin, make_member("admin"))
    assert admin.delete(f"{POSTS}/{post['id']}", params={"permanent": True}).status_code == 204
    assert admin.get(f"{POSTS}/{post['id']}").status_code == 404


def test_permanent_delete_needs_the_trash_first(client, make_member):
    sign_in(client, make_member("admin"))
    post = _create(client)
    assert client.delete(f"{POSTS}/{post['id']}", params={"permanent": True}).status_code == 409


# --- Featured --------------------------------------------------------------


def test_featured_posts_in_editor_order(client, auth_headers):
    a = _publish(client, _create(client, title="Birinci"))
    b = _publish(client, _create(client, title="İkinci"))
    draft = _create(client, title="Taslak")
    assert client.put("/api/v1/admin/featured", json={"post_ids": [b["id"], draft["id"]]}).status_code == 422
    res = client.put("/api/v1/admin/featured", json={"post_ids": [b["id"], a["id"]]})
    assert [p["id"] for p in res.json()] == [b["id"], a["id"]]
    assert [p["slug"] for p in client.get("/api/featured").json()] == [b["slug"], a["slug"]]

    client.put("/api/v1/admin/featured", json={"post_ids": [a["id"]]})
    assert [p["slug"] for p in client.get("/api/featured").json()] == [a["slug"]]
    _act(client, a, "unpublish")  # leaving the site also leaves the featured slots
    assert client.get("/api/featured").json() == []


def test_featuring_needs_an_editor(client, make_member):
    sign_in(client, make_member("author"))
    assert client.put("/api/v1/admin/featured", json={"post_ids": []}).status_code == 403


def test_featured_list_has_a_limit(client, auth_headers):
    assert client.put("/api/v1/admin/featured", json={"post_ids": [1, 2, 3, 4, 5, 6]}).status_code == 422
    assert client.put("/api/v1/admin/featured", json={"post_ids": [1, 1]}).status_code == 422


# --- Listing for the panel -------------------------------------------------


def test_authors_list_only_their_own_posts(client, make_member, make_client):
    other = make_client()
    sign_in(other, make_member("author"))
    _create(other, title="Başkasının")
    sign_in(client, make_member("author"))
    _create(client, title="Benim")
    assert [p["title"] for p in client.get(POSTS).json()] == ["Benim"]
    assert client.get("/api/v1/admin/stats").json()["draft"] == 1


def test_stats_and_filters_for_editors(client, auth_headers):
    _publish(client, _create(client, title="Yayında"))
    _create(client, title="Taslakta")
    assert [p["title"] for p in client.get(POSTS, params={"status": "draft"}).json()] == ["Taslakta"]
    stats = client.get("/api/v1/admin/stats").json()
    assert stats["draft"] == 1 and stats["published"] == 9  # 8 samples + 1


def test_scheduled_publishing_is_audited(client, auth_headers, clean_db):
    from backend.models import AuditLog

    post = _create(client)
    _act(client, post, "schedule", scheduled_at=(dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)).isoformat())
    with Session(clean_db) as db:
        db.get(Post, post["id"]).scheduled_at = dt.datetime.now(dt.UTC)
        db.commit()
    run_once(sessionmaker(bind=clean_db))
    with Session(clean_db) as db:
        entry = db.scalar(select(AuditLog).where(AuditLog.action == "post.published_on_schedule"))
        assert entry is not None and entry.actor_id is None and entry.target_id == post["id"]
