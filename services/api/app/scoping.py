from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import projects


def owned_project(
    session: Session, project_id: str, owner_id: str
) -> dict[str, Any]:
    row = (
        session.execute(
            select(projects).where(
                projects.c.id == project_id,
                projects.c.owner_id == owner_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="project not found",
        )
    return dict(row)
