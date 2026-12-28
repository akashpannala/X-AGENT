from __future__ import annotations


def normalize_query(text: str) -> str:
    """Normalize a search query for ILIKE matching."""
    return f"%{text.strip()}%"

