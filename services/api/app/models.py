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
    Column("author", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("pr_number", Integer, nullable=True),
    Column("files", ARRAY(Text), nullable=True),
    Column("route_keys", ARRAY(Text), nullable=True),
    Column("body", Text, nullable=True),
    Column("source", Text, nullable=True),
    Column("trust_level", String(8), nullable=False),
)
