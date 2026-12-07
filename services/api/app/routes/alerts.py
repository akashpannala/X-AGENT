from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service, require_user
from ..db import get_session
from ..models import alerts, projects
from ..scoping import owned_project

router = APIRouter(prefix="/alerts", tags=["alerts"])


class AlertIn(BaseModel):
    project_id: str
    alert_id: str | None = None
    ts: datetime | None = None
    src_ip: str
    predicted_class: str
    confidence: float
    window: dict[str, Any] = Field(default_factory=dict)
    top_features: list[Any] = Field(default_factory=list)
    endpoints: list[Any] = Field(default_factory=list)
    app_version: str = ""
    model_versions: dict[str, Any] = Field(default_factory=dict)
    auto_banned: bool = False
    status: str = "alert_posted"


class AlertOut(BaseModel):
    alert_id: str
    status: str


@router.post("", response_model=AlertOut)
def create_alert(
    body: AlertIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> AlertOut:
    project = (
        session.execute(
            select(projects.c.id).where(projects.c.id == body.project_id)
        )
        .mappings()
        .first()
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="project not found"
        )
    alert_id = body.alert_id or str(uuid4())
    ts = body.ts or datetime.now(timezone.utc)
    statement = (
        pg_insert(alerts)
        .values(
            id=alert_id,
            project_id=body.project_id,
            ts=ts,
            src_ip=body.src_ip,
            predicted_class=body.predicted_class,
            confidence=body.confidence,
            window=body.window,
            top_features=body.top_features,
            endpoints=body.endpoints,
            app_version=body.app_version,
            model_versions=body.model_versions,
            auto_banned=body.auto_banned,
            status=body.status,
        )
        .on_conflict_do_nothing(index_elements=[alerts.c.id])
    )
    session.execute(statement)
    session.commit()
    return AlertOut(alert_id=alert_id, status=body.status)


@router.get("")
def list_alerts(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    statement = (
        select(alerts)
        .where(alerts.c.project_id == project_id)
        .order_by(alerts.c.ts.desc())
        .limit(100)
    )
    rows = session.execute(statement).mappings().all()
    return [dict(row) for row in rows]
