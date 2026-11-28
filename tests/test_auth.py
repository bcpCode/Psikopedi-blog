"""Signing in: password, second factor, sessions, CSRF, resets and rate limits."""

import re
import statistics
import time

import pyotp
import pytest
import redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.crypto import hash_token
from backend.models import AuditLog, EmailToken, User
from backend.passwords import PasswordPolicyError, check_policy
from backend.permissions import Role, UserStatus
from backend.ratelimit import RateLimiter
from backend.sessions import now

from .conftest import PASSWORD, SECRET_KEY, sign_in, totp_code

LOGIN = "/api/v1/auth/login"
COOKIE = "__Host-psikopedi_session"


def _login(client, email, password=PASSWORD, **extra):
    return client.post(LOGIN, json={"email": email, "password": password, **extra})


def _use_cookie(client, value: str) -> None:
    """Make the client send exactly this session cookie (replacing any it has)."""
    client.cookies.clear()
    client.cookies.set(COOKIE, value, domain="testserver.local")  # how the jar stores host-only cookies


def _actions(engine) -> list[str]:
    with Session(engine) as db:
        return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


# --- Password step ---------------------------------------------------------


def test_login_with_two_factors(client, editor, clean_db):
    first = _login(client, editor.email)
    assert first.status_code == 200
    assert first.json()["status"] == "mfa_required"
    assert COOKIE not in first.cookies  # no session before the second factor

    second = client.post(f"{LOGIN}/2fa", json={"ticket": first.json()["ticket"], "code": totp_code(editor.totp_secret)})
    assert second.status_code == 200
    body = second.json()
    assert body["status"] == "ok" and body["user"]["email"] == editor.email
    assert client.get("/api/v1/auth/session").json()["user"]["role"] == "editor"
    assert _actions(clean_db)[-1] == "login"


def test_session_cookie_flags(client, editor):
    first = _login(client, editor.email)
    res = client.post(f"{LOGIN}/2fa", json={"ticket": first.json()["ticket"], "code": totp_code(editor.totp_secret)})
    cookie = res.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert flag.lower() in cookie.lower()
    assert "max-age" not in cookie.lower()  # ends with the browser session
    assert "domain=" not in cookie.lower()  # host-only


def test_remember_me_sets_a_lasting_cookie(client, editor):
    first = _login(client, editor.email, remember=True)
    res = client.post(f"{LOGIN}/2fa", json={"ticket": first.json()["ticket"], "code": totp_code(editor.totp_secret)})
    assert f"max-age={14 * 86400}" in res.headers["set-cookie"].lower()


@pytest.mark.parametrize("case", ["wrong password", "unknown e-mail", "suspended", "invited"])
def test_bad_logins_look_the_same(client, make_member, case):
    member = make_member(Role.EDITOR, status=UserStatus.SUSPENDED if case == "suspended" else UserStatus.ACTIVE)
    if case == "invited":
        member = make_member(Role.EDITOR, status=UserStatus.INVITED)
    email = "nobody@example.com" if case == "unknown e-mail" else member.email
    password = "wrong password here" if case == "wrong password" else PASSWORD
    res = _login(client, email, password)
    assert res.status_code == 401
    assert res.json() == {"detail": "E-posta ya da parola hatalı."}


def test_unknown_email_takes_as_long_as_a_wrong_password(client, editor):
    def median(email):
        times = []
        for _ in range(5):
            start = time.perf_counter()
            assert _login(client, email, "wrong password here").status_code == 401
            times.append(time.perf_counter() - start)
        return statistics.median(times)

    known, unknown = median(editor.email), median("nobody@example.com")
    assert 0.5 < unknown / known < 2, (known, unknown)


def test_no_public_registration(client):
    for path in ("/api/v1/auth/register", "/api/v1/auth/signup", "/api/v1/users"):
        assert client.post(path, json={"email": "a@b.co", "password": PASSWORD}).status_code in (404, 405)


# --- Second factor ---------------------------------------------------------


def test_a_code_cannot_be_used_twice(client, editor):
    code = totp_code(editor.totp_secret)
    ticket = _login(client, editor.email).json()["ticket"]
    assert client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "code": code}).status_code == 200
    ticket = _login(client, editor.email).json()["ticket"]
    assert client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "code": code}).status_code == 401


def test_ticket_dies_after_five_wrong_codes(client, editor):
    ticket = _login(client, editor.email).json()["ticket"]
    for _ in range(5):
        assert client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "code": "000000"}).status_code == 401
    res = client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "code": totp_code(editor.totp_secret)})
    assert res.status_code == 401 and "baştan" in res.json()["detail"]


def test_second_factor_needs_exactly_one_kind_of_code(client, editor):
    ticket = _login(client, editor.email).json()["ticket"]
    assert client.post(f"{LOGIN}/2fa", json={"ticket": ticket}).status_code == 422
    both = {"ticket": ticket, "code": "123456", "recovery_code": "abcd-efgh-jkmn-pqrs"}
    assert client.post(f"{LOGIN}/2fa", json=both).status_code == 422


def test_new_account_must_set_up_two_factor(client, make_member, clean_db):
    member = make_member(Role.EDITOR, totp=False)
    res = _login(client, member.email)
    assert res.json()["status"] == "mfa_setup_required"
    csrf = {"X-CSRF-Token": res.json()["csrf_token"]}
    old_cookie = client.cookies[COOKIE]

    # Everything except setting up 2FA is closed.
    blocked = client.post("/api/v1/admin/posts", json={"title": "x", "category": "iliskiler"}, headers=csrf)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "mfa_setup_required"
    assert client.get("/api/v1/auth/sessions").status_code == 403

    setup = client.post("/api/v1/auth/2fa/setup", headers=csrf).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/Psikopedi:")
    wrong = client.post("/api/v1/auth/2fa/confirm", json={"code": "000000"}, headers=csrf)
    assert wrong.status_code == 401
    done = client.post("/api/v1/auth/2fa/confirm", json={"code": totp_code(setup["secret"])}, headers=csrf)
    assert done.status_code == 200
    codes = done.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10

    # A new session token replaces the restricted one.
    assert client.cookies[COOKIE] != old_cookie
    client.headers["X-CSRF-Token"] = done.json()["session"]["csrf_token"]
    assert (
        client.post("/api/v1/admin/posts", json={"title": "Artık yazabilirim", "category": "iliskiler"}).status_code
        == 201
    )
    _use_cookie(client, old_cookie)
    assert client.get("/api/v1/auth/session").status_code == 401

    # From now on the password alone is not enough.
    assert _login(client, member.email).json()["status"] == "mfa_required"
    assert "2fa.enabled" in _actions(clean_db)


def test_secret_is_encrypted_at_rest(client, make_member, clean_db):
    member = make_member(Role.EDITOR, totp=False)
    csrf = {"X-CSRF-Token": _login(client, member.email).json()["csrf_token"]}
    secret = client.post("/api/v1/auth/2fa/setup", headers=csrf).json()["secret"]
    client.post("/api/v1/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=csrf)
    with clean_db.connect() as conn:
        row = conn.execute(text("SELECT * FROM users WHERE id = :id"), {"id": member.id}).one()
    assert secret not in str(row)


def test_recovery_code_works_once(client, make_member):
    member = make_member(Role.EDITOR, totp=False)
    csrf = {"X-CSRF-Token": _login(client, member.email).json()["csrf_token"]}
    secret = client.post("/api/v1/auth/2fa/setup", headers=csrf).json()["secret"]
    code = client.post("/api/v1/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=csrf).json()[
        "recovery_codes"
    ][0]

    for expected in (200, 401):
        ticket = _login(client, member.email).json()["ticket"]
        res = client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "recovery_code": code.upper()})
        assert res.status_code == expected


# --- Sessions --------------------------------------------------------------


def test_logout_ends_the_session(client, editor):
    sign_in(client, editor)
    cookie = client.cookies[COOKIE]
    assert client.post("/api/v1/auth/logout").status_code == 204
    _use_cookie(client, cookie)
    assert client.get("/api/v1/auth/session").status_code == 401


def test_login_replaces_a_planted_session_cookie(client, editor, make_client):
    # An attacker signs in and plants their cookie in the victim's browser...
    attacker = make_client()
    sign_in(attacker, editor)
    planted = attacker.cookies[COOKIE]
    # ...the victim then signs in: the planted session is revoked, not reused.
    _use_cookie(client, planted)
    sign_in(client, editor)
    assert client.cookies[COOKIE] != planted
    attacker.headers.pop("X-CSRF-Token")
    assert attacker.get("/api/v1/auth/session").status_code == 401


def test_password_change_ends_other_sessions(client, editor, make_client):
    other = make_client()
    sign_in(other, editor)
    sign_in(client, editor)
    old = client.cookies[COOKIE]

    res = client.post(
        "/api/v1/auth/password", json={"current_password": PASSWORD, "new_password": "a new long passphrase 42"}
    )
    assert res.status_code == 200
    assert other.get("/api/v1/auth/session").status_code == 401  # other browser signed out
    assert client.cookies[COOKIE] != old  # this browser got a fresh token
    client.headers["X-CSRF-Token"] = res.json()["csrf_token"]
    assert client.get("/api/v1/auth/session").status_code == 200
    _use_cookie(client, old)
    assert client.get("/api/v1/auth/session").status_code == 401


def test_password_change_needs_the_current_password(client, editor):
    sign_in(client, editor)
    res = client.post(
        "/api/v1/auth/password", json={"current_password": "not it at all", "new_password": "a new long passphrase 42"}
    )
    assert res.status_code == 403


def test_list_and_revoke_sessions(client, editor, make_client):
    other = make_client()
    sign_in(other, editor)
    sign_in(client, editor)
    sessions = client.get("/api/v1/auth/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    theirs = next(s for s in sessions if not s["current"])
    assert client.delete(f"/api/v1/auth/sessions/{theirs['id']}").status_code == 204
    assert other.get("/api/v1/auth/session").status_code == 401
    assert client.delete(f"/api/v1/auth/sessions/{theirs['id']}").status_code == 404


def test_revoke_other_sessions(client, editor, make_client):
    other = make_client()
    sign_in(other, editor)
    sign_in(client, editor)
    assert client.post("/api/v1/auth/sessions/revoke-others").status_code == 204
    assert other.get("/api/v1/auth/session").status_code == 401
    assert client.get("/api/v1/auth/session").status_code == 200


def test_cannot_revoke_someone_elses_session(client, editor, make_member, make_client):
    victim = make_member(Role.ADMIN)
    victim_client = make_client()
    sign_in(victim_client, victim)
    victim_session = victim_client.get("/api/v1/auth/sessions").json()[0]["id"]
    sign_in(client, editor)
    assert client.delete(f"/api/v1/auth/sessions/{victim_session}").status_code == 404
    assert victim_client.get("/api/v1/auth/session").status_code == 200


# --- CSRF and Origin -------------------------------------------------------


def test_state_changes_need_the_csrf_token(client, editor):
    sign_in(client, editor)
    token = client.headers.pop("X-CSRF-Token")
    for headers in ({}, {"X-CSRF-Token": "forged"}, {"X-CSRF-Token": ("A" if token[0] != "A" else "B") + token[1:]}):
        res = client.post("/api/v1/admin/posts", json={"title": "x", "category": "iliskiler"}, headers=headers)
        assert res.status_code == 403 and res.json()["detail"]["code"] == "csrf_failed"
    assert client.get("/api/v1/auth/session").status_code == 200  # reads need no token
    assert (
        client.post(
            "/api/v1/admin/posts", json={"title": "ok", "category": "iliskiler"}, headers={"X-CSRF-Token": token}
        ).status_code
        == 201
    )


def test_csrf_token_is_bound_to_the_session(client, editor, make_member, make_client):
    other = make_client()
    other_token = sign_in(other, make_member(Role.EDITOR))
    sign_in(client, editor)
    res = client.post(
        "/api/v1/admin/posts", json={"title": "x", "category": "iliskiler"}, headers={"X-CSRF-Token": other_token}
    )
    assert res.status_code == 403


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}],
)
def test_cross_site_requests_are_refused(client, editor, headers):
    # Login CSRF: another site cannot sign this browser in to an account.
    res = client.post(LOGIN, json={"email": editor.email, "password": PASSWORD}, headers=headers)
    assert res.status_code == 403 and res.json()["detail"]["code"] == "bad_origin"


def test_same_origin_requests_pass(client, editor):
    res = client.post(
        LOGIN, json={"email": editor.email, "password": PASSWORD}, headers={"Origin": "https://testserver"}
    )
    assert res.status_code == 200


# --- Password reset --------------------------------------------------------


def _reset_token(client) -> str:
    body = client.app.state.mailer.outbox[-1].body
    return re.search(r"/panel/sifre-sifirla#(\S+)", body).group(1)


def test_reset_answer_does_not_reveal_accounts(client, editor):
    known = client.post("/api/v1/auth/password-reset", json={"email": editor.email})
    unknown = client.post("/api/v1/auth/password-reset", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in client.app.state.mailer.outbox] == [editor.email]


def test_reset_flow(client, editor, make_client, clean_db):
    other = make_client()
    sign_in(other, editor)
    client.post("/api/v1/auth/password-reset", json={"email": editor.email})
    token = _reset_token(client)
    assert "#" in client.app.state.mailer.outbox[-1].body  # token in the fragment, never sent to a server

    weak = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "kısa"})
    assert weak.status_code == 422
    new = "a brand new passphrase 7"
    assert (
        client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": new}).status_code
        == 204
    )
    assert other.get("/api/v1/auth/session").status_code == 401  # all sessions ended
    again = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": new + "x"})
    assert again.status_code == 404  # single use

    assert _login(client, editor.email).status_code == 401
    assert _login(client, editor.email, new).json()["status"] == "mfa_required"  # 2FA still required
    assert {"password.reset_requested", "password.reset"} <= set(_actions(clean_db))


def test_a_new_reset_link_cancels_the_previous_one(client, editor):
    client.post("/api/v1/auth/password-reset", json={"email": editor.email})
    first = _reset_token(client)
    client.post("/api/v1/auth/password-reset", json={"email": editor.email})
    res = client.post(
        "/api/v1/auth/password-reset/confirm", json={"token": first, "new_password": "another long one 99"}
    )
    assert res.status_code == 404


def test_expired_reset_link(client, editor, clean_db):
    client.post("/api/v1/auth/password-reset", json={"email": editor.email})
    token = _reset_token(client)
    with Session(clean_db) as db:
        row = db.scalar(select(EmailToken).where(EmailToken.token_hash == hash_token(token)))
        row.expires_at = now()
        db.commit()
    res = client.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "another long one 99"}
    )
    assert res.status_code == 404


def test_reset_mails_per_account_are_limited_silently(client, editor):
    for _ in range(5):
        assert client.post("/api/v1/auth/password-reset", json={"email": editor.email}).status_code == 202
    assert len(client.app.state.mailer.outbox) == 3


def test_guessing_tokens_is_rate_limited(client):
    for _ in range(20):
        res = client.post(
            "/api/v1/auth/password-reset/confirm", json={"token": "x" * 43, "new_password": "whatever 1234"}
        )
        assert res.status_code == 404
    res = client.post("/api/v1/auth/password-reset/confirm", json={"token": "x" * 43, "new_password": "whatever 1234"})
    assert res.status_code == 429


# --- Rate limits -----------------------------------------------------------


def test_failed_logins_are_limited_per_account(make_client, editor):
    c = make_client(login_max_failures_per_account=3)
    for _ in range(3):
        assert _login(c, editor.email, "wrong password here").status_code == 401
    blocked = _login(c, editor.email)  # even the right password
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0


def test_limits_are_shared_between_processes(make_client, editor):
    # Two app instances stand in for two workers: the failures add up in Redis.
    a, b = make_client(login_max_failures_per_account=4), make_client(login_max_failures_per_account=4)
    for c in (a, b, a, b):
        assert _login(c, editor.email, "wrong password here").status_code == 401
    assert _login(a, editor.email).status_code == 429
    assert _login(b, editor.email).status_code == 429


def test_failed_logins_are_limited_per_ip(make_client, make_member):
    c = make_client(login_max_failures_per_ip=3)
    for _ in range(3):
        _login(c, make_member().email, "wrong password here")
    assert _login(c, make_member().email).status_code == 429  # a fresh account, same IP


def test_success_clears_the_account_counter(make_client, editor):
    c = make_client(login_max_failures_per_account=3)
    for _ in range(2):
        _login(c, editor.email, "wrong password here")
    assert _login(c, editor.email).status_code == 200
    for _ in range(2):
        assert _login(c, editor.email, "wrong password here").status_code == 401


def test_rate_limit_keys_hide_emails(client, editor):
    _login(client, editor.email, "wrong password here")
    keys = client.app.state.limiter.redis.keys("*")
    assert keys and not any(editor.email in k or "testclient" in k for k in keys)


def test_redis_outage_fails_closed(client, editor):
    client.app.state.limiter = RateLimiter(redis.Redis(port=1, socket_connect_timeout=0.2), SECRET_KEY)
    res = _login(client, editor.email)
    assert res.status_code == 503


# --- Password policy -------------------------------------------------------


@pytest.mark.parametrize(
    "password",
    ["kısaparola", "a" * 129, "123456789012345", "galatasaray1905", "aaaaabbbbbbb", "editor-1-is-my-password"],
)
def test_weak_passwords_are_refused(password):
    with pytest.raises(PasswordPolicyError):
        check_policy(password, email="editor1@example.com", username="editor-1")


def test_reasonable_password_passes():
    check_policy("mor ördek sabah koşusu", email="ada@example.com", username="ada")


def test_totp_codes_from_other_secrets_fail(client, editor):
    ticket = _login(client, editor.email).json()["ticket"]
    other = pyotp.TOTP(pyotp.random_base32()).now()
    assert client.post(f"{LOGIN}/2fa", json={"ticket": ticket, "code": other}).status_code == 401


def test_user_rows_hold_no_plain_password(client, editor, clean_db):
    with Session(clean_db) as db:
        user = db.get(User, editor.id)
        assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
