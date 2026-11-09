from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_admin, require_service_or_admin
from ..db import get_session
from ..models import journal_entries

router = APIRouter(prefix="/journal", tags=["journal"])


class JournalIn(BaseModel):
    journal_id: str | None = None
    kind: str
    repo: str | None = None
    author: str | None = None
    created_at: datetime | None = None
    pr_number: int | None = None
    files: list[str] = Field(default_factory=list)
    route_keys: list[str] = Field(default_factory=list)
    body: str | None = None
    source: str | None = None
    trust_level: str = "T1"


class JournalOut(BaseModel):
    id: str


@router.post("", response_model=JournalOut)
def create_journal_entry(
    body: JournalIn,
    session: Annotated[Session, Depends(get_session)],
    _writer: Annotated[str, Depends(require_service_or_admin)],
) -> JournalOut:
    entry_id = body.journal_id or str(uuid4())
    created_at = body.created_at or datetime.now(timezone.utc)
    statement = (
        pg_insert(journal_entries)
        .values(
            id=entry_id,
            kind=body.kind,
            repo=body.repo,
            author=body.author,
            created_at=created_at,
            pr_number=body.pr_number,
            files=body.files,
            route_keys=body.route_keys,
            body=body.body,
            source=body.source,
            trust_level=body.trust_level,
        )
        .on_conflict_do_nothing(index_elements=[journal_entries.c.id])
    )
    session.execute(statement)
    session.commit()
    return JournalOut(id=entry_id)


@router.get("")
def list_journal_entries(
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> list[dict[str, Any]]:
    statement = (
        select(journal_entries)
        .order_by(journal_entries.c.created_at.desc())
        .limit(100)
    )
    rows = session.execute(statement).mappings().all()
    return [dict(row) for row in rows]
