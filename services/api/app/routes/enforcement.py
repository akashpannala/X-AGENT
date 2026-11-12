from datetime import datetime, timedelta, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_admin, require_service
from ..config import Settings, get_settings
from ..db import get_session
from ..models import allowlist, bans

router = APIRouter(prefix="/enforcement", tags=["enforcement"])
internal_router = APIRouter(prefix="/internal", tags=["internal"])


class AllowlistIn(BaseModel):
    ip: str
    note: str | None = None


class ManualBanIn(BaseModel):
    ip: str
    reason: str | None = None
    duration_minutes: int = 15


class EnforcementIn(BaseModel):
    ip: str
    score: float
    predicted_class: str = "unknown"
    alert_id: str | None = None


def is_allowlisted(session: Session, ip: str) -> bool:
    row = (
        session.execute(select(allowlist.c.ip).where(allowlist.c.ip == ip))
        .mappings()
        .first()
    )
    return row is not None


def active_ban(session: Session, ip: str, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or datetime.now(timezone.utc)
    row = (
        session.execute(
            select(bans)
            .where(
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


@router.get("/allowlist")
def list_allowlist(
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in session.execute(select(allowlist).order_by(allowlist.c.ip)).mappings().all()
    ]


@router.post("/allowlist")
def add_allowlist(
    body: AllowlistIn,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    statement = (
        pg_insert(allowlist)
        .values(ip=body.ip, note=body.note)
        .on_conflict_do_update(index_elements=[allowlist.c.ip], set_={"note": body.note})
    )
    session.execute(statement)
    session.commit()
    return {"ip": body.ip, "status": "allowlisted"}


@router.delete("/allowlist/{ip}")
def remove_allowlist(
    ip: str,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    session.execute(delete(allowlist).where(allowlist.c.ip == ip))
    session.commit()
    return {"ip": ip, "status": "removed"}


@router.get("/bans")
def list_bans(
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in session.execute(
            select(bans).order_by(bans.c.created_at.desc()).limit(100)
        )
        .mappings()
        .all()
    ]


@router.post("/bans")
def manual_ban(
    body: ManualBanIn,
    session: Annotated[Session, Depends(get_session)],
    admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    ban_id = uuid4().hex
    session.execute(
        pg_insert(bans).values(
            id=ban_id,
            ip=body.ip,
            source="manual",
            reason=body.reason,
            alert_id=None,
            created_by=admin,
            created_at=now,
            expires_at=now + timedelta(minutes=max(1, body.duration_minutes)),
            revoked_at=None,
        )
    )
    session.commit()
    return {"id": ban_id, "ip": body.ip, "status": "banned"}


@router.post("/bans/{ban_id}/revoke")
def revoke_ban(
    ban_id: str,
    session: Annotated[Session, Depends(get_session)],
    admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    row = (
        session.execute(select(bans.c.id).where(bans.c.id == ban_id)).first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ban not found")
    session.execute(
        bans.update().where(bans.c.id == ban_id).values(revoked_at=now)
    )
    session.commit()
    return {"id": ban_id, "status": "revoked"}


@internal_router.get("/enforcement/{ip}")
def check_enforcement(
    ip: str,
    session: Annotated[Session, Depends(get_session)],
    _service: Annotated[str, Depends(require_service)],
) -> dict[str, Any]:
    banned = active_ban(session, ip)
    return {
        "ip": ip,
        "allowlisted": is_allowlisted(session, ip),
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
    allowed = is_allowlisted(session, body.ip)
    existing = active_ban(session, body.ip)
    if existing is not None:
        return {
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
        ban_id = uuid4().hex
        expires_at = now + timedelta(minutes=15)
        session.execute(
            pg_insert(bans).values(
                id=ban_id,
                ip=body.ip,
                source="auto",
                reason=f"detector score {body.score:.4f} >= {settings.auto_ban_threshold}",
                alert_id=body.alert_id,
                created_by="detector",
                created_at=now,
                expires_at=expires_at,
                revoked_at=None,
            )
        )
        session.commit()
        auto_banned = True
        ban = {
            "id": ban_id,
            "ip": body.ip,
            "source": "auto",
            "expires_at": expires_at,
        }
    return {
        "ip": body.ip,
        "allowlisted": allowed,
        "banned": ban is not None,
        "auto_banned": auto_banned,
        "ban": ban,
    }
