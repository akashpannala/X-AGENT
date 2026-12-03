from datetime import datetime
from hashlib import sha256
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service, require_user
from ..db import get_session
from ..models import snapshot_diffs, snapshots
from ..scoping import owned_project

router = APIRouter(prefix="/snapshots", tags=["snapshots"])


class DiffIn(BaseModel):
    from_sha: str
    diff: dict[str, Any] = Field(default_factory=dict)


class SnapshotIn(BaseModel):
    project_id: str
    commit_sha: str
    repo: str | None = None
    merged_at: datetime | None = None
    pr_number: int | None = None
    author: str | None = None
    check_result: str | None = None
    override: bool = False
    data: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
    summary_trust: str | None = None
    diff: DiffIn | None = None


class SnapshotOut(BaseModel):
    id: str
    commit_sha: str


@router.post("", response_model=SnapshotOut)
def create_snapshot(
    body: SnapshotIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> SnapshotOut:
    snapshot_id = sha256(
        f"{body.project_id}:{body.commit_sha}".encode("utf-8")
    ).hexdigest()[:32]
    statement = (
        pg_insert(snapshots)
        .values(
            id=snapshot_id,
            project_id=body.project_id,
            commit_sha=body.commit_sha,
            repo=body.repo,
            merged_at=body.merged_at,
            pr_number=body.pr_number,
            author=body.author,
            check_result=body.check_result,
            override=body.override,
            data=body.data,
            summary=body.summary,
            summary_trust=body.summary_trust,
        )
        .on_conflict_do_nothing(
            index_elements=[snapshots.c.project_id, snapshots.c.commit_sha]
        )
    )
    session.execute(statement)
    if body.diff is not None:
        diff_statement = (
            pg_insert(snapshot_diffs)
            .values(
                project_id=body.project_id,
                from_sha=body.diff.from_sha,
                to_sha=body.commit_sha,
                diff=body.diff.diff,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    snapshot_diffs.c.project_id,
                    snapshot_diffs.c.from_sha,
                    snapshot_diffs.c.to_sha,
                ]
            )
        )
        session.execute(diff_statement)
    session.commit()
    return SnapshotOut(id=snapshot_id, commit_sha=body.commit_sha)


@router.get("")
def list_snapshots(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    statement = (
        select(snapshots)
        .where(snapshots.c.project_id == project_id)
        .order_by(snapshots.c.merged_at.desc())
        .limit(100)
    )
    rows = session.execute(statement).mappings().all()
    return [dict(row) for row in rows]


@router.get("/{commit_sha}")
def get_snapshot(
    commit_sha: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    owned_project(session, project_id, user_id)
    statement = select(snapshots).where(
        snapshots.c.project_id == project_id,
        snapshots.c.commit_sha == commit_sha,
    )
    row = session.execute(statement).mappings().first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="snapshot not found",
        )
    snapshot = dict(row)
    diff_statement = select(snapshot_diffs).where(
        snapshot_diffs.c.project_id == project_id,
        snapshot_diffs.c.to_sha == commit_sha,
    )
    diff_row = session.execute(diff_statement).mappings().first()
    snapshot["diff"] = dict(diff_row) if diff_row is not None else None
    return snapshot
