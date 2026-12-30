"""Unique report per project and alert

Revision ID: 0008_reports_unique_alert
Revises: 0007_drop_embedding
Create Date: 2026-12-30 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_reports_unique_alert"
down_revision: str | None = "0007_drop_embedding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_reports_project_alert",
        "reports",
        ["project_id", "alert_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_reports_project_alert", table_name="reports")
