from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

metadata = MetaData()

alerts = Table(
    "alerts",
    metadata,
    Column("id", String(64), primary_key=True),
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
    Column("commit_sha", String(64), nullable=False, unique=True),
    Column("repo", String(256), nullable=True),
    Column("merged_at", DateTime(timezone=True), nullable=True),
    Column("pr_number", Integer, nullable=True),
    Column("author", String(128), nullable=True),
    Column("check_result", String(32), nullable=True),
    Column("override", Boolean, nullable=False),
    Column("data", JSONB, nullable=False),
    Column("summary", Text, nullable=True),
    Column("summary_trust", String(8), nullable=True),
)

snapshot_diffs = Table(
    "snapshot_diffs",
    metadata,
    Column("from_sha", String(64), primary_key=True),
    Column("to_sha", String(64), primary_key=True),
    Column("diff", JSONB, nullable=False),
)

journal_entries = Table(
    "journal_entries",
    metadata,
    Column("id", String(64), primary_key=True),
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
    Column("ip", String(64), nullable=False),
    Column("source", String(16), nullable=False),
    Column("reason", Text, nullable=True),
    Column("alert_id", String(64), nullable=True),
    Column("created_by", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
)


allowlist = Table(
    "allowlist",
    metadata,
    Column("ip", String(64), primary_key=True),
    Column("note", Text, nullable=True),
)


kb_chunks = Table(
    "kb_chunks",
    metadata,
    Column("id", String(64), primary_key=True),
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
    Column("provider", String(32), nullable=False),
    Column("repo", String(256), nullable=False),
    Column("token_ciphertext", Text, nullable=False),
    Column("token_hint", String(16), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("poll_interval_seconds", Integer, nullable=False),
    Column("last_polled_at", DateTime(timezone=True), nullable=True),
    Column("last_error", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


pull_request_reviews = Table(
    "pull_request_reviews",
    metadata,
    Column("id", String(64), primary_key=True),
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
