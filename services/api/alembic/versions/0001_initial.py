"""Initial CyberGuardian schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-01 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("commit_sha", sa.String(length=64), nullable=False, unique=True),
        sa.Column("merged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("author", sa.String(length=128), nullable=True),
        sa.Column("check_result", sa.String(length=32), nullable=True),
        sa.Column(
            "override",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "data",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("summary_trust", sa.String(length=8), nullable=True),
    )

    op.create_table(
        "snapshot_diffs",
        sa.Column("from_sha", sa.String(length=64), primary_key=True),
        sa.Column("to_sha", sa.String(length=64), primary_key=True),
        sa.Column(
            "diff",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.create_table(
        "journal_entries",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("author", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("files", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("route_keys", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("trust_level", sa.String(length=8), nullable=False),
        sa.Column("embedding", Vector(384), nullable=True),
    )

    op.create_table(
        "kb_chunks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("ref_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=True),
    )

    op.create_table(
        "alerts",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("src_ip", sa.String(length=64), nullable=False),
        sa.Column("predicted_class", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("window", postgresql.JSONB(), nullable=False),
        sa.Column("top_features", postgresql.JSONB(), nullable=False),
        sa.Column("endpoints", postgresql.JSONB(), nullable=False),
        sa.Column("app_version", sa.String(length=128), nullable=False),
        sa.Column("model_versions", postgresql.JSONB(), nullable=False),
        sa.Column(
            "auto_banned",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'alert_posted'"),
        ),
    )
    op.create_index("ix_alerts_ts", "alerts", ["ts"])

    op.create_table(
        "reports",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(length=64),
            sa.ForeignKey("alerts.id"),
            nullable=False,
        ),
        sa.Column("hypothesis", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(length=16), nullable=True),
        sa.Column("severity_inputs", postgresql.JSONB(), nullable=True),
        sa.Column("suggested_fix", sa.Text(), nullable=True),
        sa.Column("evidence", postgresql.JSONB(), nullable=True),
        sa.Column("memory_citations", postgresql.JSONB(), nullable=True),
        sa.Column(
            "complete",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("acknowledged_by", sa.String(length=128), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_reports_alert_id", "reports", ["alert_id"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(length=64),
            sa.ForeignKey("alerts.id"),
            nullable=False,
        ),
        sa.Column("agent", sa.String(length=64), nullable=False),
        sa.Column("input", postgresql.JSONB(), nullable=True),
        sa.Column("output", postgresql.JSONB(), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_runs_alert_id", "agent_runs", ["alert_id"])

    op.create_table(
        "bans",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("ip", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "alert_id",
            sa.String(length=64),
            sa.ForeignKey("alerts.id"),
            nullable=True,
        ),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_bans_ip", "bans", ["ip"])

    op.create_table(
        "allowlist",
        sa.Column("ip", sa.String(length=64), primary_key=True),
        sa.Column("note", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("allowlist")
    op.drop_index("ix_bans_ip", table_name="bans")
    op.drop_table("bans")
    op.drop_index("ix_agent_runs_alert_id", table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index("ix_reports_alert_id", table_name="reports")
    op.drop_table("reports")
    op.drop_index("ix_alerts_ts", table_name="alerts")
    op.drop_table("alerts")
    op.drop_table("kb_chunks")
    op.drop_table("journal_entries")
    op.drop_table("snapshot_diffs")
    op.drop_table("snapshots")
