from __future__ import annotations

import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..config import Settings, get_settings
from ..crypto import decrypt_token, encrypt_token, token_hint
from ..db import get_session
from ..models import repo_connections

router = APIRouter(prefix="/connections", tags=["connections"])

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def normalize_repo(value: str) -> str:
    """Accept an owner/repo string or a github.com URL."""

    value = value.strip()
    if value.startswith("http://") or value.startswith("https://"):
        value = value.split("github.com/", 1)[-1]
    value = value.strip("/")
    if value.endswith(".git"):
        value = value[:-4]
    if not _REPO_RE.match(value):
        raise ValueError("repo must look like owner/name or a GitHub URL")
    return value


def verify_github(repo: str, token: str, timeout: float = 15.0) -> str | None:
    """Return an error message, or None when the repo is reachable."""

    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout):
            return None
    except urllib.error.HTTPError as exc:
        return f"GitHub returned {exc.code}"
    except urllib.error.URLError as exc:
        return f"connection failed: {exc.reason}"


class ConnectionIn(BaseModel):
    repo: str
    token: str
    provider: str = "github_rest"
    poll_interval_seconds: int | None = None


class ConnectionOut(BaseModel):
    id: str
    repo: str
    provider: str
    token_hint: str


class ConnectionUpdate(BaseModel):
    enabled: bool | None = None
    poll_interval_seconds: int | None = None


@router.post("", response_model=ConnectionOut)
def create_connection(
    body: ConnectionIn,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    _admin: Annotated[str, Depends(require_admin)],
) -> ConnectionOut:
    try:
        repo = normalize_repo(body.repo)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    ciphertext = encrypt_token(body.token, settings)
    hint = token_hint(body.token)

    existing = session.execute(
        select(repo_connections).where(repo_connections.c.repo == repo)
    ).mappings().first()
    if existing is not None:
        values: dict[str, Any] = {
            "token_ciphertext": ciphertext,
            "token_hint": hint,
            "provider": body.provider,
            "enabled": True,
        }
        if body.poll_interval_seconds is not None:
            values["poll_interval_seconds"] = body.poll_interval_seconds
        session.execute(
            repo_connections.update()
            .where(repo_connections.c.id == existing["id"])
            .values(**values)
        )
        session.commit()
        return ConnectionOut(
            id=existing["id"], repo=repo, provider=body.provider, token_hint=hint
        )

    connection_id = uuid4().hex
    session.execute(
        pg_insert(repo_connections)
        .values(
            id=connection_id,
            provider=body.provider,
            repo=repo,
            token_ciphertext=ciphertext,
            token_hint=hint,
            enabled=True,
            poll_interval_seconds=(
                body.poll_interval_seconds
                if body.poll_interval_seconds is not None
                else 1800
            ),
            last_error=None,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(index_elements=[repo_connections.c.id])
    )
    session.commit()
    return ConnectionOut(
        id=connection_id, repo=repo, provider=body.provider, token_hint=hint
    )


@router.get("")
def list_connections(
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(repo_connections).order_by(repo_connections.c.created_at.desc())
        )
        .mappings()
        .all()
    )
    return [
        {key: value for key, value in dict(row).items() if key != "token_ciphertext"}
        for row in rows
    ]


@router.patch("/{connection_id}")
def update_connection(
    connection_id: str,
    body: ConnectionUpdate,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    values: dict[str, Any] = {}
    if body.enabled is not None:
        values["enabled"] = body.enabled
    if body.poll_interval_seconds is not None:
        values["poll_interval_seconds"] = body.poll_interval_seconds
    if values:
        session.execute(
            repo_connections.update()
            .where(repo_connections.c.id == connection_id)
            .values(**values)
        )
        session.commit()
    return {"id": connection_id, "status": "updated"}


@router.delete("/{connection_id}")
def delete_connection(
    connection_id: str,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    session.execute(
        delete(repo_connections).where(repo_connections.c.id == connection_id)
    )
    session.commit()
    return {"id": connection_id, "status": "deleted"}


@router.post("/{connection_id}/check")
def check_connection(
    connection_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    _admin: Annotated[str, Depends(require_admin)],
) -> dict[str, Any]:
    row = (
        session.execute(
            select(repo_connections).where(repo_connections.c.id == connection_id)
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    error = verify_github(row["repo"], decrypt_token(row["token_ciphertext"], settings))
    session.execute(
        repo_connections.update()
        .where(repo_connections.c.id == connection_id)
        .values(last_error=error)
    )
    session.commit()
    return {"id": connection_id, "ok": error is None, "error": error}
