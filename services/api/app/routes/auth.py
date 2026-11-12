from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from ..auth import issue_session_token, require_admin, verify_password
from ..config import Settings, get_settings

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    password: str


class LoginResponse(BaseModel):
    token: str
    token_type: str
    expires_in: int


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginResponse:
    if settings.auth_mode != "local":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="password login disabled; use Supabase Auth",
        )
    if not verify_password(body.password, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid credentials",
        )
    return LoginResponse(
        token=issue_session_token(settings),
        token_type="bearer",
        expires_in=settings.session_ttl_seconds,
    )


@router.get("/me")
def me(subject: Annotated[str, Depends(require_admin)]) -> dict[str, str]:
    return {"subject": subject}
