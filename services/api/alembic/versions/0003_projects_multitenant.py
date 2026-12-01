"""Multi-tenant projects, runtime logs, and project-scoped tables

Revision ID: 0003_projects_multitenant
Revises: 0002_repo_connections
Create Date: 2026-12-01 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_projects_multitenant"
down_revision: str | None = "0002_repo_connections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPED_TABLES = (
    "alerts",
    "snapshots",
    "snapshot_diffs",
    "journal_entries",
    "reports",
    "agent_runs",
    "bans",
    "allowlist",
    "kb_chunks",
    "repo_connections",
    "pull_request_reviews",
)


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("site_url", sa.Text(), nullable=True),
        sa.Column("vercel_project_id", sa.String(length=128), nullable=True),
        sa.Column("vercel_team_id", sa.String(length=128), nullable=True),
        sa.Column("vercel_token_ciphertext", sa.Text(), nullable=True),
        sa.Column("vercel_token_hint", sa.String(length=16), nullable=True),
        sa.Column(
            "log_retention_days",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("7"),
        ),
        sa.Column("telemetry_last_pulled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("telemetry_last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])

    op.create_table(
        "runtime_logs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=64),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("src_ip", sa.String(length=64), nullable=True),
        sa.Column("method", sa.String(length=16), nullable=True),
        sa.Column("path", sa.Text(), nullable=True),
        sa.Column("query", sa.Text(), nullable=True),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("session_id", sa.String(length=128), nullable=True),
        sa.Column("app_version", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=True),
        sa.Column(
            "raw",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id",
            "source_id",
            name="uq_runtime_logs_project_source",
        ),
    )
    op.create_index(
        "ix_runtime_logs_project_ts", "runtime_logs", ["project_id", "ts"]
    )
    op.create_index("ix_runtime_logs_expires_at", "runtime_logs", ["expires_at"])

    for table in SCOPED_TABLES:
        op.add_column(table, sa.Column("project_id", sa.String(length=64), nullable=True))

    op.add_column(
        "bans",
        sa.Column(
            "sync_state",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
    )
    op.add_column("bans", sa.Column("sync_error", sa.Text(), nullable=True))
    op.add_column("bans", sa.Column("vercel_rule_id", sa.String(length=128), nullable=True))
    op.add_column(
        "bans", sa.Column("sync_attempted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("bans", sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(
        """
        DO $$
        DECLARE
            rec RECORD;
            legacy_id TEXT;
            needs_legacy BOOLEAN;
        BEGIN
            FOR rec IN SELECT id FROM repo_connections LOOP
                legacy_id := 'legacy-conn-' || substr(md5(rec.id), 1, 20);
                INSERT INTO projects (
                    id, owner_id, name, created_at, updated_at
                )
                VALUES (
                    legacy_id,
                    'system:legacy',
                    'Legacy connection ' || left(rec.id, 100),
                    now(),
                    now()
                )
                ON CONFLICT (id) DO NOTHING;
                UPDATE repo_connections
                SET project_id = legacy_id
                WHERE id = rec.id;
            END LOOP;

            UPDATE pull_request_reviews pr
            SET project_id = rc.project_id
            FROM repo_connections rc
            WHERE pr.connection_id = rc.id
              AND pr.project_id IS NULL;

            SELECT EXISTS (
                SELECT 1 FROM alerts WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM snapshots WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM snapshot_diffs WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM journal_entries WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM reports WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM agent_runs WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM bans WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM allowlist WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM kb_chunks WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM repo_connections WHERE project_id IS NULL
                UNION ALL
                SELECT 1 FROM pull_request_reviews WHERE project_id IS NULL
            ) INTO needs_legacy;

            IF needs_legacy THEN
                INSERT INTO projects (
                    id, owner_id, name, created_at, updated_at
                )
                VALUES (
                    'legacy-unassigned',
                    'system:legacy',
                    'Legacy unassigned',
                    now(),
                    now()
                )
                ON CONFLICT (id) DO NOTHING;

                UPDATE alerts SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE snapshots SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE snapshot_diffs SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE journal_entries SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE reports SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE agent_runs SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE bans SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE allowlist SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE kb_chunks SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE repo_connections SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
                UPDATE pull_request_reviews SET project_id = 'legacy-unassigned'
                WHERE project_id IS NULL;
            END IF;
        END $$;
        """
    )

    for table in SCOPED_TABLES:
        op.alter_column(
            table,
            "project_id",
            existing_type=sa.String(length=64),
            nullable=False,
        )
        op.create_foreign_key(
            f"fk_{table}_project_id",
            table,
            "projects",
            ["project_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.drop_constraint("snapshots_commit_sha_key", "snapshots", type_="unique")
    op.create_unique_constraint(
        "uq_snapshots_project_commit",
        "snapshots",
        ["project_id", "commit_sha"],
    )

    op.drop_constraint("snapshot_diffs_pkey", "snapshot_diffs", type_="primary")
    op.create_primary_key(
        "pk_snapshot_diffs",
        "snapshot_diffs",
        ["project_id", "from_sha", "to_sha"],
    )

    op.create_unique_constraint(
        "uq_repo_connections_project", "repo_connections", ["project_id"]
    )

    op.drop_constraint("allowlist_pkey", "allowlist", type_="primary")
    op.create_primary_key("pk_allowlist", "allowlist", ["project_id", "ip"])

    op.create_index("ix_alerts_project_ts", "alerts", ["project_id", "ts"])
    op.create_index(
        "ix_snapshots_project_merged", "snapshots", ["project_id", "merged_at"]
    )
    op.create_index(
        "ix_journal_entries_project_created",
        "journal_entries",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_reports_project_created", "reports", ["project_id", "created_at"]
    )
    op.create_index("ix_agent_runs_project", "agent_runs", ["project_id"])
    op.create_index("ix_bans_project_ip", "bans", ["project_id", "ip"])
    op.create_index("ix_kb_chunks_project", "kb_chunks", ["project_id"])
    op.create_index(
        "ix_pull_request_reviews_project_created",
        "pull_request_reviews",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_pull_request_reviews_project_created",
        table_name="pull_request_reviews",
    )
    op.drop_index("ix_kb_chunks_project", table_name="kb_chunks")
    op.drop_index("ix_bans_project_ip", table_name="bans")
    op.drop_index("ix_agent_runs_project", table_name="agent_runs")
    op.drop_index("ix_reports_project_created", table_name="reports")
    op.drop_index(
        "ix_journal_entries_project_created", table_name="journal_entries"
    )
    op.drop_index("ix_snapshots_project_merged", table_name="snapshots")
    op.drop_index("ix_alerts_project_ts", table_name="alerts")

    op.drop_constraint("pk_allowlist", "allowlist", type_="primary")
    op.drop_constraint(
        "uq_repo_connections_project", "repo_connections", type_="unique"
    )
    op.drop_constraint("pk_snapshot_diffs", "snapshot_diffs", type_="primary")
    op.drop_constraint(
        "uq_snapshots_project_commit", "snapshots", type_="unique"
    )

    for table in SCOPED_TABLES:
        op.drop_constraint(f"fk_{table}_project_id", table, type_="foreignkey")
        op.drop_column(table, "project_id")

    op.create_primary_key("allowlist_pkey", "allowlist", ["ip"])
    op.create_primary_key(
        "snapshot_diffs_pkey", "snapshot_diffs", ["from_sha", "to_sha"]
    )
    op.create_unique_constraint(
        "snapshots_commit_sha_key", "snapshots", ["commit_sha"]
    )

    op.drop_column("bans", "synced_at")
    op.drop_column("bans", "sync_attempted_at")
    op.drop_column("bans", "vercel_rule_id")
    op.drop_column("bans", "sync_error")
    op.drop_column("bans", "sync_state")

    op.drop_index("ix_runtime_logs_expires_at", table_name="runtime_logs")
    op.drop_index("ix_runtime_logs_project_ts", table_name="runtime_logs")
    op.drop_table("runtime_logs")
    op.drop_index("ix_projects_owner_id", table_name="projects")
    op.drop_table("projects")
