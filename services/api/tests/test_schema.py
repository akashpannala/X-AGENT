from sqlalchemy import UniqueConstraint

from app.models import (
    agent_runs,
    alerts,
    allowlist,
    bans,
    journal_entries,
    kb_chunks,
    projects,
    pull_request_reviews,
    repo_connections,
    reports,
    runtime_logs,
    snapshot_diffs,
    snapshots,
)

SCOPED_TABLES = (
    agent_runs,
    alerts,
    allowlist,
    bans,
    journal_entries,
    kb_chunks,
    pull_request_reviews,
    repo_connections,
    reports,
    runtime_logs,
    snapshot_diffs,
    snapshots,
)


def test_project_scoped_tables_reference_projects() -> None:
    for table in SCOPED_TABLES:
        column = table.c.project_id
        assert not column.nullable, table.name
        assert any(
            foreign_key.target_fullname == "projects.id"
            for foreign_key in column.foreign_keys
        ), table.name


def test_projects_hold_owner_and_vercel_configuration() -> None:
    names = set(projects.c.keys())
    assert {
        "id",
        "owner_id",
        "name",
        "site_url",
        "vercel_project_id",
        "vercel_team_id",
        "vercel_token_ciphertext",
        "vercel_token_hint",
        "log_retention_days",
    } <= names


def test_runtime_logs_normalized_fields_are_present() -> None:
    names = set(runtime_logs.c.keys())
    assert {
        "project_id",
        "ts",
        "src_ip",
        "method",
        "path",
        "status",
        "size",
        "app_version",
        "source",
        "source_id",
        "raw",
        "expires_at",
    } <= names


def test_multitenant_keys_include_project_id() -> None:
    assert [column.name for column in allowlist.primary_key.columns] == [
        "project_id",
        "ip",
    ]
    assert [column.name for column in snapshot_diffs.primary_key.columns] == [
        "project_id",
        "from_sha",
        "to_sha",
    ]
    assert snapshots.c.commit_sha.unique is None
    assert any(
        isinstance(constraint, UniqueConstraint)
        and constraint.name == "uq_snapshots_project_commit"
        and {column.name for column in constraint.columns}
        == {"project_id", "commit_sha"}
        for constraint in snapshots.constraints
    )
    assert any(
        isinstance(constraint, UniqueConstraint)
        and constraint.name == "uq_repo_connections_project"
        for constraint in repo_connections.constraints
    )
    assert any(
        isinstance(constraint, UniqueConstraint)
        and constraint.name == "uq_reports_project_alert"
        and {column.name for column in constraint.columns}
        == {"project_id", "alert_id"}
        for constraint in reports.constraints
    )
    assert any(
        isinstance(constraint, UniqueConstraint)
        and constraint.name == "uq_repo_connections_installation_repo"
        for constraint in repo_connections.constraints
    )


def test_repo_connections_store_github_app_identity_without_tokens() -> None:
    names = set(repo_connections.c.keys())
    assert "installation_id" in names
    assert "github_repo_id" in names
    assert "token_ciphertext" not in names
    assert "token_hint" not in names


def test_bans_store_platform_sync_state() -> None:
    names = set(bans.c.keys())
    assert {
        "sync_state",
        "sync_error",
        "vercel_rule_id",
        "sync_attempted_at",
        "synced_at",
    } <= names
