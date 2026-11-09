from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..db import get_session
from ..models import pull_request_reviews

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("")
def list_reviews(
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(pull_request_reviews).order_by(
                pull_request_reviews.c.created_at.desc()
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.get("/{review_id}")
def get_review(
    review_id: str,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, Any]:
    row = (
        session.execute(
            select(pull_request_reviews).where(
                pull_request_reviews.c.id == review_id
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)
