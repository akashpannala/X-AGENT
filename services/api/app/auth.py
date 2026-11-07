import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import Settings, get_settings

SESSION_SALT = "cyberguardian-admin-session"


def verify_password(password: str, settings: Settings) -> bool:
    return hmac.compare_digest(password, settings.admin_password)


def issue_session_token(settings: Settings) -> str:
    serializer = URLSafeTimedSerializer(settings.session_secret, salt=SESSION_SALT)
    return serializer.dumps({"sub": "admin"})


def require_admin(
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
