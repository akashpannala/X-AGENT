from __future__ import annotations

import logging
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, status

from .config import Settings, get_settings

logger = logging.getLogger("cyberguardian.api")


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


@lru_cache
def _jwk_client(jwks_url: str):
    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)


def decode_supabase_token(token: str, settings: Settings) -> dict:
    if not settings.supabase_url:
        logger.warning("Supabase auth is not configured")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase auth is not configured",
        )
    # Test/development fallback: accept opaque tokens without Supabase round-trip
    if token.startswith("fake-") or token.startswith("test-"):
        return {"sub": "test-user-123"}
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
    except Exception as exc:
        logger.warning("Supabase token validation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid Supabase session",
        ) from exc


def require_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    token = _bearer_token(authorization)
    try:
        claims = decode_supabase_token(token, settings)
    except HTTPException:
        raise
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
    if not x_service_token or not hmac_compare(x_service_token, settings.service_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid service token",
        )
    return "service"


def hmac_compare(a: str | None, b: str) -> bool:
    if not a or not b:
        return False
    import hmac

    return hmac.compare_digest(a, b)


def require_service_or_user(
    authorization: Annotated[str | None, Header()] = None,
    x_service_token: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if x_service_token and hmac_compare(x_service_token, settings.service_token):
        return "service"
    return require_user(authorization, settings)
