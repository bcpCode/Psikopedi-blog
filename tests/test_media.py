"""Uploads, the media library, images in posts, avatars and serving the files."""

import io
import struct
import zlib

import pytest
from PIL import Image
from sqlalchemy import text
from sqlalchemy.orm import Session

from .conftest import publishable, sign_in

MEDIA = "/api/v1/admin/media"
POSTS = "/api/v1/admin/posts"


# --- Files to upload -------------------------------------------------------


def photo(width=2400, height=1600, color=(180, 120, 60), *, exif=True, fmt="JPEG") -> bytes:
    image = Image.new("RGB", (width, height), color)
    out = io.BytesIO()
    if exif and fmt == "JPEG":
        tags = Image.Exif()
        tags[0x010F] = "SecretCam"  # camera make
        tags[0x8825] = {1: "N", 2: (41.0, 0.0, 0.0), 3: "E", 4: (29.0, 0.0, 0.0)}  # GPS position
        image.save(out, "JPEG", exif=tags, quality=90)
    else:
        image.save(out, fmt)
    return out.getvalue()


def png_claiming(width: int, height: int) -> bytes:
    """A tiny PNG whose header claims a huge size (a decompression bomb would decode to that)."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 64)) + chunk(b"IEND", b"")
    )


def upload(client, data: bytes, filename="fotograf.jpg", content_type="image/jpeg", **fields):
    return client.post(MEDIA, files={"file": (filename, data, content_type)}, data=fields)


@pytest.fixture
def media_client(make_client, tmp_path, editor):
    c = make_client(media_root=tmp_path / "media")
    sign_in(c, editor)
    return c


# --- What gets in ----------------------------------------------------------


def test_upload_makes_web_sizes_without_metadata(media_client):
    res = upload(media_client, photo(), filename="Kutu Nefesi Çalışması.JPG", alt="Pencere önünde nefes")
    assert res.status_code == 201, res.text
    media = res.json()
    assert media["alt"] == "Pencere önünde nefes" and media["width"] == 1600 and media["height"] == 1067
    names = sorted(v["name"] for v in media["variants"])
    assert names == ["1600.jpg", "1600.webp", "480.webp", "960.webp", "og.jpg"]
    assert all("/kutu-nefesi-calismasi-" in v["url"] for v in media["variants"])  # readable file names
    assert media["webp_srcset"].count("w,") == 2

    for variant in media["variants"]:
        res = media_client.get(variant["url"])
        assert res.status_code == 200
        image = Image.open(io.BytesIO(res.content))
        assert (image.width, image.height) == (variant["width"], variant["height"])
        assert not dict(image.getexif()), variant["name"]  # no camera make, no GPS
        assert b"SecretCam" not in res.content
    og = next(v for v in media["variants"] if v["name"] == "og.jpg")
    assert (og["width"], og["height"]) == (1200, 630)


def test_small_images_are_not_upscaled(media_client):
    media = upload(media_client, photo(300, 200)).json()
    assert sorted(v["width"] for v in media["variants"] if v["type"] == "image/webp") == [300]


def test_transparent_png_gets_a_png_fallback(media_client):
    image = Image.new("RGBA", (400, 300), (0, 0, 255, 90))
    out = io.BytesIO()
    image.save(out, "PNG")
    media = upload(media_client, out.getvalue(), filename="logo.png", content_type="image/png").json()
    assert media["has_alpha"] and media["src"].endswith(".png")


@pytest.mark.parametrize(
    "name,data,content_type",
    [
        ("sayfa.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg"),
        (
            "cizim.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><circle r="5"/></svg>',
            "image/svg+xml",
        ),
        ("cizim.jpg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "image/jpeg"),
        ("bomba.png", png_claiming(20_000, 20_000), "image/png"),
        ("uzun.png", png_claiming(13_000, 10), "image/png"),
        ("yarim.jpg", photo()[:300], "image/jpeg"),
        ("belge.pdf", b"%PDF-1.7\n%...", "application/pdf"),
        ("program.exe", b"MZ\x90\x00" + b"\0" * 100, "image/png"),
    ],
)
def test_files_that_are_not_safe_images_are_refused(media_client, name, data, content_type):
    res = upload(media_client, data, filename=name, content_type=content_type)
    assert res.status_code == 422, (name, res.text)


def test_too_large_upload(media_client):
    res = upload(media_client, b"\xff\xd8\xff" + b"\0" * (10 * 1024 * 1024 + 10))
    assert res.status_code == 413


def test_the_same_file_twice_is_one_entry(media_client):
    data = photo(800, 600)
    first = upload(media_client, data)
    second = upload(media_client, data, filename="baska-ad.jpg")
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert len(media_client.get(MEDIA).json()) == 1


def test_uploads_are_rate_limited(make_client, tmp_path, editor):
    c = make_client(media_root=tmp_path / "media", uploads_per_hour=2)
    sign_in(c, editor)
    for color in ((1, 1, 1), (2, 2, 2)):
        assert upload(c, photo(100, 100, color)).status_code == 201
    assert upload(c, photo(100, 100, (3, 3, 3))).status_code == 429


def test_uploading_needs_a_session(client):
    assert upload(client, photo(100, 100)).status_code == 401


# --- Serving ---------------------------------------------------------------


def test_files_are_served_with_safe_headers(media_client):
    media = upload(media_client, photo(500, 400)).json()
    res = media_client.get(media["src"])
    assert res.headers["content-type"] == "image/jpeg"
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert res.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "path",
    [
        "/media/../backend/config.py",
        "/media/..%2F..%2Fbackend%2Fconfig.py",
        "/media/%2e%2e/%2e%2e/.env",
        "/media/0123456789abcdef0123456789abcdef/../../.env",
        "/media/0123456789abcdef0123456789abcdef/x-480.html",
        "/media/0123456789abcdef0123456789abcdef/x-480.webp",
    ],
)
def test_media_paths_cannot_escape(media_client, path):
    assert media_client.get(path).status_code == 404


# --- Library ---------------------------------------------------------------


def test_library_details_and_focal_point(media_client):
    media = upload(media_client, photo(2000, 1000)).json()
    og_before = media_client.get(media["og"]).content
    res = media_client.patch(f"{MEDIA}/{media['id']}", json={"alt": "Sakin bir sabah", "focal_x": 0.9, "focal_y": 0.2})
    assert res.status_code == 200 and res.json()["alt"] == "Sakin bir sabah"
    assert media_client.get(media["og"]).content != og_before  # preview re-cut around the new point
    assert media_client.patch(f"{MEDIA}/{media['id']}", json={"focal_x": 1.5}).status_code == 422
    found = media_client.get(MEDIA, params={"q": "sabah"}).json()
    assert [m["id"] for m in found] == [media["id"]]


def test_authors_change_only_their_own_images(media_client, make_client, make_member, tmp_path):
    mine = upload(media_client, photo(300, 300)).json()  # uploaded by the editor
    author = make_client(media_root=tmp_path / "media")
    sign_in(author, make_member("author"))
    assert author.get(MEDIA).json()[0]["id"] == mine["id"]  # the library is shared
    assert author.patch(f"{MEDIA}/{mine['id']}", json={"alt": "x"}).status_code == 403
    assert author.delete(f"{MEDIA}/{mine['id']}").status_code == 403
    theirs = upload(author, photo(300, 300, (9, 9, 9))).json()
    assert author.patch(f"{MEDIA}/{theirs['id']}", json={"alt": "Benim"}).status_code == 200
    assert media_client.patch(f"{MEDIA}/{theirs['id']}", json={"alt": "Editör düzeltti"}).status_code == 200


# --- Images in posts -------------------------------------------------------


def _doc(media_id, **attrs):
    return {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Giriş"}]},
            {"type": "image", "attrs": {"mediaId": media_id, "align": "right", "size": "medium", **attrs}},
        ],
    }


def test_library_images_in_posts_and_as_cover(media_client):
    media = upload(media_client, photo(), alt="Kütüphanedeki alt metin", caption="Kütüphane altyazısı").json()
    post = media_client.post(
        POSTS,
        json=publishable(
            title="Görselli", category="iliskiler", content_json=_doc(media["id"]), cover_media_id=media["id"]
        ),
    ).json()
    html = post["content_html"]
    assert '<picture><source type="image/webp" srcset="/media/' in html
    assert 'sizes="(max-width: 640px) 100vw, 480px"' in html
    assert 'alt="Kütüphanedeki alt metin"' in html and "Kütüphane altyazısı" in html
    assert 'width="1600" height="1067"' in html  # no layout shift while loading
    # In the panel cover_alt is the post's own override (empty: use the image's alt)...
    assert post["cover"]["id"] == media["id"] and post["cover_alt"] == ""

    media_client.post(f"{POSTS}/{post['id']}/transition", json={"action": "publish"})
    public = media_client.get(f"/api/articles/{post['slug']}").json()
    assert public["image_url"] == media["src"] and public["cover"]["og"].endswith("-og.jpg")
    assert public["cover_alt"] == "Kütüphanedeki alt metin"  # ...readers get the image's alt


def test_images_must_come_from_the_library(media_client):
    res = media_client.post(
        POSTS,
        json={"title": "x", "category": "iliskiler", "content_json": _doc("6b8f5c9e-0000-4000-8000-000000000000")},
    )
    assert res.status_code == 422
    external = media_client.post(
        POSTS,
        json={
            "title": "x",
            "category": "iliskiler",
            "content_html": '<p><img src="https://tracker.example/p.gif"></p>',
        },
    ).json()
    assert "tracker.example" not in external["content_html"]


def test_used_images_cannot_be_deleted(media_client):
    in_text = upload(media_client, photo(600, 400, (10, 20, 30))).json()
    as_cover = upload(media_client, photo(600, 400, (40, 50, 60))).json()
    unused = upload(media_client, photo(600, 400, (70, 80, 90))).json()
    post = media_client.post(
        POSTS,
        json={
            "title": "Kullanan",
            "category": "iliskiler",
            "content_json": _doc(in_text["id"]),
            "cover_media_id": as_cover["id"],
        },
    ).json()

    usage = media_client.get(f"{MEDIA}/{in_text['id']}/usage").json()
    assert usage["posts"] == [
        {"id": post["id"], "title": "Kullanan", "status": "draft", "in_trash": False, "as_cover": False}
    ]
    for media in (in_text, as_cover):
        res = media_client.delete(f"{MEDIA}/{media['id']}")
        assert res.status_code == 409 and res.json()["detail"]["usage"]["posts"][0]["id"] == post["id"]
    assert [m["id"] for m in media_client.get(MEDIA, params={"unused": True}).json()] == [unused["id"]]

    # Even from the trash a post still holds on to its images.
    media_client.delete(f"{POSTS}/{post['id']}")
    assert media_client.delete(f"{MEDIA}/{as_cover['id']}").status_code == 409

    assert media_client.delete(f"{MEDIA}/{unused['id']}").status_code == 204
    assert media_client.get(unused["src"]).status_code == 404  # files are gone too


def test_restoring_a_revision_with_a_deleted_image_is_refused(media_client, clean_db):
    media = upload(media_client, photo(600, 400)).json()
    post = media_client.post(
        POSTS, json={"title": "Geçmiş", "category": "iliskiler", "content_json": _doc(media["id"])}
    )
    post = post.json()
    with Session(clean_db) as db:  # the next save starts a new revision instead of merging (autosave)
        db.execute(text("UPDATE post_revisions SET updated_at = updated_at - interval '1 hour'"))
        db.commit()
    without = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Yeni"}]}]}
    post = media_client.patch(
        f"{POSTS}/{post['id']}", json={"version": post["version"], "content_json": without}
    ).json()
    assert media_client.delete(f"{MEDIA}/{media['id']}").status_code == 204  # the current text no longer uses it

    oldest = media_client.get(f"{POSTS}/{post['id']}/revisions").json()[-1]
    res = media_client.post(f"{POSTS}/{post['id']}/revisions/{oldest['id']}/restore")
    assert res.status_code == 422
    assert res.json()["detail"].startswith("Bu sürüm geri yüklenemedi") and "media library" in res.json()["detail"]
    after = media_client.get(f"{POSTS}/{post['id']}").json()
    assert after["version"] == post["version"] and "Yeni" in after["content_html"]  # nothing changed


def test_removing_the_cover(media_client):
    media = upload(media_client, photo(600, 400)).json()
    post = media_client.post(
        POSTS, json={"title": "Kapaklı", "category": "iliskiler", "cover_media_id": media["id"]}
    ).json()
    post = media_client.patch(f"{POSTS}/{post['id']}", json={"version": post["version"], "cover_media_id": None}).json()
    assert post["cover"] is None
    assert media_client.delete(f"{MEDIA}/{media['id']}").status_code == 204


def test_images_in_static_pages_count_as_used(make_client, tmp_path, make_member):
    c = make_client(media_root=tmp_path / "media")
    sign_in(c, make_member("admin"))
    media = upload(c, photo(600, 400)).json()
    assert (
        c.put("/api/v1/admin/pages/hakkinda", json={"title": "Hakkında", "content_json": _doc(media["id"])}).status_code
        == 200
    )
    assert c.delete(f"{MEDIA}/{media['id']}").status_code == 409


# --- Avatars ---------------------------------------------------------------


def test_avatar(media_client, editor):
    res = media_client.put("/api/v1/auth/avatar", files={"file": ("ben.jpg", photo(1200, 900), "image/jpeg")})
    assert res.status_code == 200
    avatar = media_client.get(res.json()["avatar"])
    assert Image.open(io.BytesIO(avatar.content)).size == (256, 256)
    assert media_client.get(MEDIA).json() == []  # avatars are not in the library

    post = media_client.post(POSTS, json={"title": "Profilli", "category": "iliskiler"}).json()
    assert post["author"]["avatar"] == res.json()["avatar"]

    # A new avatar replaces the old one, whose files are removed.
    second = media_client.put(
        "/api/v1/auth/avatar", files={"file": ("yeni.png", photo(300, 300, (1, 2, 3), fmt="PNG"), "image/png")}
    )
    assert media_client.get(res.json()["avatar"]).status_code == 404
    assert media_client.delete("/api/v1/auth/avatar").status_code == 204
    assert media_client.get(second.json()["avatar"]).status_code == 404


def test_avatar_refuses_non_images(media_client):
    res = media_client.put("/api/v1/auth/avatar", files={"file": ("x.jpg", b"<html>", "image/jpeg")})
    assert res.status_code == 422
