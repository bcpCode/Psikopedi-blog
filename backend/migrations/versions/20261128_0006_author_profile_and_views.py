"""Author bio and website for the public author page; daily read counts per post (H8).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28 17:28:29.576220+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "post_views",
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["post_id"], ["posts.id"], name=op.f("fk_post_views_post_id_posts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("post_id", "day", name=op.f("pk_post_views")),
    )
    op.add_column("users", sa.Column("bio", sa.String(length=300), server_default="", nullable=False))
    op.add_column("users", sa.Column("website", sa.String(length=300), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "website")
    op.drop_column("users", "bio")
    op.drop_table("post_views")
