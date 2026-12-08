from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_service_or_user, require_user
from ..db import get_session
from ..memory import hash_embedding
from ..models import journal_entries, kb_chunks, snapshots
from ..scoping import owned_project

router = APIRouter(prefix="/memory", tags=["memory"])


class KBIn(BaseModel):
    project_id: str
    chunk_id: str | None = None
    source: str = "note"
    ref_id: str | None = None
    title: str | None = None
    text: str


class SearchIn(BaseModel):
    project_id: str
    query: str
    limit: int = Field(default=5, ge=1, le=5)


@router.post("/kb")
def add_kb_chunk(
    body: KBIn,
    session: Annotated[Session, Depends(get_session)],
    writer: Annotated[str, Depends(require_service_or_user)],
) -> dict[str, str]:
    if writer != "service":
        owned_project(session, body.project_id, writer)
    chunk_id = body.chunk_id or uuid4().hex
    statement = (
        pg_insert(kb_chunks)
        .values(
            id=chunk_id,
            project_id=body.project_id,
            source=body.source,
            ref_id=body.ref_id,
            title=body.title,
            text=body.text,
            embedding=hash_embedding(body.text),
        )
        .on_conflict_do_nothing(index_elements=[kb_chunks.c.id])
    )
    session.execute(statement)
    session.commit()
    return {"id": chunk_id}


@router.get("/kb")
def list_kb_chunks(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    owned_project(session, project_id, user_id)
    statement = (
        select(
            kb_chunks.c.id,
            kb_chunks.c.source,
            kb_chunks.c.ref_id,
            kb_chunks.c.title,
            kb_chunks.c.text,
        )
        .where(kb_chunks.c.project_id == project_id)
        .order_by(kb_chunks.c.id)
    )
    return [dict(row) for row in session.execute(statement).mappings().all()]


@router.post("/search")
def search_kb(
    body: SearchIn,
    session: Annotated[Session, Depends(get_session)],
    reader: Annotated[str, Depends(require_service_or_user)],
) -> dict[str, Any]:
    if reader != "service":
        owned_project(session, body.project_id, reader)
    embedding = hash_embedding(body.query)
    distance = kb_chunks.c.embedding.cosine_distance(embedding).label("distance")
    statement = (
        select(
            kb_chunks.c.id,
            kb_chunks.c.source,
            kb_chunks.c.ref_id,
            kb_chunks.c.title,
            kb_chunks.c.text,
            distance,
        )
        .where(kb_chunks.c.project_id == body.project_id)
        .order_by(distance)
        .limit(body.limit)
    )
    rows = [dict(row) for row in session.execute(statement).mappings().all()]
    return {
        "project_id": body.project_id,
        "query": body.query,
        "results": rows,
    }


@router.get("/context")
def memory_context(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    reader: Annotated[str, Depends(require_service_or_user)],
    commit_sha: str | None = None,
    method: str | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    if reader != "service":
        owned_project(session, project_id, reader)
    snapshot = None
    if commit_sha:
        snapshot = (
            session.execute(
                select(snapshots).where(
                    snapshots.c.project_id == project_id,
                    snapshots.c.commit_sha == commit_sha,
                )
            )
            .mappings()
            .first()
        )
        snapshot = dict(snapshot) if snapshot is not None else None

    journal_rows = (
        session.execute(
            select(journal_entries)
            .where(journal_entries.c.project_id == project_id)
            .order_by(journal_entries.c.created_at.desc())
            .limit(100)
        )
        .mappings()
        .all()
    )
    route_keys = [value.lower() for value in (method, path) if value]
    journal_matches: list[dict[str, Any]] = []
    for row in journal_rows:
        keys = [str(key).lower() for key in (row.get("route_keys") or [])]
        files = [str(item).lower() for item in (row.get("files") or [])]
        if not route_keys or any(key in keys or key in files for key in route_keys):
            journal_matches.append(dict(row))
        if len(journal_matches) >= 5:
            break

    query = " ".join(value for value in (method, path) if value) or "application context"
    embedding = hash_embedding(query)
    distance = kb_chunks.c.embedding.cosine_distance(embedding).label("distance")
    kb_rows = (
        session.execute(
            select(
                kb_chunks.c.id,
                kb_chunks.c.source,
                kb_chunks.c.ref_id,
                kb_chunks.c.title,
                kb_chunks.c.text,
                distance,
            )
            .where(kb_chunks.c.project_id == project_id)
            .order_by(distance)
            .limit(5)
        )
        .mappings()
        .all()
    )
    return {
        "project_id": project_id,
        "snapshot": snapshot,
        "journal": journal_matches,
        "notes": [dict(row) for row in kb_rows],
        "retrieved_at": datetime.now(timezone.utc),
    }
