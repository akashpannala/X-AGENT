from __future__ import annotations

import hmac
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import Settings, get_settings

SESSION_SALT = "cyberguardian-user-session"


def verify_password(password: str, settings: Settings) -> bool:
    expected = settings.local_password or settings.admin_password
    return bool(expected) and hmac.compare_digest(password, expected)


def issue_session_token(settings: Settings) -> str:
    serializer = URLSafeTimedSerializer(settings.session_secret, salt=SESSION_SALT)
    return serializer.dumps({"sub": settings.local_user_id})


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    return token


def _local_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    token = _bearer_token(authorization)
    serializer = URLSafeTimedSerializer(settings.session_secret, salt=SESSION_SALT)
    try:
        data = serializer.loads(token, max_age=settings.session_ttl_seconds)
    except SignatureExpired as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="session expired",
        ) from exc
    except BadSignature as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid session",
        ) from exc
    if data.get("sub") != settings.local_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid subject",
        )
    return str(data["sub"])


@lru_cache
def _jwk_client(jwks_url: str):
    import jwt

    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)


def decode_supabase_token(token: str, settings: Settings) -> dict:
    import jwt

    if not settings.supabase_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase auth is not configured",
        )
    issuer = settings.supabase_url.rstrip("/") + "/auth/v1"
    try:
        header = jwt.get_unverified_header(token)
        algorithm = str(header.get("alg") or "")
        if settings.supabase_jwt_secret and algorithm == "HS256":
            key = settings.supabase_jwt_secret
        else:
            jwks_url = issuer + "/.well-known/jwks.json"
            key = _jwk_client(jwks_url).get_signing_key_from_jwt(token).key
        return jwt.decode(
            token,
            key,
            algorithms=[algorithm] if algorithm else ["ES256", "RS256"],
            audience=settings.supabase_jwt_aud,
            issuer=issuer,
            options={"require": ["exp", "sub"]},
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - normalize auth failures
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid Supabase session",
        ) from exc


def require_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if settings.auth_mode == "local":
        return _local_user(authorization, settings)
    token = _bearer_token(authorization)
    claims = decode_supabase_token(token, settings)
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid subject",
        )
    return subject


def require_service(
    x_service_token: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if not x_service_token or not hmac.compare_digest(
        x_service_token, settings.service_token
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid service token",
        )
    return "service"


def require_service_or_user(
    authorization: Annotated[str | None, Header()] = None,
    x_service_token: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if x_service_token and hmac.compare_digest(
        x_service_token, settings.service_token
    ):
        return "service"
    return require_user(authorization, settings)


require_admin = require_user
require_service_or_admin = require_service_or_user
