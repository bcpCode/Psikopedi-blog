"""Team management, roles and article ownership."""

import re

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from backend import cli
from backend.config import Settings, get_settings
from backend.models import AuditLog, User
from backend.permissions import ROLE_PERMISSIONS, Perm, Role

from .conftest import APP_URL, PASSWORD, REDIS_URL, SECRET_KEY, sign_in, totp_code

TEAM = "/api/v1/team"


def _invite(client, email="yeni@example.com", role="author", name="Yeni Yazar"):
    return client.post(f"{TEAM}/invites", json={"email": email, "display_name": name, "role": role})


def _invite_token(client) -> str:
    return re.search(r"/panel/davet#(\S+)", client.app.state.mailer.outbox[-1].body).group(1)


# --- Roles -----------------------------------------------------------------


def test_permission_table_matches_the_plan():
    assert ROLE_PERMISSIONS[Role.AUTHOR] == {Perm.WRITE_OWN_ARTICLES}
    assert ROLE_PERMISSIONS[Role.EDITOR] == {
        Perm.WRITE_OWN_ARTICLES,
        Perm.WRITE_ANY_ARTICLE,
        Perm.MODERATE_COMMENTS,
        Perm.MANAGE_TAXONOMY,
    }
    assert ROLE_PERMISSIONS[Role.ADMIN] == set(Perm)


PROTECTED = [
    ("get", f"{TEAM}/users"),
    ("post", f"{TEAM}/invites"),
    ("post", f"{TEAM}/users/1/invite"),
    ("patch", f"{TEAM}/users/1"),
    ("post", f"{TEAM}/users/1/reset-2fa"),
    ("get", f"{TEAM}/audit"),
]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_team_endpoints_need_a_session(client, method, path):
    assert getattr(client, method)(path, **({} if method == "get" else {"json": {}})).status_code == 401


@pytest.mark.parametrize("role", [Role.AUTHOR, Role.EDITOR])
@pytest.mark.parametrize("method,path", PROTECTED)
def test_team_endpoints_are_admin_only(client, make_member, role, method, path):
    sign_in(client, make_member(role))
    kwargs = {} if method == "get" else {"json": {"email": "x@example.com", "display_name": "X", "role": "admin"}}
    res = getattr(client, method)(path, **kwargs)
    assert res.status_code == 403 and res.json()["detail"]["code"] == "forbidden"


def test_every_api_route_is_covered_by_an_access_test(client):
    """New routes under /api/v1 must be added to an authorization test."""
    known = {path for _, path in PROTECTED} | {
        "/api/v1/admin/posts",
        "/api/v1/admin/posts/{post_id}",
        "/api/v1/admin/posts/{post_id}/transition",
        "/api/v1/admin/posts/{post_id}/undelete",
        "/api/v1/admin/posts/{post_id}/revisions",
        "/api/v1/admin/posts/{post_id}/revisions/{revision_id}",
        "/api/v1/admin/posts/{post_id}/revisions/{revision_id}/restore",
        "/api/v1/admin/featured",
        "/api/v1/admin/stats",
        "/api/v1/admin/stats/reads",
        "/api/v1/admin/posts/{post_id}/link-suggestions",
        "/api/v1/admin/posts/{post_id}/checklist",
        "/api/v1/admin/posts/{post_id}/preview-link",
        "/api/v1/admin/media",
        "/api/v1/admin/media/{media_id}",
        "/api/v1/admin/media/{media_id}/usage",
        "/api/v1/team/directory",
        "/api/v1/admin/categories",
        "/api/v1/admin/categories/{category_id}",
        "/api/v1/admin/tags",
        "/api/v1/admin/tags/{tag_id}",
        "/api/v1/admin/pages",
        "/api/v1/admin/pages/{slug}",
        "/api/v1/admin/settings",
        "/api/v1/admin/settings/{key}",
        "/api/v1/team/users/{user_id}",
        "/api/v1/team/users/{user_id}/invite",
        "/api/v1/team/users/{user_id}/reset-2fa",
        # Comment moderation: tests/test_interaction.py::test_authors_cannot_moderate
        "/api/v1/admin/comments",
        "/api/v1/admin/comments/stats",
        "/api/v1/admin/comments/bulk",
        "/api/v1/admin/comments/{comment_id}",
        "/api/v1/admin/comments/{comment_id}/approve",
        "/api/v1/admin/comments/{comment_id}/reply",
    }
    public_auth = {
        "/api/v1/auth/login",
        "/api/v1/auth/login/2fa",
        "/api/v1/auth/password-reset",
        "/api/v1/auth/password-reset/confirm",
        "/api/v1/auth/invites/lookup",
        "/api/v1/auth/invites/accept",
    }
    session_auth = {
        "/api/v1/auth/session",
        "/api/v1/auth/logout",
        "/api/v1/auth/sessions",
        "/api/v1/auth/sessions/{session_id}",
        "/api/v1/auth/sessions/revoke-others",
        "/api/v1/auth/password",
        "/api/v1/auth/2fa/setup",
        "/api/v1/auth/2fa/confirm",
        "/api/v1/auth/2fa/recovery-codes",
        "/api/v1/auth/avatar",
        "/api/v1/auth/profile",
    }
    # The OpenAPI schema lists every route, including those of included routers
    # (app.routes does not flatten them in this FastAPI version).
    routes = {path for path in client.app.openapi()["paths"] if path.startswith("/api/v1")}
    assert len(routes) > 40, "the route list looks empty: this test would pass without checking anything"
    assert routes <= known | public_auth | session_auth, routes - known - public_auth - session_auth


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/sessions",
        "/api/v1/auth/password",
        "/api/v1/auth/2fa/recovery-codes",
        "/api/v1/auth/sessions/revoke-others",
    ],
)
def test_account_endpoints_need_a_session(client, path):
    res = client.get(path) if path.endswith("sessions") else client.post(path, json={})
    assert res.status_code == 401


# --- Invitations -----------------------------------------------------------


def test_invite_flow(client, admin, make_client, clean_db):
    sign_in(client, admin)
    res = _invite(client)
    assert res.status_code == 201
    assert res.json()["status"] == "invited" and res.json()["username"] == "yeni"
    mail = client.app.state.mailer.outbox[-1]
    assert mail.to == "yeni@example.com" and "Admin 1" in mail.body
    token = _invite_token(client)

    newcomer = make_client()
    assert newcomer.post("/api/v1/auth/invites/lookup", json={"token": token}).json()["email"] == "yeni@example.com"
    weak = newcomer.post("/api/v1/auth/invites/accept", json={"token": token, "password": "123456789012"})
    assert weak.status_code == 422
    accepted = newcomer.post("/api/v1/auth/invites/accept", json={"token": token, "password": PASSWORD})
    assert accepted.status_code == 200 and accepted.json()["status"] == "mfa_setup_required"
    csrf = {"X-CSRF-Token": accepted.json()["csrf_token"]}
    secret = newcomer.post("/api/v1/auth/2fa/setup", headers=csrf).json()["secret"]
    assert newcomer.post("/api/v1/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=csrf).status_code == 200

    # The link works once.
    assert (
        make_client().post("/api/v1/auth/invites/accept", json={"token": token, "password": PASSWORD}).status_code
        == 404
    )
    with Session(clean_db) as db:
        actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
    assert {"invite.created", "invite.accepted", "2fa.enabled"} <= set(actions)


def test_invites_need_unique_emails(client, admin):
    sign_in(client, admin)
    assert _invite(client).status_code == 201
    assert _invite(client).status_code == 409
    assert _invite(client, email=admin.email).status_code == 409


def test_invited_member_cannot_sign_in_before_accepting(client, admin, make_client):
    sign_in(client, admin)
    _invite(client)
    res = make_client().post("/api/v1/auth/login", json={"email": "yeni@example.com", "password": PASSWORD})
    assert res.status_code == 401


def test_resending_an_invite_replaces_the_link(client, admin, make_client):
    sign_in(client, admin)
    user_id = _invite(client).json()["id"]
    first = _invite_token(client)
    assert client.post(f"{TEAM}/users/{user_id}/invite").status_code == 202
    second = _invite_token(client)
    assert first != second
    other = make_client()
    assert other.post("/api/v1/auth/invites/lookup", json={"token": first}).status_code == 404
    assert other.post("/api/v1/auth/invites/lookup", json={"token": second}).status_code == 200


# --- Changing members ------------------------------------------------------


def test_suspension_ends_sessions_and_blocks_login(client, admin, editor, make_client):
    theirs = make_client()
    sign_in(theirs, editor)
    sign_in(client, admin)
    res = client.patch(f"{TEAM}/users/{editor.id}", json={"status": "suspended"})
    assert res.status_code == 200 and res.json()["status"] == "suspended"
    assert theirs.get("/api/v1/auth/session").status_code == 401
    login = theirs.post("/api/v1/auth/login", json={"email": editor.email, "password": PASSWORD})
    assert login.status_code == 401


def test_role_change_takes_effect_immediately(client, admin, editor, make_client):
    theirs = make_client()
    sign_in(theirs, editor)
    sign_in(client, admin)
    post = theirs.post("/api/v1/admin/posts", json={"title": "Editörün yazısı", "category": "iliskiler"}).json()
    assert client.patch(f"{TEAM}/users/{editor.id}", json={"role": "author"}).json()["role"] == "author"
    # Now an author: their own draft is still theirs, the published samples are not.
    res = theirs.patch(f"/api/v1/admin/posts/{post['id']}", json={"version": post["version"], "excerpt": "x"})
    assert res.status_code == 200
    assert theirs.patch("/api/v1/admin/posts/1", json={"version": 1, "excerpt": "x"}).status_code == 404
    assert theirs.post(f"/api/v1/admin/posts/{post['id']}/transition", json={"action": "publish"}).status_code == 403


def test_admins_cannot_lock_themselves_out(client, admin):
    sign_in(client, admin)
    assert client.patch(f"{TEAM}/users/{admin.id}", json={"role": "editor"}).status_code == 409
    assert client.patch(f"{TEAM}/users/{admin.id}", json={"status": "suspended"}).status_code == 409
    assert client.patch(f"{TEAM}/users/{admin.id}", json={"display_name": "Yeni Ad"}).status_code == 200


def test_the_last_admin_cannot_be_removed(client, make_member):
    first, second = make_member(Role.ADMIN), make_member(Role.ADMIN)
    sign_in(client, first)
    assert client.patch(f"{TEAM}/users/{second.id}", json={"role": "editor"}).status_code == 200
    # `first` is now the only admin, and cannot demote themselves either.
    assert client.patch(f"{TEAM}/users/{first.id}", json={"role": "editor"}).status_code == 409


def test_reset_two_factor(client, admin, editor, make_client):
    theirs = make_client()
    sign_in(theirs, editor)
    sign_in(client, admin)
    assert client.post(f"{TEAM}/users/{editor.id}/reset-2fa").status_code == 204
    assert theirs.get("/api/v1/auth/session").status_code == 401
    res = make_client().post("/api/v1/auth/login", json={"email": editor.email, "password": PASSWORD})
    assert res.json()["status"] == "mfa_setup_required"
    assert client.post(f"{TEAM}/users/{admin.id}/reset-2fa").status_code == 409  # not on yourself


def test_list_users_shows_no_secrets(client, admin, editor):
    sign_in(client, admin)
    users = client.get(f"{TEAM}/users").json()
    assert {u["email"] for u in users} == {admin.email, editor.email}
    flat = str(users)
    assert "password" not in flat and "totp_secret" not in flat and editor.totp_secret not in flat


def test_audit_log_lists_newest_first(client, admin, editor):
    sign_in(client, admin)
    client.patch(f"{TEAM}/users/{editor.id}", json={"display_name": "Yeni"})
    entries = client.get(f"{TEAM}/audit").json()
    assert entries[0]["action"] == "user.updated"
    assert entries[0]["details"]["changes"]["display_name"]["to"] == "Yeni"
    older = client.get(f"{TEAM}/audit", params={"before_id": entries[0]["id"]}).json()
    assert all(e["id"] < entries[0]["id"] for e in older)


# --- Article ownership -----------------------------------------------------


def test_authors_edit_only_their_own_posts(client, make_member, make_client):
    author, other_author = make_member(Role.AUTHOR), make_member(Role.AUTHOR)
    sign_in(client, author)
    mine = client.post("/api/v1/admin/posts", json={"title": "Benim yazım", "category": "iliskiler"}).json()
    assert mine["author"]["name"] == "Author 1"

    other = make_client()
    sign_in(other, other_author)
    # Someone else's post looks the same as one that does not exist.
    for res in (
        other.get(f"/api/v1/admin/posts/{mine['id']}"),
        other.patch(f"/api/v1/admin/posts/{mine['id']}", json={"version": 1, "title": "Ele geçirildi"}),
        other.delete(f"/api/v1/admin/posts/{mine['id']}"),
        other.post(f"/api/v1/admin/posts/{mine['id']}/transition", json={"action": "submit"}),
        other.get(f"/api/v1/admin/posts/{mine['id']}/revisions"),
        other.patch("/api/v1/admin/posts/1", json={"version": 1, "title": "Örnek yazı"}),
    ):
        assert res.status_code == 404

    assert client.patch(f"/api/v1/admin/posts/{mine['id']}", json={"version": 1, "excerpt": "Özet"}).status_code == 200
    assert client.delete(f"/api/v1/admin/posts/{mine['id']}").status_code == 204


def test_editors_edit_any_post(client, make_member, make_client):
    theirs = make_client()
    sign_in(theirs, make_member(Role.AUTHOR))
    post = theirs.post("/api/v1/admin/posts", json={"title": "Yazarın yazısı", "category": "iliskiler"}).json()
    sign_in(client, make_member(Role.EDITOR))
    assert (
        client.patch(f"/api/v1/admin/posts/{post['id']}", json={"version": 1, "excerpt": "Düzeltildi"}).status_code
        == 200
    )
    sample = client.get("/api/v1/admin/posts/1").json()
    res = client.patch("/api/v1/admin/posts/1", json={"version": sample["version"], "excerpt": "Düzeltildi"})
    assert res.status_code == 200


# --- Database guarantees ---------------------------------------------------


def test_audit_log_is_append_only_for_the_app(client, admin, clean_db):
    from sqlalchemy import create_engine

    sign_in(client, admin)
    engine = create_engine(APP_URL)
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM audit_log")) >= 1
        for statement in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                conn.execute(text(statement))
            conn.rollback()
    engine.dispose()


# --- CLI -------------------------------------------------------------------


@pytest.fixture
def cli_env(monkeypatch, clean_db):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for key, value in {
        "ENVIRONMENT": "test",
        "DATABASE_URL": APP_URL,
        "REDIS_URL": REDIS_URL,
        "SECRET_KEY": SECRET_KEY,
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_create_admin_command(cli_env, clean_db, monkeypatch, capsys, make_client):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(PASSWORD + "\n"))
    assert cli.main(["create-admin", "--email", "Ada@Example.com", "--name", "Ada", "--password-stdin"]) == 0
    with Session(clean_db) as db:
        user = db.scalar(select(User))
        assert (user.email, user.username, user.role, user.totp_enabled) == ("Ada@example.com", "ada", "admin", False)
    # The new admin signs in with the password and has to set up 2FA first.
    res = make_client().post("/api/v1/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert res.json()["status"] == "mfa_setup_required"

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(PASSWORD + "\n"))
    assert cli.main(["create-admin", "--email", "ada@example.com", "--name", "Ada", "--password-stdin"]) == 1


def test_create_admin_refuses_weak_passwords(cli_env, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("short\n"))
    assert cli.main(["create-admin", "--email", "ada@example.com", "--name", "Ada", "--password-stdin"]) == 1
    assert "en az" in capsys.readouterr().err


def test_revoke_sessions_command(cli_env, client, editor):
    sign_in(client, editor)
    assert cli.main(["revoke-sessions", "--email", editor.email]) == 0
    assert client.get("/api/v1/auth/session").status_code == 401


PUBLIC_V1 = {
    "/api/v1/auth/login",
    "/api/v1/auth/login/2fa",
    "/api/v1/auth/password-reset",
    "/api/v1/auth/password-reset/confirm",
    "/api/v1/auth/invites/lookup",
    "/api/v1/auth/invites/accept",
}


def _concrete(path: str) -> str:
    """Fill path parameters with values that pass validation."""
    import re as _re

    path = path.replace("{media_id}", "6b8f5c9e-0000-4000-8000-000000000000")
    return _re.sub(r"\{[a-z_]+\}", "1", path)


def test_every_private_route_refuses_requests_without_a_session(make_client):
    """Generated from the API schema, so a new endpoint is covered without anyone remembering to."""
    c = make_client()
    checked = 0
    for path, methods in c.app.openapi()["paths"].items():
        if not path.startswith("/api/v1") or path in PUBLIC_V1:
            continue
        for method in methods:
            res = c.request(method.upper(), _concrete(path), json={})
            assert res.status_code == 401, (method, path, res.status_code, res.text[:200])
            checked += 1
    assert checked > 40
