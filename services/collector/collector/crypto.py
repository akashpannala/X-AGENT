from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


def decrypt_token(ciphertext: str, secret: str) -> str:
    if not secret:
        raise RuntimeError(
            "COLLECTOR_SECRET_ENCRYPTION_KEY (or COLLECTOR_SESSION_SECRET) is required"
        )
    try:
        return (
            Fernet(secret.encode("utf-8"))
            .decrypt(ciphertext.encode("ascii"))
            .decode("utf-8")
        )
    except (InvalidToken, ValueError) as exc:
        raise ValueError("could not decrypt stored token") from exc
