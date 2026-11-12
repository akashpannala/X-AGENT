from __future__ import annotations

import hmac
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import Settings, get_settings

SESSION_SALT = "cyberguardian-admin-session"


def verify_password(password: str, settings: Settings) -> bool:
    return bool(settings.admin_password) and hmac.compare_digest(
        password, settings.admin_password
    )


def issue_session_token(settings: Settings) -> str:
    serializer = URLSafeTimedSerializer(settings.session_secret, salt=SESSION_SALT)
    return serializer.dumps({"sub": "admin"})


def _local_admin(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    token = authorization.removeprefix("Bearer ").strip()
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
    if data.get("sub") != "admin":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid subject",
        )
    return "admin"


@lru_cache
def _jwk_client(jwks_url: str):
    import jwt

    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)


def _is_admin_claims(claims: dict, settings: Settings) -> bool:
    email = str(claims.get("email") or "").strip().lower()
    if settings.admin_email and email == settings.admin_email.strip().lower():
        return True
    app_metadata = claims.get("app_metadata") or {}
    user_metadata = claims.get("user_metadata") or {}
    roles = {
        str(app_metadata.get("role") or "").lower(),
        str(user_metadata.get("role") or "").lower(),
    }
    return "admin" in roles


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


def require_admin(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if settings.auth_mode == "local":
        return _local_admin(authorization, settings)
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
    claims = decode_supabase_token(token, settings)
    if not _is_admin_claims(claims, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="admin access required",
        )
    return str(claims.get("email") or claims.get("sub") or "admin")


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


def require_service_or_admin(
    authorization: Annotated[str | None, Header()] = None,
    x_service_token: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if x_service_token and hmac.compare_digest(
        x_service_token, settings.service_token
    ):
        return "service"
    return require_admin(authorization, settings)
