"""Request authentication and authorization dependencies.

    require_session      signed in, possibly still without a second factor
                         (only for setting up 2FA and signing out)
    require_auth         signed in with both factors
    require_permission   require_auth plus a permission from permissions.py

State-changing requests made with a session must carry the session's CSRF
token in the X-CSRF-Token header.
"""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .crypto import check_csrf_token, csrf_token
from .database import get_db
from .models import User, UserSession
from .permissions import Perm, has_permission
from .sessions import find_session

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "X-CSRF-Token"


@dataclass
class Auth:
    user: User
    session: UserSession
    token: str

    def csrf(self, settings: Settings) -> str:
        return csrf_token(settings.secret_key, self.token)


def _error(code: int, message: str, reason: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": reason, "message": message})


def require_session(
    request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> Auth:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise _error(status.HTTP_401_UNAUTHORIZED, "Giriş yapmalısın.", "not_authenticated")
    with db.begin():
        session = find_session(db, token)
    if session is None:
        raise _error(status.HTTP_401_UNAUTHORIZED, "Oturumun sona erdi, yeniden giriş yap.", "session_expired")
    if request.method not in SAFE_METHODS and not check_csrf_token(
        settings.secret_key, token, request.headers.get(CSRF_HEADER)
    ):
        raise _error(status.HTTP_403_FORBIDDEN, "Güvenlik doğrulaması başarısız; sayfayı yenile.", "csrf_failed")
    return Auth(user=session.user, session=session, token=token)


def require_auth(auth: Auth = Depends(require_session)) -> Auth:
    if not auth.session.mfa_verified:
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "Devam etmeden önce iki aşamalı doğrulamayı kur.",
            "mfa_setup_required",
        )
    return auth


def require_permission(perm: Perm):
    def dependency(auth: Auth = Depends(require_auth)) -> Auth:
        if not has_permission(auth.user.role, perm):
            raise _error(status.HTTP_403_FORBIDDEN, "Bu işlem için yetkin yok.", "forbidden")
        return auth

    return dependency


def client_ip(request: Request) -> str:
    # Behind a reverse proxy uvicorn's --proxy-headers rewrites this from
    # X-Forwarded-For, but only for the proxies in FORWARDED_ALLOW_IPS.
    return request.client.host if request.client else "unknown"
