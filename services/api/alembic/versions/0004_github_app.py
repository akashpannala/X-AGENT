"""GitHub App repository connections

Revision ID: 0004_github_app
Revises: 0003_projects_multitenant
Create Date: 2026-12-17 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_github_app"
down_revision: str | None = "0003_projects_multitenant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repo_connections",
        sa.Column("installation_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "repo_connections",
        sa.Column("github_repo_id", sa.BigInteger(), nullable=True),
    )
    op.execute(
        """
        UPDATE repo_connections
        SET enabled = false,
            last_error = 'GitHub PAT connections are no longer supported; reconnect with the GitHub App'
        WHERE provider <> 'github_app'
        """
    )
    op.drop_column("repo_connections", "token_ciphertext")
    op.drop_column("repo_connections", "token_hint")
    op.create_index(
        "ix_repo_connections_installation_id",
        "repo_connections",
        ["installation_id"],
    )
    op.create_unique_constraint(
        "uq_repo_connections_installation_repo",
        "repo_connections",
        ["installation_id", "github_repo_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_repo_connections_installation_repo",
        "repo_connections",
        type_="unique",
    )
    op.drop_index(
        "ix_repo_connections_installation_id", table_name="repo_connections"
    )
    op.add_column(
        "repo_connections",
        sa.Column(
            "token_ciphertext",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "repo_connections",
        sa.Column(
            "token_hint",
            sa.String(length=16),
            nullable=False,
            server_default="",
        ),
    )
    op.alter_column("repo_connections", "token_ciphertext", server_default=None)
    op.alter_column("repo_connections", "token_hint", server_default=None)
    op.drop_column("repo_connections", "github_repo_id")
    op.drop_column("repo_connections", "installation_id")
