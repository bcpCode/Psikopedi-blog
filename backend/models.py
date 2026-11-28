"""ORM models. Every change here needs an Alembic migration (`alembic check` enforces it)."""

import datetime as dt

from sqlalchemy import Date, DateTime, Identity, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .categories import DEFAULT_CATEGORY
from .database import Base


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    author: Mapped[str] = mapped_column(String(100), default="Psikopedi")
    date: Mapped[dt.date] = mapped_column(Date, default=dt.date.today, index=True)
    summary: Mapped[str] = mapped_column(String(500), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    image_url: Mapped[str] = mapped_column(String(500), default="")
    category: Mapped[str] = mapped_column(String(50), default=DEFAULT_CATEGORY, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
