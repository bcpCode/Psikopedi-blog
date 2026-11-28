"""Server-side sessions for the team.

The browser holds a random token in an HttpOnly cookie; the database holds
only its SHA-256. A session can be revoked at any time (logout, password
change, suspension), which a self-contained token such as a JWT cannot offer.
"""

import datetime as dt

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import Settings
from .crypto import hash_token, new_token
from .models import User, UserSession

# Write last_seen_at at most this often, not on every request.
TOUCH_INTERVAL = dt.timedelta(minutes=5)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def start_session(
    db: Session,
    user: User,
    request: Request,
    response: Response,
    settings: Settings,
    *,
    remember: bool,
    mfa_verified: bool,
) -> str:
    """Create a session, set its cookie and return the raw token.

    Any session the browser already had is revoked first, so a token planted
    before login can never become an authenticated one (session fixation).
    """
    old = request.cookies.get(settings.session_cookie_name)
    if old:
        revoke_token(db, old)
    token = new_token()
    created = now()
    lifetime = (
        dt.timedelta(days=settings.session_remember_days) if remember else dt.timedelta(hours=settings.session_hours)
    )
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            mfa_verified=mfa_verified,
            remember=remember,
            user_agent=(request.headers.get("user-agent") or "")[:200],
            created_at=created,
            last_seen_at=created,
            expires_at=created + lifetime,
        )
    )
    response.set_cookie(
        settings.session_cookie_name,
        token,
        # Without "remember me" the cookie ends with the browser session.
        max_age=int(lifetime.total_seconds()) if remember else None,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return token


def clear_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.session_cookie_name, path="/", secure=settings.session_cookie_secure, httponly=True, samesite="lax"
    )


def find_session(db: Session, token: str) -> UserSession | None:
    """The live session for a cookie value, if its user may still sign in."""
    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now(),
        )
    )
    if session is None or session.user.status != "active":
        return None
    if now() - session.last_seen_at > TOUCH_INTERVAL:
        session.last_seen_at = now()
    return session


def revoke_token(db: Session, token: str) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.token_hash == hash_token(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=now())
    )


def revoke_all(db: Session, user_id: int, *, except_id: int | None = None) -> int:
    stmt = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_id is not None:
        stmt = stmt.where(UserSession.id != except_id)
    return db.execute(stmt.values(revoked_at=now())).rowcount  # type: ignore[attr-defined]


def active_sessions(db: Session, user_id: int) -> list[UserSession]:
    return list(
        db.scalars(
            select(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None), UserSession.expires_at > now())
            .order_by(UserSession.last_seen_at.desc())
        )
    )
