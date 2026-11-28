"""Audit log entries. Written in the same transaction as the action they describe."""

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog, User


def record(
    db: Session,
    action: str,
    *,
    actor: User | None = None,
    target: User | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    **details: Any,
) -> None:
    if target is not None:
        target_type, target_id = "user", target.id
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )
