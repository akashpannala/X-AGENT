from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service, require_user
from ..config import Settings, get_settings
from ..db import get_session
from ..models import allowlist, bans, projects
from ..scoping import owned_project

router = APIRouter(prefix="/enforcement", tags=["enforcement"])
internal_router = APIRouter(prefix="/internal", tags=["internal"])


class AllowlistIn(BaseModel):
    project_id: str
    ip: str
    note: str | None = None


class ManualBanIn(BaseModel):
    project_id: str
    ip: str
    reason: str | None = None
    duration_minutes: int = Field(default=15, ge=1, le=10080)


class EnforcementIn(BaseModel):
    project_id: str
    ip: str
    score: float
    predicted_class: str = "unknown"
    alert_id: str | None = None


class BanSyncUpdate(BaseModel):
    ban_id: str
    sync_state: Literal["pending", "applied", "failed", "removed"]
    vercel_rule_id: str | None = None
    sync_error: str | None = None


class BanSyncIn(BaseModel):
    project_id: str
    updates: list[BanSyncUpdate] = Field(default_factory=list, max_length=1000)


def _ban_advisory_lock(session: Session, project_id: str, ip: str) -> None:
    """Transaction-scoped advisory lock for a (project, ip) pair.

    Prevents concurrent auto-ban and manual-ban requests from both inserting
    a ban for the same IP. The lock is released automatically when the
    transaction commits or rolls back.
    """
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:pid), hashtext(:ip))"),
        {"pid": project_id, "ip": ip},
    )


def is_allowlisted(session: Session, project_id: str, ip: str) -> bool:
    row = (
        session.execute(
            select(allowlist.c.ip).where(
                allowlist.c.project_id == project_id,
                allowlist.c.ip == ip,
            )
        )
        .mappings()
        .first()
    )
    return row is not None


def _expire_stale_bans(
    session: Session, project_id: str, ip: str, now: datetime
) -> None:
    session.execute(
        bans.update()
        .where(
            bans.c.project_id == project_id,
            bans.c.ip == ip,
            bans.c.revoked_at.is_(None),
            bans.c.expires_at <= now,
        )
        .values(revoked_at=now, sync_state="pending")
    )


def expire_stale_bans(
    session: Session, now: datetime | None = None
) -> int:
    now = now or datetime.now(timezone.utc)
    result = session.execute(
        bans.update()
        .where(
            bans.c.revoked_at.is_(None),
            bans.c.expires_at <= now,
        )
        .values(revoked_at=now, sync_state="pending")
    )
    session.commit()
    return max(int(result.rowcount or 0), 0)


def active_ban(
    session: Session,
    project_id: str,
    ip: str,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    now = now or datetime.now(timezone.utc)
    row = (
        session.execute(
            select(bans)
            .where(
                bans.c.project_id == project_id,
                bans.c.ip == ip,
                bans.c.revoked_at.is_(None),
                bans.c.expires_at > now,
            )
            .order_by(bans.c.created_at.desc())
        )
        .mappings()
        .first()
    )
    return dict(row) if row is not None else None


def should_auto_ban(score: float, predicted_class: str, allowlisted: bool, settings: Settings) -> bool:
    if allowlisted:
        return False
    if predicted_class.lower() in {"unknown", "unknown_anomaly", "benign"}:
        return False
    return score >= settings.auto_ban_threshold


def _project_exists(session: Session, project_id: str) -> None:
    row = (
        session.execute(
            select(projects.c.id).where(projects.c.id == project_id)
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="project not found"
        )


@router.get("/allowlist")
def list_allowlist(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    return [
        dict(row)
        for row in session.execute(
            select(allowlist)
            .where(allowlist.c.project_id == project_id)
            .order_by(allowlist.c.ip)
        )
        .mappings()
        .all()
    ]


@router.post("/allowlist")
def add_allowlist(
    body: AllowlistIn,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, str]:
    owned_project(session, body.project_id, user_id)
    statement = (
        pg_insert(allowlist)
        .values(project_id=body.project_id, ip=body.ip, note=body.note)
        .on_conflict_do_update(
            index_elements=[allowlist.c.project_id, allowlist.c.ip],
            set_={"note": body.note},
        )
    )
    session.execute(statement)
    session.commit()
    return {"project_id": body.project_id, "ip": body.ip, "status": "allowlisted"}


@router.delete("/allowlist/{ip}")
def remove_allowlist(
    ip: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, str]:
    owned_project(session, project_id, user_id)
    session.execute(
        delete(allowlist).where(
            allowlist.c.project_id == project_id,
            allowlist.c.ip == ip,
        )
    )
    session.commit()
    return {"project_id": project_id, "ip": ip, "status": "removed"}


@router.get("/bans")
def list_bans(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    return [
        dict(row)
        for row in session.execute(
            select(bans)
            .where(
                bans.c.project_id == project_id,
                bans.c.sync_state != "removed",
            )
            .order_by(bans.c.created_at.desc(), bans.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .mappings()
        .all()
    ]


@router.post("/bans")
def manual_ban(
    body: ManualBanIn,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    owned_project(session, body.project_id, user_id)
    _ban_advisory_lock(session, body.project_id, body.ip)
    existing = active_ban(session, body.project_id, body.ip)
    if existing is not None:
        return {
            "id": existing["id"],
            "project_id": body.project_id,
            "ip": body.ip,
            "status": "banned",
            "expires_at": existing["expires_at"],
        }
    now = datetime.now(timezone.utc)
    _expire_stale_bans(session, body.project_id, body.ip, now)
    ban_id = uuid4().hex
    expires_at = now + timedelta(minutes=body.duration_minutes)
    session.execute(
        pg_insert(bans).values(
            id=ban_id,
            project_id=body.project_id,
            ip=body.ip,
            source="manual",
            reason=body.reason,
            alert_id=None,
            created_by=user_id,
            created_at=now,
            expires_at=expires_at,
            revoked_at=None,
            sync_state="pending",
        )
    )
    session.commit()
    return {
        "id": ban_id,
        "project_id": body.project_id,
        "ip": body.ip,
        "status": "banned",
        "expires_at": expires_at,
    }


@router.post("/bans/{ban_id}/revoke")
def revoke_ban(
    ban_id: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, str]:
    owned_project(session, project_id, user_id)
    row = (
        session.execute(
            select(bans.c.id).where(
                bans.c.id == ban_id,
                bans.c.project_id == project_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="ban not found"
        )
    session.execute(
        bans.update()
        .where(
            bans.c.id == ban_id,
            bans.c.project_id == project_id,
        )
        .values(revoked_at=datetime.now(timezone.utc), sync_state="pending")
    )
    session.commit()
    return {
        "id": ban_id,
        "project_id": project_id,
        "status": "revoked",
    }


@internal_router.get("/enforcement/bans")
def internal_bans(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    _project_exists(session, project_id)
    return [
        dict(row)
        for row in session.execute(
            select(bans)
            .where(
                bans.c.project_id == project_id,
                bans.c.sync_state != "removed",
            )
            .order_by(bans.c.created_at, bans.c.id)
            .limit(limit)
            .offset(offset)
        )
        .mappings()
        .all()
    ]


@internal_router.post("/enforcement/bans/sync")
def sync_bans(
    body: BanSyncIn,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, int]:
    _project_exists(session, body.project_id)
    now = datetime.now(timezone.utc)
    if not body.updates:
        return {"updated": 0}
    params = [
        {
            "ban_id": u.ban_id,
            "project_id": body.project_id,
            "sync_state": u.sync_state,
            "sync_error": u.sync_error,
            "vercel_rule_id": u.vercel_rule_id,
            "sync_attempted_at": now,
            "synced_at": now if u.sync_state in {"applied", "removed"} else None,
        }
        for u in body.updates
    ]
    session.execute(
        bans.update()
        .where(bans.c.id == bindparam("ban_id"))
        .where(bans.c.project_id == bindparam("project_id"))
        .values(
            sync_state=bindparam("sync_state"),
            sync_error=bindparam("sync_error"),
            vercel_rule_id=bindparam("vercel_rule_id"),
            sync_attempted_at=bindparam("sync_attempted_at"),
            synced_at=bindparam("synced_at"),
        ),
        params,
    )
    session.commit()
    return {"updated": len(params)}


@internal_router.get("/enforcement/{ip}")
def check_enforcement(
    ip: str,
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, Any]:
    banned = active_ban(session, project_id, ip)
    return {
        "project_id": project_id,
        "ip": ip,
        "allowlisted": is_allowlisted(session, project_id, ip),
        "banned": banned is not None,
        "ban": banned,
    }


@internal_router.post("/enforcement/decision")
def enforcement_decision(
    body: EnforcementIn,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, Any]:
    _project_exists(session, body.project_id)
    _ban_advisory_lock(session, body.project_id, body.ip)
    allowed = is_allowlisted(session, body.project_id, body.ip)
    existing = active_ban(session, body.project_id, body.ip)
    if existing is not None:
        return {
            "project_id": body.project_id,
            "ip": body.ip,
            "allowlisted": allowed,
            "banned": True,
            "auto_banned": False,
            "ban": existing,
        }
    auto_banned = False
    ban = None
    if should_auto_ban(body.score, body.predicted_class, allowed, settings):
        now = datetime.now(timezone.utc)
        _expire_stale_bans(session, body.project_id, body.ip, now)
        ban_id = uuid4().hex
        expires_at = now + timedelta(minutes=15)
        session.execute(
            pg_insert(bans).values(
                id=ban_id,
                project_id=body.project_id,
                ip=body.ip,
                source="auto",
                reason=f"detector score {body.score:.4f} >= {settings.auto_ban_threshold}",
                alert_id=body.alert_id,
                created_by="detector",
                created_at=now,
                expires_at=expires_at,
                revoked_at=None,
                sync_state="pending",
            )
        )
        session.commit()
        auto_banned = True
        ban = {
            "id": ban_id,
            "project_id": body.project_id,
            "ip": body.ip,
            "source": "auto",
            "expires_at": expires_at,
        }
    return {
        "project_id": body.project_id,
        "ip": body.ip,
        "allowlisted": allowed,
        "banned": ban is not None,
        "auto_banned": auto_banned,
        "ban": ban,
    }
