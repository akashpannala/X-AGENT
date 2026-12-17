from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_session
from ..github_app import (
    GitHubAppError,
    decode_github_state,
    get_repository,
    mint_installation_token,
)
from ..models import projects, repo_connections
from .connections import normalize_repo

router = APIRouter(prefix="/integrations/github", tags=["github-app"])


@router.get("/callback")
def github_callback(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    state: str | None = Query(default=None),
    installation_id: int | None = Query(default=None),
    setup_action: str | None = Query(default=None),
) -> RedirectResponse:
    if not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="missing GitHub App state",
        )
    if installation_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="missing GitHub App installation_id",
        )
    try:
        state_data = decode_github_state(settings, state)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    project_id = state_data["project_id"]
    project = (
        session.execute(
            select(projects).where(
                projects.c.id == project_id,
                projects.c.owner_id == state_data["user_id"],
            )
        )
        .mappings()
        .first()
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="project not found"
        )
    connection = (
        session.execute(
            select(repo_connections).where(
                repo_connections.c.project_id == project_id
            )
        )
        .mappings()
        .first()
    )
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="repository connection not found",
        )
    repo = str(connection["repo"])
    if repo.lower() != state_data["repo"].lower():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="project repository changed; restart GitHub App installation",
        )

    try:
        token, _expires_at = mint_installation_token(settings, installation_id)
        repository = get_repository(repo, token)
        full_name = normalize_repo(str(repository.get("full_name") or ""))
        repository_id = int(repository["id"])
    except (GitHubAppError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub App verification failed",
        ) from exc

    if full_name.lower() != repo.lower():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="GitHub App installation does not grant access to this repository",
        )

    duplicate = (
        session.execute(
            select(repo_connections.c.id).where(
                repo_connections.c.installation_id == installation_id,
                repo_connections.c.github_repo_id == repository_id,
                repo_connections.c.id != connection["id"],
            )
        )
        .mappings()
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="repository is already connected to another project",
        )

    session.execute(
        repo_connections.update()
        .where(
            repo_connections.c.id == connection["id"],
            repo_connections.c.project_id == project_id,
        )
        .values(
            provider="github_app",
            installation_id=installation_id,
            github_repo_id=repository_id,
            enabled=True,
            last_error=None,
        )
    )
    session.commit()

    query = urlencode({"project": project_id, "github": "connected"})
    target = f"{settings.dashboard_url.rstrip('/')}/?{query}"
    if setup_action == "request":
        target = f"{settings.dashboard_url.rstrip('/')}/?{urlencode({'project': project_id, 'github': 'pending'})}"
    return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
