from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service
from ..config import Settings, get_settings
from ..db import get_session
from ..github_app import GitHubAppError, mint_installation_token
from ..models import (
    alerts,
    pull_request_reviews,
    repo_connections,
    reports,
    snapshots,
    webhook_events,
)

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


class ConnectionTokenIn(BaseModel):
    project_id: str


class InstallationStateIn(BaseModel):
    installation_id: int
    enabled: bool
    error: str | None = None
    clear_mapping: bool = False


class ConnectionDisableIn(BaseModel):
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


@router.get("/connections/due")
def internal_connections_due(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(repo_connections).where(
                text(
                    "enabled = true "
                    "AND (last_polled_at IS NULL "
                    "OR last_polled_at < now() - poll_interval_seconds * interval '1 second')"
                )
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.get("/connections/lookup")
def internal_lookup_connection(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    installation_id: int = Query(...),
    repository_id: int = Query(...),
) -> dict[str, Any]:
    row = (
        session.execute(
            select(repo_connections).where(
                repo_connections.c.installation_id == installation_id,
                repo_connections.c.github_repo_id == repository_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return dict(row)


@router.post("/connections/{connection_id}/github-token")
def internal_github_token(
    connection_id: str,
    body: ConnectionTokenIn,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    row = (
        session.execute(
            select(repo_connections).where(
                repo_connections.c.id == connection_id,
                repo_connections.c.project_id == body.project_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    if not row.get("enabled") or not row.get("installation_id"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="GitHub App connection is not active",
        )
    try:
        token, expires_at = mint_installation_token(
            settings, int(row["installation_id"])
        )
    except GitHubAppError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc
    return {"token": token, "expires_at": expires_at}


@router.post("/connections/installation-state")
def internal_installation_state(
    body: InstallationStateIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    values: dict[str, Any] = {
        "enabled": body.enabled,
        "last_error": body.error,
    }
    if body.clear_mapping:
        values["installation_id"] = None
        values["github_repo_id"] = None
    session.execute(
        repo_connections.update()
        .where(repo_connections.c.installation_id == body.installation_id)
        .values(**values)
    )
    session.commit()
    return {"status": "ok"}


@router.post("/connections/{connection_id}/disable")
def internal_disable_connection(
    connection_id: str,
    body: ConnectionDisableIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    session.execute(
        repo_connections.update()
        .where(
            repo_connections.c.id == connection_id,
            repo_connections.c.project_id == body.project_id,
        )
        .values(
            installation_id=None,
            github_repo_id=None,
            enabled=False,
            last_error=body.error or "Repository removed from GitHub App installation",
        )
    )
    session.commit()
    return {"status": "ok"}


@router.get("/alerts")
def internal_alerts(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    project_id: str | None = None,
    unreported: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    statement = select(alerts)
    if unreported:
        statement = statement.select_from(
            alerts.outerjoin(
                reports,
                and_(
                    reports.c.project_id == alerts.c.project_id,
                    reports.c.alert_id == alerts.c.id,
                ),
            )
        ).where(reports.c.id.is_(None))
    if project_id:
        statement = statement.where(alerts.c.project_id == project_id)
    rows = (
        session.execute(
            statement.order_by(alerts.c.ts.desc(), alerts.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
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


class WebhookEventIn(BaseModel):
    id: str
    kind: str
    installation_id: int | None = None
    repository_id: int | None = None
    payload: dict[str, Any]


class WebhookEventProcessedIn(BaseModel):
    processed: bool = True


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.get("/webhook-events")
def internal_webhook_events(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    processed: bool = Query(default=False),
    cursor_created_at: datetime | None = None,
    cursor_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    statement = select(webhook_events)
    if not processed:
        statement = statement.where(webhook_events.c.processed_at.is_(None))
    if cursor_created_at is not None and cursor_id:
        cursor = _utc(cursor_created_at)
        statement = statement.where(
            or_(
                webhook_events.c.created_at > cursor,
                and_(
                    webhook_events.c.created_at == cursor,
                    webhook_events.c.id > cursor_id,
                ),
            )
        )
    elif cursor_created_at is not None:
        statement = statement.where(
            webhook_events.c.created_at > _utc(cursor_created_at)
        )
    rows = (
        session.execute(
            statement.order_by(
                webhook_events.c.created_at.asc(),
                webhook_events.c.id.asc(),
            ).limit(limit)
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@router.post("/webhook-events")
def internal_create_webhook_event(
    body: WebhookEventIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    statement = (
        pg_insert(webhook_events)
        .values(
            id=body.id,
            kind=body.kind,
            installation_id=body.installation_id,
            repository_id=body.repository_id,
            payload=body.payload,
            processed_at=None,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(index_elements=[webhook_events.c.id])
    )
    session.execute(statement)
    session.commit()
    return {"id": body.id, "status": "queued"}


@router.post("/webhook-events/{event_id}/processed")
def internal_mark_webhook_event_processed(
    event_id: str,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    session.execute(
        webhook_events.update()
        .where(webhook_events.c.id == event_id)
        .values(processed_at=datetime.now(timezone.utc))
    )
    session.commit()
    return {"id": event_id, "status": "processed"}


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

