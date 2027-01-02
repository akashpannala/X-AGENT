from typing import Annotated

from fastapi import APIRouter, Depends

from ..auth import require_user

router = APIRouter(tags=["auth"])


@router.get("/me")
def me(subject: Annotated[str, Depends(require_user)]) -> dict[str, str]:
    return {"subject": subject}
