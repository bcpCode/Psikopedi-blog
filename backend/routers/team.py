"""Team management (admins only): invitations, roles, suspension, 2FA reset, audit log."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import Settings, get_settings
from ..database import get_db
from ..mail import invite_mail
from ..models import AuditLog, RecoveryCode, User
from ..permissions import Perm, Role, UserStatus
from ..repository import MAX_ID
from ..schemas import AuditEntry, InviteRequest, UserOut, UserUpdate
from ..security import Auth, require_permission
from ..sessions import revoke_all
from ..utils import slugify
from .auth import INVITE_TOKEN_LIFETIME, _issue_email_token, notify

router = APIRouter(prefix="/api/v1/team", tags=["team"])
admin_only = require_permission(Perm.MANAGE_TEAM)
UserId = Annotated[int, Path(ge=1, le=MAX_ID)]


def _user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı.")
    return user


def _unique_username(db: Session, wanted: str) -> str:
    base = slugify(wanted)[:26].strip("-") or "yazar"
    taken = set(db.scalars(select(User.username).where(User.username.like(f"{base}%"))))
    name, k = base, 2
    while name in taken:
        name, k = f"{base}-{k}", k + 1
    return name


def _send_invite(
    background: BackgroundTasks, request: Request, settings: Settings, user: User, inviter: User, token: str
):
    mail = invite_mail(settings, user.email, user.display_name, inviter.display_name, token)
    background.add_task(request.app.state.mailer.send, mail)


@router.get("/directory")
def directory(auth: Auth = Depends(require_permission(Perm.WRITE_ANY_ARTICLE)), db: Session = Depends(get_db)):
    """Names and roles of the active team, for editors' filters. No e-mail addresses."""
    with db.begin():
        rows = db.scalars(select(User).where(User.status == UserStatus.ACTIVE).order_by(User.display_name))
        return [{"id": u.id, "display_name": u.display_name, "role": u.role} for u in rows]


@router.get("/users", response_model=list[UserOut])
def list_users(auth: Auth = Depends(admin_only), db: Session = Depends(get_db)):
    with db.begin():
        return list(db.scalars(select(User).order_by(User.created_at)))


@router.post("/invites", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def invite(
    payload: InviteRequest,
    request: Request,
    background: BackgroundTasks,
    auth: Auth = Depends(admin_only),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Create an account in the `invited` state and e-mail a link to set its password."""
    if db.scalar(select(User.id).where(User.email == payload.email)):
        raise HTTPException(status_code=409, detail="Bu e-posta adresiyle bir hesap zaten var.")
    if payload.username and db.scalar(select(User.id).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı alınmış.")
    user = User(
        email=payload.email,
        username=payload.username or _unique_username(db, payload.email.split("@")[0]),
        display_name=payload.display_name,
        role=payload.role,
        status=UserStatus.INVITED,
    )
    db.add(user)
    db.flush()
    token = _issue_email_token(db, user, "invite", INVITE_TOKEN_LIFETIME)
    audit.record(db, "invite.created", actor=auth.user, target=user, role=payload.role)
    db.commit()
    _send_invite(background, request, settings, user, auth.user, token)
    return user


@router.post("/users/{user_id}/invite", status_code=status.HTTP_202_ACCEPTED)
def resend_invite(
    user_id: UserId,
    request: Request,
    background: BackgroundTasks,
    auth: Auth = Depends(admin_only),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Send a fresh invitation link; the previous one stops working."""
    user = _user_or_404(db, user_id)
    if user.status != UserStatus.INVITED:
        raise HTTPException(status_code=409, detail="Bu kullanıcı daveti zaten kabul etti.")
    token = _issue_email_token(db, user, "invite", INVITE_TOKEN_LIFETIME)
    audit.record(db, "invite.resent", actor=auth.user, target=user)
    db.commit()
    _send_invite(background, request, settings, user, auth.user, token)
    return {"detail": "Davet yeniden gönderildi."}


def _active_admins(db: Session) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(User).where(User.role == Role.ADMIN, User.status == UserStatus.ACTIVE)
        )
        or 0
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: UserId, payload: UserUpdate, auth: Auth = Depends(admin_only), db: Session = Depends(get_db)):
    """Change a member's name, role or status. Suspending ends their sessions at once."""
    user = _user_or_404(db, user_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if user.id == auth.user.id and ({"role", "status"} & changes.keys()):
        raise HTTPException(status_code=409, detail="Kendi rolünü ya da durumunu değiştiremezsin.")
    if "status" in changes and user.status == UserStatus.INVITED:
        raise HTTPException(status_code=409, detail="Davet edilen bir hesap henüz açılmadı.")
    removes_admin = user.role == Role.ADMIN and (
        changes.get("role", Role.ADMIN) != Role.ADMIN or changes.get("status") == UserStatus.SUSPENDED
    )
    if removes_admin and user.status == UserStatus.ACTIVE and _active_admins(db) <= 1:
        raise HTTPException(status_code=409, detail="Son yöneticiyi kaldıramazsın.")

    before = {field: getattr(user, field) for field in changes}
    for field, value in changes.items():
        setattr(user, field, value)
    if changes.get("status") == UserStatus.SUSPENDED:
        revoke_all(db, user.id)
    if changes:
        audit.record(
            db,
            "user.updated",
            actor=auth.user,
            target=user,
            changes={k: {"from": str(before[k]), "to": str(v)} for k, v in changes.items()},
        )
    db.commit()
    return user


@router.post("/users/{user_id}/reset-2fa", status_code=status.HTTP_204_NO_CONTENT)
def reset_two_factor(
    user_id: UserId,
    request: Request,
    background: BackgroundTasks,
    auth: Auth = Depends(admin_only),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """For a member who lost their phone and recovery codes: they set 2FA up again at next sign-in."""
    user = _user_or_404(db, user_id)
    if user.id == auth.user.id:
        raise HTTPException(status_code=409, detail="Kendi doğrulamanı buradan sıfırlayamazsın.")
    user.totp_secret_enc = user.totp_pending_enc = None
    user.totp_last_counter = None
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    revoke_all(db, user.id)
    audit.record(db, "2fa.reset", actor=auth.user, target=user)
    db.commit()
    notify(background, request, settings, user, "2fa.reset")


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(
    auth: Auth = Depends(require_permission(Perm.READ_AUDIT_LOG)),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1, description="Page backwards from this entry"),
):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if before_id is not None:
        stmt = stmt.where(AuditLog.id < before_id)
    with db.begin():
        return list(db.scalars(stmt))
