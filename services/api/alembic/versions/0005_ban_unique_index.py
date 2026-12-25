"""Unique active ban per project+ip

Revision ID: 0005_ban_unique_index
Revises: 0004_github_app
Create Date: 2026-12-25 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_ban_unique_index"
down_revision: str | None = "0004_github_app"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_bans_project_ip_active",
        "bans",
        ["project_id", "ip"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_bans_project_ip_active",
        table_name="bans",
    )
