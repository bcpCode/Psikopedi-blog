"""Delete what is no longer needed: ended sessions and spent e-mail links.

Run by the worker once an hour. Rows are kept for a week after they stop
working, so "signed out everywhere" or an expired invitation can still be
looked into for a while; after that they are only a liability. The audit log
is never cleaned (the application role cannot delete from it).

Reader data needs no job: a comment the team rejects is deleted at once
(moderation.py), likes hold an anonymous hash only, and the per-IP rate limit
keys expire in Redis by themselves.
"""

import datetime as dt

from sqlalchemy import delete, or_
from sqlalchemy.orm import Session

from .models import EmailToken, UserSession

KEEP_FOR = dt.timedelta(days=7)


def purge(db: Session, now: dt.datetime | None = None) -> dict[str, int]:
    """Delete sessions and e-mail tokens that stopped working more than KEEP_FOR ago; returns the counts."""
    cutoff = (now or dt.datetime.now(dt.UTC)) - KEEP_FOR
    sessions = db.execute(
        delete(UserSession).where(or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))
    )
    tokens = db.execute(delete(EmailToken).where(or_(EmailToken.expires_at < cutoff, EmailToken.used_at < cutoff)))
    return {"sessions": sessions.rowcount, "email_tokens": tokens.rowcount}  # type: ignore[attr-defined]
