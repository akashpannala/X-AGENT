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
from ..models import agent_runs, alerts, reports
from ..scoping import owned_project

router = APIRouter(prefix="/reports", tags=["reports"])
internal_router = APIRouter(prefix="/internal", tags=["internal"])


class ReportIn(BaseModel):
    project_id: str
    report_id: str | None = None
    alert_id: str
    hypothesis: str | None = None
    severity: str | None = None
    severity_inputs: dict[str, Any] = Field(default_factory=dict)
    suggested_fix: str | None = None
    evidence: list[Any] = Field(default_factory=list)
    memory_citations: list[Any] = Field(default_factory=list)
    complete: bool = True


class AgentRunIn(BaseModel):
    project_id: str
    run_id: str | None = None
    alert_id: str
    agent: str
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    model: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


def _require_alert_in_project(
    session: Session, project_id: str, alert_id: str
) -> None:
    row = (
        session.execute(
            select(alerts.c.id).where(
                alerts.c.id == alert_id,
                alerts.c.project_id == project_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="alert not found",
        )


@router.get("")
def list_reports(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    statement = (
        select(reports)
        .where(reports.c.project_id == project_id)
        .order_by(reports.c.created_at.desc())
        .limit(100)
    )
    return [dict(row) for row in session.execute(statement).mappings().all()]


@router.get("/{report_id}")
def get_report(
    report_id: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    owned_project(session, project_id, user_id)
    row = (
        session.execute(
            select(reports).where(
                reports.c.id == report_id,
                reports.c.project_id == project_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="report not found"
        )
    return dict(row)


@router.post("/{report_id}/acknowledge")
def acknowledge_report(
    report_id: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    owned_project(session, project_id, user_id)
    row = (
        session.execute(
            select(reports.c.id).where(
                reports.c.id == report_id,
                reports.c.project_id == project_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="report not found"
        )
    now = datetime.now(timezone.utc)
    session.execute(
        reports.update()
        .where(
            reports.c.id == report_id,
            reports.c.project_id == project_id,
        )
        .values(acknowledged_by=user_id, acknowledged_at=now)
    )
    session.commit()
    return {
        "id": report_id,
        "project_id": project_id,
        "acknowledged_by": user_id,
        "acknowledged_at": now,
    }


@internal_router.post("/reports")
def create_report(
    body: ReportIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    _require_alert_in_project(session, body.project_id, body.alert_id)
    report_id = body.report_id or uuid4().hex
    statement = (
        pg_insert(reports)
        .values(
            id=report_id,
            project_id=body.project_id,
            alert_id=body.alert_id,
            hypothesis=body.hypothesis,
            severity=body.severity,
            severity_inputs=body.severity_inputs,
            suggested_fix=body.suggested_fix,
            evidence=body.evidence,
            memory_citations=body.memory_citations,
            complete=body.complete,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(
            index_elements=[reports.c.project_id, reports.c.alert_id]
        )
    )
    session.execute(statement)
    session.commit()
    return {"id": report_id}


@internal_router.post("/agent-runs")
def create_agent_run(
    body: AgentRunIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, str]:
    _require_alert_in_project(session, body.project_id, body.alert_id)
    run_id = body.run_id or uuid4().hex
    now = datetime.now(timezone.utc)
    statement = (
        pg_insert(agent_runs)
        .values(
            id=run_id,
            project_id=body.project_id,
            alert_id=body.alert_id,
            agent=body.agent,
            input=body.input,
            output=body.output,
            model=body.model,
            started_at=body.started_at or now,
            finished_at=body.finished_at,
        )
        .on_conflict_do_nothing(index_elements=[agent_runs.c.id])
    )
    session.execute(statement)
    session.commit()
    return {"id": run_id}


@internal_router.get("/reports")
def internal_reports(
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    project_id: str | None = None,
) -> list[dict[str, Any]]:
    statement = select(reports)
    if project_id:
        statement = statement.where(reports.c.project_id == project_id)
    statement = statement.order_by(reports.c.created_at.desc()).limit(100)
    return [dict(row) for row in session.execute(statement).mappings().all()]
