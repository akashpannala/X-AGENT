"""Webhook event persistence

Revision ID: 0006_webhook_events
Revises: 0005_ban_unique_index
Create Date: 2026-12-26 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_webhook_events"
down_revision: str | None = "0005_ban_unique_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=True),
        sa.Column("repository_id", sa.BigInteger(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_webhook_events_processed_created",
        "webhook_events",
        ["processed_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_webhook_events_processed_created",
        table_name="webhook_events",
    )
    op.drop_table("webhook_events")
