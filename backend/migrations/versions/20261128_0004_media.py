"""Media library: processed uploads, post covers from the library, team avatars.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-28 02:34:21.507365+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("uploader_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("original_filename", sa.String(length=200), server_default="", nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("has_alpha", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("alt", sa.String(length=300), server_default="", nullable=False),
        sa.Column("caption", sa.String(length=300), server_default="", nullable=False),
        sa.Column("credit", sa.String(length=200), server_default="", nullable=False),
        sa.Column("focal_x", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("focal_y", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("variants", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('image', 'avatar')", name=op.f("ck_media_kind")),
        sa.CheckConstraint("focal_x BETWEEN 0 AND 1 AND focal_y BETWEEN 0 AND 1", name=op.f("ck_media_focal_point")),
        sa.ForeignKeyConstraint(
            ["uploader_id"], ["users.id"], name=op.f("fk_media_uploader_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media")),
        sa.UniqueConstraint("kind", "sha256", name="uq_media_kind_sha256"),
    )
    op.create_index(op.f("ix_media_uploader_id"), "media", ["uploader_id"], unique=False)
    op.add_column("posts", sa.Column("cover_media_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_posts_cover_media_id"), "posts", ["cover_media_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_posts_cover_media_id_media"), "posts", "media", ["cover_media_id"], ["id"], ondelete="RESTRICT"
    )
    op.add_column("users", sa.Column("avatar_media_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_users_avatar_media_id_media",
        "users",
        "media",
        ["avatar_media_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_users_avatar_media_id_media", "users", type_="foreignkey")
    op.drop_column("users", "avatar_media_id")
    op.drop_constraint(op.f("fk_posts_cover_media_id_media"), "posts", type_="foreignkey")
    op.drop_index(op.f("ix_posts_cover_media_id"), table_name="posts")
    op.drop_column("posts", "cover_media_id")
    op.drop_index(op.f("ix_media_uploader_id"), table_name="media")
    op.drop_table("media")
