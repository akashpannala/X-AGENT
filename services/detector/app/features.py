from __future__ import annotations

from typing import Any

FEATURE_NAMES = (
    "requests",
    "rate",
    "4xx_share",
    "failed_logins",
    "distinct_paths",
    "sensitive_paths",
)


def feature_vector(row: dict[str, Any]) -> list[float]:
    requests = float(row.get("requests", 0))
    return [
        requests,
        float(row.get("rate", 0.0)),
        float(row.get("4xx_share", 0.0)),
        float(row.get("failed_logins", 0)),
        float(row.get("distinct_paths", 0)),
        float(row.get("sensitive_paths", 0)),
    ]


def rows_to_matrix(rows: list[dict[str, Any]]) -> list[list[float]]:
    return [feature_vector(row) for row in rows]


def is_attack_label(label: str) -> bool:
    normalized = (label or "").strip().lower()
    return normalized not in {"", "benign", "normal"}
