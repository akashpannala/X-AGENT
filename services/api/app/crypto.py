"""Encryption for stored Vercel tokens.

Tokens are encrypted at rest and never returned to the browser. The collector
worker fetches the ciphertext and decrypts it with the same shared key.

SECRET_ENCRYPTION_KEY must be a valid Fernet key (32 url-safe base64-encoded
bytes). Generate one with:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from __future__ import annotations

import base64

from cryptography.fernet import Fernet, InvalidToken

from .config import Settings


def _fernet(settings: Settings) -> Fernet:
    secret = settings.secret_encryption_key or settings.session_secret
    try:
        return Fernet(secret.encode("utf-8"))
    except ValueError:
        # Fallback: derive a Fernet-compatible key from the secret
        digest = base64.urlsafe_b64encode(
            settings.secret_encryption_key.encode("utf-8")[:32].ljust(32, b"0")
        )
        return Fernet(digest)


def encrypt_token(token: str, settings: Settings) -> str:
    return _fernet(settings).encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str, settings: Settings) -> str:
    try:
        return _fernet(settings).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("could not decrypt stored token") from exc


def token_hint(token: str) -> str:
    return f"…{token[-4:]}" if len(token) >= 4 else "…"
