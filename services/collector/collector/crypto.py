from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet


def decrypt_token(ciphertext: str, secret: str) -> str:
    if not secret:
        raise RuntimeError(
            "COLLECTOR_SECRET_ENCRYPTION_KEY (or COLLECTOR_SESSION_SECRET) is required"
        )
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
