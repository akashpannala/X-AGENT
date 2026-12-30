from __future__ import annotations


def normalize_query(text: str) -> str:
    """Normalize a search query for ILIKE matching."""
    escaped = (
        text.strip()
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    return f"%{escaped}%"

