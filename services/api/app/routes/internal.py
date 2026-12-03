from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service
from ..db import get_session
from ..models import alerts, pull_request_reviews, repo_connections, snapshots

router = APIRouter(prefix="/internal", tags=["internal"])


class ReviewIn(BaseModel):
    project_id: str
    connection_id: str
    repo: str
    pr_number: int
    head_sha: str
    state: str
    severity: str
    reviewed_functions: int = 0
    findings: dict[str, Any] = Field(default_factory=dict)
    comment_url: str | None = None


class PolledIn(BaseModel):
    project_id: str
    error: str | None = None


@router.get("/connections")
def internal_connections(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(select(repo_connections).order_by(repo_connections.c.created_at))
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.get("/alerts")
def internal_alerts(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(select(alerts).order_by(alerts.c.ts.desc()).limit(100))
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.post("/connections/{connection_id}/polled")
def internal_polled(
    connection_id: str,
    body: PolledIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    session.execute(
        repo_connections.update()
        .where(
            repo_connections.c.id == connection_id,
            repo_connections.c.project_id == body.project_id,
        )
        .values(last_polled_at=datetime.now(timezone.utc), last_error=body.error)
    )
    session.commit()
    return {"id": connection_id, "status": "ok"}


@router.post("/reviews")
def upsert_review(
    body: ReviewIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    connection = (
        session.execute(
            select(repo_connections.c.project_id).where(
                repo_connections.c.id == body.connection_id
            )
        )
        .mappings()
        .first()
    )
    if connection is None or connection["project_id"] != body.project_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="connection not found",
        )
    statement = (
        pg_insert(pull_request_reviews)
        .values(
            id=uuid4().hex,
            project_id=body.project_id,
            connection_id=body.connection_id,
            repo=body.repo,
            pr_number=body.pr_number,
            head_sha=body.head_sha,
            state=body.state,
            severity=body.severity,
            reviewed_functions=body.reviewed_functions,
            findings=body.findings,
            comment_url=body.comment_url,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_update(
            index_elements=[
                pull_request_reviews.c.connection_id,
                pull_request_reviews.c.pr_number,
                pull_request_reviews.c.head_sha,
            ],
            set_={
                "project_id": body.project_id,
                "state": body.state,
                "severity": body.severity,
                "reviewed_functions": body.reviewed_functions,
                "findings": body.findings,
                "comment_url": body.comment_url,
            },
        )
    )
    session.execute(statement)
    session.commit()
    return {"status": "ok"}


@router.get("/reviews")
def internal_get_review(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    connection_id: str = Query(...),
    pr_number: int = Query(...),
    project_id: str = Query(...),
) -> dict[str, Any]:
    row = (
        session.execute(
            select(pull_request_reviews)
            .where(
                pull_request_reviews.c.project_id == project_id,
                pull_request_reviews.c.connection_id == connection_id,
                pull_request_reviews.c.pr_number == pr_number,
            )
            .order_by(pull_request_reviews.c.created_at.desc())
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)


@router.get("/snapshots/latest")
def internal_latest_snapshot(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    project_id: str = Query(...),
) -> dict[str, Any]:
    row = (
        session.execute(
            select(snapshots)
            .where(snapshots.c.project_id == project_id)
            .order_by(snapshots.c.merged_at.desc())
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)


@router.get("/snapshots/{commit_sha}")
def internal_get_snapshot(
    commit_sha: str,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    project_id: str = Query(...),
) -> dict[str, Any]:
    row = (
        session.execute(
            select(snapshots).where(
                snapshots.c.project_id == project_id,
                snapshots.c.commit_sha == commit_sha,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)

