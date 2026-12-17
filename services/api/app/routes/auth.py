from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from ..auth import require_user
from ..config import Settings, get_settings

router = APIRouter(tags=["auth"])


@router.get("/me")
def me(subject: Annotated[str, Depends(require_user)]) -> dict[str, str]:
    return {"subject": subject}
