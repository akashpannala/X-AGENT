from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    MetaData,
    String,
    Table,
)
from sqlalchemy.dialects.postgresql import JSONB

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
