"""Repo connections and pull request reviews

Revision ID: 0002_repo_connections
Revises: 0001_initial
Create Date: 2026-12-16 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_repo_connections"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("snapshots", sa.Column("repo", sa.String(length=256), nullable=True))
    op.add_column(
        "journal_entries", sa.Column("repo", sa.String(length=256), nullable=True)
    )
    op.create_index("ix_snapshots_repo", "snapshots", ["repo"])
    op.create_index("ix_journal_entries_repo", "journal_entries", ["repo"])

    op.create_table(
        "repo_connections",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("repo", sa.String(length=256), nullable=False),
        sa.Column("token_ciphertext", sa.Text(), nullable=False),
        sa.Column("token_hint", sa.String(length=16), nullable=False),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "poll_interval_seconds",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1800"),
        ),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_repo_connections_repo", "repo_connections", ["repo"])

    op.create_table(
        "pull_request_reviews",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("connection_id", sa.String(length=64), nullable=False),
        sa.Column("repo", sa.String(length=256), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("head_sha", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("reviewed_functions", sa.Integer(), nullable=False),
        sa.Column(
            "findings",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("comment_url", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "connection_id", "pr_number", "head_sha", name="uq_pr_review_head"
        ),
    )
    op.create_index(
        "ix_pull_request_reviews_repo", "pull_request_reviews", ["repo"]
    )


def downgrade() -> None:
    op.drop_index("ix_pull_request_reviews_repo", table_name="pull_request_reviews")
    op.drop_table("pull_request_reviews")
    op.drop_index("ix_repo_connections_repo", table_name="repo_connections")
    op.drop_table("repo_connections")
    op.drop_index("ix_journal_entries_repo", table_name="journal_entries")
    op.drop_index("ix_snapshots_repo", table_name="snapshots")
    op.drop_column("journal_entries", "repo")
    op.drop_column("snapshots", "repo")
