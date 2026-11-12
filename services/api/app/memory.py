from __future__ import annotations

import hashlib
import math

DIMS = 384


def hash_embedding(text: str, dims: int = DIMS) -> list[float]:
    """Deterministic placeholder embedding until a real embedding model is wired."""

    values = [0.0] * dims
    raw = text.encode("utf-8")
    counter = 0
    while len(raw) > 0 or counter == 0:
        digest = hashlib.sha256(raw + counter.to_bytes(4, "big")).digest()
        for index, byte in enumerate(digest):
            if index % 2 == 0:
                values[(counter * 16 + index // 2) % dims] += (byte / 127.5) - 1.0
        counter += 1
        if counter > dims // 16:
            break
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]
