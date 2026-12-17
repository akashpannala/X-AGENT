from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any
from urllib.parse import quote, urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..auth import require_user
from ..config import Settings, get_settings
from ..crypto import encrypt_token, token_hint
from ..db import get_session
from ..github_app import (
    GitHubAppError,
    issue_github_state,
    mint_installation_token,
)
from ..models import projects, repo_connections
from ..scoping import owned_project
from .connections import normalize_repo, verify_github

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=128)
    site_url: str | None = None
    vercel_project_id: str | None = None
    vercel_team_id: str | None = None


class ProjectCreate(ProjectBase):
    repo: str = Field(min_length=1, max_length=256)
    vercel_token: str | None = None


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128)
    repo: str | None = None
    site_url: str | None = None
    vercel_project_id: str | None = None
    vercel_team_id: str | None = None
    vercel_token: str | None = None


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_site_url(value: str | None) -> str | None:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="site_url must be an http(s) URL",
        )
    return cleaned


def _normalize_repo_or_422(value: str) -> str:
    try:
        return normalize_repo(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


def _validate_vercel_pair(
    project_id: str | None, team_id: str | None, token: str | None
) -> None:
    if token and not project_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="vercel_project_id is required with vercel_token",
        )
    if project_id and not token:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="vercel_token is required with vercel_project_id",
        )
    if team_id and not project_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="vercel_project_id is required with vercel_team_id",
        )


def _project_view(
    project: dict[str, Any], connection: dict[str, Any] | None
) -> dict[str, Any]:
    has_vercel_token = bool(project.get("vercel_token_ciphertext"))
    has_vercel_project = bool(project.get("vercel_project_id"))
    return {
        "id": project["id"],
        "name": project["name"],
        "repo": connection["repo"] if connection else None,
        "github_installed": bool(connection and connection.get("installation_id")),
        "github_connected": bool(
            connection
            and connection.get("enabled")
            and connection.get("installation_id")
        ),
        "github_error": connection.get("last_error") if connection else None,
        "site_url": project.get("site_url"),
        "vercel_project_id": project.get("vercel_project_id"),
        "vercel_team_id": project.get("vercel_team_id"),
        "vercel_token_hint": project.get("vercel_token_hint"),
        "telemetry_configured": has_vercel_token and has_vercel_project,
        "log_retention_days": project.get("log_retention_days") or 7,
        "telemetry_last_pulled_at": project.get("telemetry_last_pulled_at"),
        "telemetry_last_error": project.get("telemetry_last_error"),
        "created_at": project.get("created_at"),
        "updated_at": project.get("updated_at"),
    }


def _owned_project(session: Session, project_id: str, owner_id: str) -> dict[str, Any]:
    return owned_project(session, project_id, owner_id)


def _project_connection(session: Session, project_id: str) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(repo_connections).where(
                repo_connections.c.project_id == project_id
            )
        )
        .mappings()
        .first()
    )
    return dict(row) if row is not None else None


@router.get("")
def list_projects(
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> list[dict[str, Any]]:
    project_rows = [
        dict(row)
        for row in session.execute(
            select(projects)
            .where(projects.c.owner_id == user_id)
            .order_by(projects.c.created_at.desc())
        )
        .mappings()
        .all()
    ]
    if not project_rows:
        return []
    project_ids = [row["id"] for row in project_rows]
    connection_rows = [
        dict(row)
        for row in session.execute(
            select(repo_connections).where(
                repo_connections.c.project_id.in_(project_ids)
            )
        )
        .mappings()
        .all()
    ]
    connections = {row["project_id"]: row for row in connection_rows}
    return [
        _project_view(row, connections.get(row["id"])) for row in project_rows
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    name = _clean(body.name)
    if name is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="name is required",
        )
    repo = _normalize_repo_or_422(body.repo)
    site_url = _normalize_site_url(body.site_url)
    vercel_project_id = _clean(body.vercel_project_id)
    vercel_team_id = _clean(body.vercel_team_id)
    vercel_token = _clean(body.vercel_token)
    _validate_vercel_pair(vercel_project_id, vercel_team_id, vercel_token)

    now = datetime.now(timezone.utc)
    project_id = uuid4().hex
    project_values: dict[str, Any] = {
        "id": project_id,
        "owner_id": user_id,
        "name": name,
        "site_url": site_url,
        "vercel_project_id": vercel_project_id,
        "vercel_team_id": vercel_team_id,
        "vercel_token_ciphertext": (
            encrypt_token(vercel_token, settings) if vercel_token else None
        ),
        "vercel_token_hint": token_hint(vercel_token) if vercel_token else None,
        "log_retention_days": 7,
        "telemetry_last_pulled_at": None,
        "telemetry_last_error": None,
        "created_at": now,
        "updated_at": now,
    }
    session.execute(pg_insert(projects).values(**project_values))

    connection_values: dict[str, Any] = {
        "id": uuid4().hex,
        "project_id": project_id,
        "provider": "github_app",
        "repo": repo,
        "installation_id": None,
        "github_repo_id": None,
        "enabled": False,
        "poll_interval_seconds": 1800,
        "last_polled_at": None,
        "last_error": "GitHub App not installed",
        "created_at": now,
    }
    session.execute(pg_insert(repo_connections).values(**connection_values))
    session.commit()
    return _project_view(project_values, connection_values)


@router.post("/{project_id}/github/install")
def start_github_install(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, str]:
    _owned_project(session, project_id, user_id)
    connection = _project_connection(session, project_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="repository connection not found",
        )
    if (
        not settings.github_app_id
        or not settings.github_app_private_key_path
        or not settings.github_app_slug
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App is not configured",
        )
    state = issue_github_state(
        settings, project_id, user_id, str(connection["repo"])
    )
    url = (
        f"https://github.com/apps/{settings.github_app_slug}/installations/new"
        f"?state={quote(state)}"
    )
    return {"url": url}


@router.post("/{project_id}/github/disconnect")
def disconnect_github(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    project = _owned_project(session, project_id, user_id)
    connection = _project_connection(session, project_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="repository connection not found",
        )
    connection_values: dict[str, Any] = {
        "provider": "github_app",
        "installation_id": None,
        "github_repo_id": None,
        "enabled": False,
        "last_error": "GitHub App disconnected",
    }
    session.execute(
        repo_connections.update()
        .where(
            repo_connections.c.id == connection["id"],
            repo_connections.c.project_id == project_id,
        )
        .values(**connection_values)
    )
    session.commit()
    return _project_view(project, {**connection, **connection_values})


@router.get("/{project_id}")
def get_project(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    project = _owned_project(session, project_id, user_id)
    connection = _project_connection(session, project_id)
    return _project_view(project, connection)


@router.post("/{project_id}/check-repo")
def check_project_repo(
    project_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    _owned_project(session, project_id, user_id)
    connection = _project_connection(session, project_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="repository connection not found",
        )
    try:
        if not connection.get("installation_id") or not connection.get("enabled"):
            raise GitHubAppError("GitHub App is not connected")
        token, _expires_at = mint_installation_token(
            settings, int(connection["installation_id"])
        )
        error = verify_github(connection["repo"], token)
    except GitHubAppError as exc:
        error = str(exc)
    session.execute(
        repo_connections.update()
        .where(
            repo_connections.c.id == connection["id"],
            repo_connections.c.project_id == project_id,
        )
        .values(last_error=error)
    )
    session.commit()
    return {
        "id": connection["id"],
        "project_id": project_id,
        "ok": error is None,
        "error": error,
    }


@router.patch("/{project_id}")
def update_project(
    project_id: str,
    body: ProjectUpdate,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    project = _owned_project(session, project_id, user_id)
    connection = _project_connection(session, project_id)
    updates = body.model_dump(exclude_unset=True)
    project_values: dict[str, Any] = {}
    connection_values: dict[str, Any] = {}

    if "name" in updates:
        name = _clean(updates["name"])
        if name is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="name is required",
            )
        project_values["name"] = name
    if "site_url" in updates:
        project_values["site_url"] = _normalize_site_url(updates["site_url"])

    vercel_project_id = project.get("vercel_project_id")
    vercel_team_id = project.get("vercel_team_id")
    vercel_ciphertext = project.get("vercel_token_ciphertext")
    vercel_hint = project.get("vercel_token_hint")

    if "vercel_project_id" in updates:
        vercel_project_id = _clean(updates["vercel_project_id"])
        project_values["vercel_project_id"] = vercel_project_id
    if "vercel_team_id" in updates:
        vercel_team_id = _clean(updates["vercel_team_id"])
        project_values["vercel_team_id"] = vercel_team_id
    new_vercel_token = _clean(updates.get("vercel_token"))
    if new_vercel_token:
        vercel_ciphertext = encrypt_token(new_vercel_token, settings)
        vercel_hint = token_hint(new_vercel_token)
        project_values["vercel_token_ciphertext"] = vercel_ciphertext
        project_values["vercel_token_hint"] = vercel_hint

    if vercel_project_id is None:
        if new_vercel_token:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="vercel_project_id is required with vercel_token",
            )
        if "vercel_project_id" in updates:
            vercel_team_id = None
            vercel_ciphertext = None
            vercel_hint = None
            project_values["vercel_team_id"] = None
            project_values["vercel_token_ciphertext"] = None
            project_values["vercel_token_hint"] = None
    elif not vercel_ciphertext:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="vercel_token is required with vercel_project_id",
        )
    if vercel_team_id and not vercel_project_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="vercel_project_id is required with vercel_team_id",
        )

    repo = connection.get("repo") if connection else None
    if "repo" in updates:
        cleaned_repo = _clean(updates["repo"])
        if cleaned_repo is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="repo cannot be empty",
            )
        new_repo = _normalize_repo_or_422(cleaned_repo)
        connection_values["repo"] = new_repo
        if new_repo != repo:
            repo = new_repo
            connection_values.update(
                {
                    "provider": "github_app",
                    "installation_id": None,
                    "github_repo_id": None,
                    "enabled": False,
                    "last_error": (
                        "Repository changed; reconnect with the GitHub App"
                    ),
                }
            )

    if connection is None:
        if repo is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="repo is required",
            )
        connection_values = {
            "id": uuid4().hex,
            "project_id": project_id,
            "provider": "github_app",
            "repo": repo,
            "installation_id": None,
            "github_repo_id": None,
            "enabled": False,
            "poll_interval_seconds": 1800,
            "last_polled_at": None,
            "last_error": "GitHub App not installed",
            "created_at": datetime.now(timezone.utc),
        }
        session.execute(pg_insert(repo_connections).values(**connection_values))
    elif connection_values:
        session.execute(
            repo_connections.update()
            .where(
                repo_connections.c.id == connection["id"],
                repo_connections.c.project_id == project_id,
            )
            .values(**connection_values)
        )

    if project_values or connection_values:
        project_values["updated_at"] = datetime.now(timezone.utc)
        session.execute(
            projects.update()
            .where(
                projects.c.id == project_id,
                projects.c.owner_id == user_id,
            )
            .values(**project_values)
        )
        session.commit()

    updated_project = {**project, **project_values}
    updated_connection: dict[str, Any] | None
    if connection is None and connection_values:
        updated_connection = dict(connection_values)
    elif connection is not None:
        updated_connection = {**connection, **connection_values}
    else:
        updated_connection = None
    return _project_view(updated_project, updated_connection)
