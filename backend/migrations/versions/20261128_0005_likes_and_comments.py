"""Readers' likes and pre-moderated comments, with counters on posts (H7).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28 16:36:12.671395+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "comments",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("author_name", sa.String(length=40), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("body_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column(
            "flags", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("is_team", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "approved_at IS NOT NULL OR status <> 'approved'", name=op.f("ck_comments_approved_has_time")
        ),
        sa.CheckConstraint("status IN ('pending', 'approved')", name=op.f("ck_comments_status")),
        sa.CheckConstraint("user_id IS NOT NULL OR NOT is_team", name=op.f("ck_comments_team_has_user")),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name=op.f("fk_comments_approved_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["comments.id"], name=op.f("fk_comments_parent_id_comments"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["post_id"], ["posts.id"], name=op.f("fk_comments_post_id_posts"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_comments_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comments")),
    )
    op.create_index(op.f("ix_comments_body_hash"), "comments", ["body_hash"], unique=False)
    op.create_index(op.f("ix_comments_parent_id"), "comments", ["parent_id"], unique=False)
    op.create_index("ix_comments_post_status", "comments", ["post_id", "status"], unique=False)
    op.create_index(op.f("ix_comments_status"), "comments", ["status"], unique=False)
    op.create_table(
        "post_likes",
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("visitor", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["post_id"], ["posts.id"], name=op.f("fk_post_likes_post_id_posts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("post_id", "visitor", name=op.f("pk_post_likes")),
    )
    op.create_index(op.f("ix_post_likes_created_at"), "post_likes", ["created_at"], unique=False)
    op.add_column("posts", sa.Column("like_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("posts", sa.Column("comment_count", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("posts", "comment_count")
    op.drop_column("posts", "like_count")
    op.drop_index(op.f("ix_post_likes_created_at"), table_name="post_likes")
    op.drop_table("post_likes")
    op.drop_index(op.f("ix_comments_status"), table_name="comments")
    op.drop_index("ix_comments_post_status", table_name="comments")
    op.drop_index(op.f("ix_comments_parent_id"), table_name="comments")
    op.drop_index(op.f("ix_comments_body_hash"), table_name="comments")
    op.drop_table("comments")
