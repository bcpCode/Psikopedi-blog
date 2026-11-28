"""Sign-in for the site team: password, second factor, invitations, resets, sessions.

There is no public registration: accounts are created by invitation (team.py)
or with `python -m backend.cli create-admin`.
"""

import datetime as dt
import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import audit
from ..config import Settings, get_settings
from ..crypto import SecretBox, csrf_token, hash_token, new_token
from ..database import get_db
from ..mail import reset_mail, security_notice_mail
from ..models import EmailToken, RecoveryCode, User, UserSession
from ..passwords import PasswordPolicyError, check_policy, hash_password, needs_rehash, verify_password
from ..permissions import UserStatus
from ..ratelimit import RateLimiter
from ..schemas import (
    AcceptInviteRequest,
    ChangePasswordRequest,
    CodeRequest,
    LoginRequest,
    MfaChallenge,
    ProfileUpdate,
    RecoveryCodes,
    ResetConfirmRequest,
    ResetRequest,
    SecondFactorRequest,
    SessionOut,
    SessionState,
    TokenRequest,
    TotpSetup,
    UserOut,
)
from ..security import Auth, client_ip, require_auth, require_session
from ..sessions import active_sessions, clear_cookie, now, revoke_all, revoke_token, start_session
from ..totp import matching_counter, new_recovery_codes, new_secret, normalize_recovery_code, provisioning_uri

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

MFA_TICKET_SECONDS = 300
MFA_TICKET_ATTEMPTS = 5
RESET_TOKEN_LIFETIME = dt.timedelta(minutes=30)
INVITE_TOKEN_LIFETIME = dt.timedelta(hours=48)
TOKEN_FAILURES_PER_IP = 20  # wrong invite/reset tokens per hour
RESETS_PER_IP = 10
RESETS_PER_ACCOUNT = 3

BAD_CREDENTIALS = "E-posta ya da parola hatalı."
BAD_CODE = "Kod hatalı ya da süresi geçmiş."
BAD_LINK = "Bağlantı geçersiz ya da süresi dolmuş."
RESET_ACCEPTED = "Bu adrese kayıtlı bir hesap varsa parola sıfırlama bağlantısı gönderdik."


def notify(background: BackgroundTasks, request: Request, settings: Settings, user: User, event: str) -> None:
    """E-mail the account owner after a change to how they sign in (sent after the response)."""
    mail = security_notice_mail(settings, user.email, user.display_name, event)
    background.add_task(request.app.state.mailer.send, mail)


def limiter(request: Request) -> RateLimiter:
    return request.app.state.limiter


def too_many(seconds: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Çok fazla deneme yapıldı; biraz sonra tekrar dene.",
        headers={"Retry-After": str(seconds)},
    )


def _policy(password: str, user: User) -> None:
    try:
        check_policy(password, email=user.email, username=user.username)
    except PasswordPolicyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _state(user: User, token: str, session_verified: bool, settings: Settings) -> SessionState:
    return SessionState(
        status="ok" if session_verified else "mfa_setup_required",
        user=UserOut.model_validate(user),
        csrf_token=csrf_token(settings.secret_key, token),
    )


def _locked(db: Session, user: User) -> User:
    """Re-read the user with a row lock, for changes that must not race (2FA counters)."""
    locked = db.get(User, user.id, with_for_update=True, populate_existing=True)
    if locked is None:
        raise HTTPException(status_code=401, detail="Oturumun sona erdi, yeniden giriş yap.")
    return locked


def _mfa_key(ticket: str) -> str:
    return f"psikopedi:mfa:{hash_token(ticket)}"


# --- Password step ---------------------------------------------------------


@router.post(
    "/login",
    response_model=SessionState | MfaChallenge,
    responses={401: {"description": "Wrong e-mail or password"}, 429: {"description": "Too many failures"}},
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """First step: e-mail and password.

    With 2FA set up, returns a short-lived ticket for /login/2fa and no session
    yet. Without it (a new account), returns a session that can only set up 2FA.
    """
    rl = limiter(request)
    ip, email = client_ip(request), payload.email.casefold()
    window = settings.login_window_seconds
    wait = max(
        rl.blocked_for("login-ip", ip, settings.login_max_failures_per_ip, window),
        rl.blocked_for("login-account", email, settings.login_max_failures_per_account, window),
    )
    if wait:
        raise too_many(wait)

    user = db.scalar(select(User).where(User.email == payload.email))
    usable = user is not None and user.status == UserStatus.ACTIVE
    # Always one Argon2 verification, so unknown, suspended and wrong all take as long.
    if not verify_password(payload.password, user.password_hash if usable and user else None) or user is None:
        rl.record("login-ip", ip, window)
        rl.record("login-account", email, window)
        audit.record(db, "login.failed", target=user if usable else None)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=BAD_CREDENTIALS)

    rl.reset("login-account", email)
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    if user.totp_enabled:
        ticket = new_token()
        data = {"user_id": user.id, "remember": payload.remember, "attempts": 0}
        rl.redis.set(_mfa_key(ticket), json.dumps(data), ex=MFA_TICKET_SECONDS)
        db.commit()
        return MfaChallenge(ticket=ticket, expires_in=MFA_TICKET_SECONDS)

    token = start_session(db, user, request, response, settings, remember=False, mfa_verified=False)
    audit.record(db, "login.password_only", actor=user, note="2FA not set up yet")
    db.commit()
    return _state(user, token, False, settings)


# --- Second factor ---------------------------------------------------------


def _check_second_factor(db: Session, user: User, payload: SecondFactorRequest, settings: Settings) -> bool:
    if payload.code is not None:
        secret = SecretBox(settings.secret_key).decrypt(user.totp_secret_enc or "")
        counter = secret and matching_counter(secret, payload.code, user.totp_last_counter)
        if not counter:
            return False
        user.totp_last_counter = counter
        return True
    wanted = hash_token(normalize_recovery_code(payload.recovery_code or ""))
    code = db.scalar(
        select(RecoveryCode).where(
            RecoveryCode.user_id == user.id, RecoveryCode.code_hash == wanted, RecoveryCode.used_at.is_(None)
        )
    )
    if code is None:
        return False
    code.used_at = now()
    remaining = db.scalar(
        select(RecoveryCode.id).where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None)).limit(2)
    )
    audit.record(db, "2fa.recovery_code_used", actor=user, last_one=remaining is None)
    return True


@router.post("/login/2fa", response_model=SessionState, responses={401: {}, 429: {}})
def login_second_factor(
    payload: SecondFactorRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Second step: a code from the authenticator app, or one recovery code."""
    rl = limiter(request)
    key = _mfa_key(payload.ticket)
    raw = rl.redis.get(key)
    if raw is None:
        raise HTTPException(status_code=401, detail="Giriş süresi doldu; baştan başla.")
    data = json.loads(raw)
    user_key = str(data["user_id"])
    window = settings.login_window_seconds
    wait = rl.blocked_for("mfa-user", user_key, settings.login_max_failures_per_account, window)
    if wait:
        raise too_many(wait)

    # Row lock: two requests with the same code cannot both pass the replay check.
    user = db.get(User, data["user_id"], with_for_update=True)
    if user is None or user.status != UserStatus.ACTIVE or not user.totp_enabled:
        rl.redis.delete(key)
        db.rollback()
        raise HTTPException(status_code=401, detail="Giriş süresi doldu; baştan başla.")

    if not _check_second_factor(db, user, payload, settings):
        rl.record("mfa-user", user_key, window)
        data["attempts"] += 1
        if data["attempts"] >= MFA_TICKET_ATTEMPTS:
            rl.redis.delete(key)
        else:
            rl.redis.set(key, json.dumps(data), keepttl=True)
        audit.record(db, "login.2fa_failed", target=user)
        db.commit()
        raise HTTPException(status_code=401, detail=BAD_CODE)

    rl.redis.delete(key)
    rl.reset("mfa-user", user_key)
    user.last_login_at = now()
    token = start_session(db, user, request, response, settings, remember=data["remember"], mfa_verified=True)
    audit.record(db, "login", actor=user, method="totp" if payload.code else "recovery_code")
    db.commit()
    return _state(user, token, True, settings)


# --- Current session -------------------------------------------------------


@router.get("/session", response_model=SessionState)
def current_session(auth: Auth = Depends(require_session), settings: Settings = Depends(get_settings)):
    """Who is signed in, and the CSRF token to send with state-changing requests."""
    return _state(auth.user, auth.token, auth.session.mfa_verified, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    auth: Auth = Depends(require_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    revoke_token(db, auth.token)
    audit.record(db, "logout", actor=auth.user)
    db.commit()
    clear_cookie(response, settings)


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(auth: Auth = Depends(require_auth), db: Session = Depends(get_db)):
    with db.begin():
        rows = active_sessions(db, auth.user.id)
    return [
        SessionOut(
            id=s.id,
            current=s.id == auth.session.id,
            user_agent=s.user_agent,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
        )
        for s in rows
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(session_id: int, auth: Auth = Depends(require_auth), db: Session = Depends(get_db)):
    result = db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.user_id == auth.user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    if not result.rowcount:  # type: ignore[attr-defined]
        db.rollback()
        raise HTTPException(status_code=404, detail="Oturum bulunamadı.")
    audit.record(db, "session.revoked", actor=auth.user, session_id=session_id)
    db.commit()


@router.post("/sessions/revoke-others", status_code=status.HTTP_204_NO_CONTENT)
def revoke_other_sessions(auth: Auth = Depends(require_auth), db: Session = Depends(get_db)):
    """Sign out everywhere except this browser."""
    count = revoke_all(db, auth.user.id, except_id=auth.session.id)
    audit.record(db, "session.revoked_others", actor=auth.user, count=count)
    db.commit()


# --- Passwords -------------------------------------------------------------


@router.patch("/profile", response_model=UserOut)
def update_profile(payload: ProfileUpdate, auth: Auth = Depends(require_auth), db: Session = Depends(get_db)):
    """Name, short bio and website, as shown on the public author page."""
    user = auth.user
    changed = payload.model_dump(exclude_unset=True)
    for field, value in changed.items():
        setattr(user, field, " ".join(value.split()) if field == "display_name" else value.strip())
    audit.record(db, "user.profile_updated", actor=user, target=user, fields=sorted(changed))
    db.commit()
    return UserOut.model_validate(user)


@router.post("/password", response_model=SessionState)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    auth: Auth = Depends(require_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Change the password. Every other session ends; this one gets a new token."""
    user = auth.user
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=403, detail="Mevcut parola hatalı.")
    _policy(payload.new_password, user)
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now()
    revoke_all(db, user.id)
    token = start_session(db, user, request, response, settings, remember=auth.session.remember, mfa_verified=True)
    audit.record(db, "password.changed", actor=user)
    db.commit()
    notify(background, request, settings, user, "password.changed")
    return _state(user, token, True, settings)


@router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: ResetRequest,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """E-mail a reset link. The answer is the same whether or not the address exists."""
    rl = limiter(request)
    wait = rl.hit("reset-ip", client_ip(request), RESETS_PER_IP, 3600)
    if wait:
        raise too_many(wait)
    user = db.scalar(select(User).where(User.email == payload.email, User.status == UserStatus.ACTIVE))
    # Per-account limit is silent: telling the caller would reveal the account.
    if user is not None and not rl.hit("reset-account", payload.email.casefold(), RESETS_PER_ACCOUNT, 3600):
        token = _issue_email_token(db, user, "reset", RESET_TOKEN_LIFETIME)
        audit.record(db, "password.reset_requested", target=user)
        db.commit()
        background.add_task(request.app.state.mailer.send, reset_mail(settings, user.email, user.display_name, token))
    return {"detail": RESET_ACCEPTED}


def _issue_email_token(db: Session, user: User, purpose: str, lifetime: dt.timedelta) -> str:
    """New single-use token; earlier unused ones for the same purpose stop working."""
    db.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user.id, EmailToken.purpose == purpose, EmailToken.used_at.is_(None))
        .values(used_at=now())
    )
    token = new_token()
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(token),
            created_at=now(),
            expires_at=now() + lifetime,
        )
    )
    return token


def _redeem(db: Session, request: Request, token: str, purpose: str, user_status: UserStatus) -> EmailToken:
    """Find a live token, counting failures per IP so tokens cannot be guessed at scale."""
    rl = limiter(request)
    ip = client_ip(request)
    wait = rl.blocked_for("token-ip", ip, TOKEN_FAILURES_PER_IP, 3600)
    if wait:
        raise too_many(wait)
    row = db.scalar(
        select(EmailToken)
        .where(
            EmailToken.token_hash == hash_token(token),
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > now(),
        )
        .with_for_update(of=EmailToken)
    )
    if row is None or row.user.status != user_status:
        rl.record("token-ip", ip, 3600)
        db.rollback()
        raise HTTPException(status_code=404, detail=BAD_LINK)
    return row


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(
    payload: ResetConfirmRequest,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Set a new password from a reset link. All sessions end; 2FA is still required to sign in."""
    row = _redeem(db, request, payload.token, "reset", UserStatus.ACTIVE)
    user = row.user
    _policy(payload.new_password, user)
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now()
    row.used_at = now()
    revoke_all(db, user.id)
    audit.record(db, "password.reset", actor=user)
    db.commit()
    notify(background, request, settings, user, "password.reset")


# --- Invitations -----------------------------------------------------------


@router.post("/invites/lookup")
def lookup_invite(payload: TokenRequest, request: Request, db: Session = Depends(get_db)):
    """Who an invitation is for, so the panel can greet them before they pick a password."""
    row = _redeem(db, request, payload.token, "invite", UserStatus.INVITED)
    db.rollback()  # releases the row lock; nothing was changed
    return {"email": row.user.email, "display_name": row.user.display_name, "role": row.user.role}


@router.post("/invites/accept", response_model=SessionState)
def accept_invite(
    payload: AcceptInviteRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Pick a password. The resulting session can only set up 2FA."""
    row = _redeem(db, request, payload.token, "invite", UserStatus.INVITED)
    user = row.user
    _policy(payload.password, user)
    user.password_hash = hash_password(payload.password)
    user.password_changed_at = now()
    user.status = UserStatus.ACTIVE
    row.used_at = now()
    token = start_session(db, user, request, response, settings, remember=False, mfa_verified=False)
    audit.record(db, "invite.accepted", actor=user)
    db.commit()
    return _state(user, token, False, settings)


# --- 2FA setup -------------------------------------------------------------


@router.post("/2fa/setup", response_model=TotpSetup)
def setup_totp(
    auth: Auth = Depends(require_session), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    """Start setting up an authenticator app: returns the secret as text and as a QR-code URI."""
    user = auth.user
    if user.totp_enabled:
        raise HTTPException(status_code=409, detail="İki aşamalı doğrulama zaten kurulu.")
    secret = new_secret()
    user.totp_pending_enc = SecretBox(settings.secret_key).encrypt(secret)
    db.commit()
    return TotpSetup(secret=secret, otpauth_uri=provisioning_uri(secret, user.email))


@router.post("/2fa/confirm", response_model=RecoveryCodes)
def confirm_totp(
    payload: CodeRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    auth: Auth = Depends(require_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Finish setup with a first code. Returns recovery codes (shown once) and a full session."""
    user = _locked(db, auth.user)
    box = SecretBox(settings.secret_key)
    secret = box.decrypt(user.totp_pending_enc or "") if user.totp_pending_enc else None
    if user.totp_enabled or secret is None:
        db.rollback()
        raise HTTPException(status_code=409, detail="Önce kurulumu başlat.")
    counter = matching_counter(secret, payload.code, None)
    if counter is None:
        db.rollback()
        raise HTTPException(status_code=401, detail=BAD_CODE)
    user.totp_secret_enc, user.totp_pending_enc, user.totp_last_counter = user.totp_pending_enc, None, counter
    codes = _replace_recovery_codes(db, user)
    # The session gains privileges, so it gets a new token.
    token = start_session(db, user, request, response, settings, remember=auth.session.remember, mfa_verified=True)
    audit.record(db, "2fa.enabled", actor=user)
    db.commit()
    notify(background, request, settings, user, "2fa.enabled")
    return RecoveryCodes(recovery_codes=codes, session=_state(user, token, True, settings))


@router.post("/2fa/recovery-codes", response_model=list[str])
def regenerate_recovery_codes(
    payload: CodeRequest,
    request: Request,
    background: BackgroundTasks,
    auth: Auth = Depends(require_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """New recovery codes (the old ones stop working); needs a current authenticator code."""
    user = _locked(db, auth.user)
    secret = SecretBox(settings.secret_key).decrypt(user.totp_secret_enc or "")
    counter = secret and matching_counter(secret, payload.code, user.totp_last_counter)
    if not counter:
        db.rollback()
        raise HTTPException(status_code=401, detail=BAD_CODE)
    user.totp_last_counter = counter
    codes = _replace_recovery_codes(db, user)
    audit.record(db, "2fa.recovery_codes_regenerated", actor=user)
    db.commit()
    notify(background, request, settings, user, "2fa.recovery_codes_regenerated")
    return codes


def _replace_recovery_codes(db: Session, user: User) -> list[str]:
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    codes = new_recovery_codes()
    db.add_all(RecoveryCode(user_id=user.id, code_hash=hash_token(normalize_recovery_code(c))) for c in codes)
    return codes
