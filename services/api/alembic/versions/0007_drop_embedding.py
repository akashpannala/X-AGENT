"""Drop embedding column from kb_chunks

Revision ID: 0007_drop_embedding
Revises: 0006_webhook_events
Create Date: 2026-12-28 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_drop_embedding"
down_revision: str | None = "0006_webhook_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("kb_chunks", "embedding")


def downgrade() -> None:
    op.add_column(
        "kb_chunks",
        sa.Column("embedding", sa.JSON(), nullable=True),
    )
