from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service, require_user
from ..db import get_session
from ..models import projects, runtime_logs
from ..scoping import owned_project

router = APIRouter(prefix="/projects", tags=["observability"])
internal_router = APIRouter(prefix="/internal/telemetry", tags=["telemetry"])


class RuntimeLogIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ts: datetime
    src_ip: str | None = Field(default=None, max_length=64)
    method: str | None = Field(default=None, max_length=16)
    path: str | None = None
    query: str | None = None
    status: int | None = None
    size: int | None = None
    duration_ms: float | None = None
    user_agent: str | None = None
    session_id: str | None = Field(default=None, max_length=128)
    app_version: str | None = Field(default=None, max_length=128)
    source: str = Field(default="vercel", max_length=32)
    source_id: str | None = Field(default=None, max_length=128)
    raw: dict[str, Any] = Field(default_factory=dict)


class TelemetryEventsIn(BaseModel):
    events: list[RuntimeLogIn] = Field(default_factory=list, max_length=1000)


class TelemetryStatusIn(BaseModel):
    error: str | None = None


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _source_id(event: RuntimeLogIn, ts: datetime) -> str:
    if event.source_id:
        return event.source_id
    try:
        payload = json.dumps(event.raw, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="raw field is not JSON-serializable",
        ) from exc
    return sha256(f"{ts.isoformat()}:{payload}".encode("utf-8")).hexdigest()[:32]


@router.get("/{project_id}/runtime-logs")
def list_runtime_logs(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    now = datetime.now(timezone.utc)
    statement = select(runtime_logs).where(
        runtime_logs.c.project_id == project_id,
        runtime_logs.c.expires_at > now,
    )
    if since is not None:
        statement = statement.where(runtime_logs.c.ts >= _utc(since))
    if until is not None:
        statement = statement.where(runtime_logs.c.ts <= _utc(until))
    rows = (
        session.execute(
            statement.order_by(runtime_logs.c.ts.desc()).limit(limit)
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@internal_router.get("/projects")
def telemetry_projects(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(
                projects.c.id,
                projects.c.site_url,
                projects.c.vercel_project_id,
                projects.c.vercel_team_id,
                projects.c.vercel_token_ciphertext,
                projects.c.log_retention_days,
                projects.c.telemetry_last_pulled_at,
            )
            .where(
                projects.c.vercel_project_id.is_not(None),
                projects.c.vercel_token_ciphertext.is_not(None),
            )
            .order_by(projects.c.created_at)
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


@internal_router.post("/projects/{project_id}/events")
def ingest_runtime_events(
    project_id: str,
    body: TelemetryEventsIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, int]:
    project = (
        session.execute(
            select(
                projects.c.id,
                projects.c.log_retention_days,
            ).where(projects.c.id == project_id)
        )
        .mappings()
        .first()
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="project not found"
        )
    if not body.events:
        return {"accepted": 0}

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=int(project["log_retention_days"] or 7))
    values: list[dict[str, Any]] = []
    for event in body.events:
        ts = _utc(event.ts)
        values.append(
            {
                "id": uuid4().hex,
                "project_id": project_id,
                "ts": ts,
                "src_ip": event.src_ip or None,
                "method": event.method or None,
                "path": event.path,
                "query": event.query,
                "status": event.status,
                "size": event.size,
                "duration_ms": event.duration_ms,
                "user_agent": event.user_agent,
                "session_id": event.session_id or None,
                "app_version": event.app_version or None,
                "source": event.source or "vercel",
                "source_id": _source_id(event, ts),
                "raw": event.raw,
                "received_at": now,
                "expires_at": expires_at,
            }
        )
    statement = (
        pg_insert(runtime_logs)
        .values(values)
        .on_conflict_do_nothing(
            index_elements=[runtime_logs.c.project_id, runtime_logs.c.source_id]
        )
    )
    result = session.execute(statement)
    session.commit()
    return {"accepted": max(int(result.rowcount or 0), 0)}


@internal_router.post("/projects/{project_id}/status")
def update_telemetry_status(
    project_id: str,
    body: TelemetryStatusIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    session.execute(
        projects.update()
        .where(projects.c.id == project_id)
        .values(
            telemetry_last_pulled_at=datetime.now(timezone.utc),
            telemetry_last_error=body.error,
        )
    )
    session.commit()
    return {"status": "ok"}


@internal_router.get("/runtime-logs")
def internal_runtime_logs(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    since: datetime | None = None,
    cursor_ts: datetime | None = None,
    cursor_id: str | None = None,
    limit: int = Query(default=500, ge=1, le=500),
) -> list[dict[str, Any]]:
    statement = select(runtime_logs).where(
        runtime_logs.c.expires_at > datetime.now(timezone.utc)
    )
    if since is not None:
        statement = statement.where(runtime_logs.c.ts >= _utc(since))
    if cursor_ts is not None and cursor_id:
        cursor = _utc(cursor_ts)
        statement = statement.where(
            or_(
                runtime_logs.c.ts > cursor,
                and_(
                    runtime_logs.c.ts == cursor,
                    runtime_logs.c.id > cursor_id,
                ),
            )
        )
    elif cursor_ts is not None:
        statement = statement.where(runtime_logs.c.ts > _utc(cursor_ts))
    rows = (
        session.execute(
            statement.order_by(runtime_logs.c.ts.asc(), runtime_logs.c.id.asc()).limit(limit)
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


def purge_expired_logs(session: Session) -> dict[str, int]:
    """Delete all expired runtime log records."""
    result = session.execute(
        delete(runtime_logs).where(
            runtime_logs.c.expires_at <= datetime.now(timezone.utc)
        )
    )
    session.commit()
    return {"deleted": max(int(result.rowcount or 0), 0)}
