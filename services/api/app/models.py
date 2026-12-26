from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

metadata = MetaData()

projects = Table(
    "projects",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("owner_id", String(64), nullable=False, index=True),
    Column("name", String(128), nullable=False),
    Column("site_url", Text, nullable=True),
    Column("vercel_project_id", String(128), nullable=True),
    Column("vercel_team_id", String(128), nullable=True),
    Column("vercel_token_ciphertext", Text, nullable=True),
    Column("vercel_token_hint", String(16), nullable=True),
    Column("log_retention_days", Integer, nullable=False),
    Column("telemetry_last_pulled_at", DateTime(timezone=True), nullable=True),
    Column("telemetry_last_error", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


runtime_logs = Table(
    "runtime_logs",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("src_ip", String(64), nullable=True),
    Column("method", String(16), nullable=True),
    Column("path", Text, nullable=True),
    Column("query", Text, nullable=True),
    Column("status", Integer, nullable=True),
    Column("size", Integer, nullable=True),
    Column("duration_ms", Float, nullable=True),
    Column("user_agent", Text, nullable=True),
    Column("session_id", String(128), nullable=True),
    Column("app_version", String(128), nullable=True),
    Column("source", String(32), nullable=False),
    Column("source_id", String(128), nullable=True),
    Column("raw", JSONB, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "project_id", "source_id", name="uq_runtime_logs_project_source"
    ),
)

alerts = Table(
    "alerts",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("src_ip", String(64), nullable=False),
    Column("predicted_class", String(64), nullable=False),
    Column("confidence", Float, nullable=False),
    Column("window", JSONB, nullable=False),
    Column("top_features", JSONB, nullable=False),
    Column("endpoints", JSONB, nullable=False),
    Column("app_version", String(128), nullable=False),
    Column("model_versions", JSONB, nullable=False),
    Column("auto_banned", Boolean, nullable=False),
    Column("status", String(32), nullable=False),
)


snapshots = Table(
    "snapshots",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("commit_sha", String(64), nullable=False),
    Column("repo", String(256), nullable=True),
    Column("merged_at", DateTime(timezone=True), nullable=True),
    Column("pr_number", Integer, nullable=True),
    Column("author", String(128), nullable=True),
    Column("check_result", String(32), nullable=True),
    Column("override", Boolean, nullable=False),
    Column("data", JSONB, nullable=False),
    Column("summary", Text, nullable=True),
    Column("summary_trust", String(8), nullable=True),
    UniqueConstraint(
        "project_id", "commit_sha", name="uq_snapshots_project_commit"
    ),
)

snapshot_diffs = Table(
    "snapshot_diffs",
    metadata,
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("from_sha", String(64), primary_key=True),
    Column("to_sha", String(64), primary_key=True),
    Column("diff", JSONB, nullable=False),
)

journal_entries = Table(
    "journal_entries",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", String(32), nullable=False),
    Column("repo", String(256), nullable=True),
    Column("author", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("pr_number", Integer, nullable=True),
    Column("files", ARRAY(Text), nullable=True),
    Column("route_keys", ARRAY(Text), nullable=True),
    Column("body", Text, nullable=True),
    Column("source", Text, nullable=True),
    Column("trust_level", String(8), nullable=False),
)


reports = Table(
    "reports",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("alert_id", String(64), nullable=False),
    Column("hypothesis", Text, nullable=True),
    Column("severity", String(16), nullable=True),
    Column("severity_inputs", JSONB, nullable=True),
    Column("suggested_fix", Text, nullable=True),
    Column("evidence", JSONB, nullable=True),
    Column("memory_citations", JSONB, nullable=True),
    Column("complete", Boolean, nullable=False),
    Column("acknowledged_by", String(128), nullable=True),
    Column("acknowledged_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


agent_runs = Table(
    "agent_runs",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("alert_id", String(64), nullable=False),
    Column("agent", String(64), nullable=False),
    Column("input", JSONB, nullable=True),
    Column("output", JSONB, nullable=True),
    Column("model", String(128), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=True),
    Column("finished_at", DateTime(timezone=True), nullable=True),
)


bans = Table(
    "bans",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("ip", String(64), nullable=False),
    Column("source", String(16), nullable=False),
    Column("reason", Text, nullable=True),
    Column("alert_id", String(64), nullable=True),
    Column("created_by", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    Column("sync_state", String(16), nullable=False),
    Column("sync_error", Text, nullable=True),
    Column("vercel_rule_id", String(128), nullable=True),
    Column("sync_attempted_at", DateTime(timezone=True), nullable=True),
    Column("synced_at", DateTime(timezone=True), nullable=True),
)


allowlist = Table(
    "allowlist",
    metadata,
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("ip", String(64), primary_key=True),
    Column("note", Text, nullable=True),
)


kb_chunks = Table(
    "kb_chunks",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("source", Text, nullable=False),
    Column("ref_id", String(128), nullable=True),
    Column("title", Text, nullable=True),
    Column("text", Text, nullable=False),
    Column("embedding", Vector(384), nullable=True),
)


repo_connections = Table(
    "repo_connections",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("provider", String(32), nullable=False),
    Column("repo", String(256), nullable=False),
    Column("installation_id", BigInteger, nullable=True),
    Column("github_repo_id", BigInteger, nullable=True),
    Column("enabled", Boolean, nullable=False),
    Column("poll_interval_seconds", Integer, nullable=False),
    Column("last_polled_at", DateTime(timezone=True), nullable=True),
    Column("last_error", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("project_id", name="uq_repo_connections_project"),
    UniqueConstraint(
        "installation_id",
        "github_repo_id",
        name="uq_repo_connections_installation_repo",
    ),
)


webhook_events = Table(
    "webhook_events",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("kind", String(32), nullable=False),
    Column("installation_id", BigInteger, nullable=True),
    Column("repository_id", BigInteger, nullable=True),
    Column("payload", JSONB, nullable=False),
    Column("processed_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


pull_request_reviews = Table(
    "pull_request_reviews",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "project_id",
        String(64),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("connection_id", String(64), nullable=False),
    Column("repo", String(256), nullable=False),
    Column("pr_number", Integer, nullable=False),
    Column("head_sha", String(64), nullable=False),
    Column("state", String(32), nullable=False),
    Column("severity", String(16), nullable=False),
    Column("reviewed_functions", Integer, nullable=False),
    Column("findings", JSONB, nullable=False),
    Column("comment_url", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
