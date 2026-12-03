from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_session
from ..models import pull_request_reviews
from ..scoping import owned_project

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("")
def list_reviews(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    rows = (
        session.execute(
            select(pull_request_reviews)
            .where(pull_request_reviews.c.project_id == project_id)
            .order_by(pull_request_reviews.c.created_at.desc())
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.get("/{review_id}")
def get_review(
    review_id: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    owned_project(session, project_id, user_id)
    row = (
        session.execute(
            select(pull_request_reviews).where(
                pull_request_reviews.c.project_id == project_id,
                pull_request_reviews.c.id == review_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)
