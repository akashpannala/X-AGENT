from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.config import get_settings
from app.crypto import decrypt_token
from app.github_app import decode_github_state
from test_api import (  # noqa: F401 - pytest fixtures imported for collection
    FakeSession,
    client,
    fake_session,
    login,
)

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


def user_headers(test_client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(test_client)}"}


def project_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": "project-1",
        "owner_id": "local-user",
        "name": "Demo shop",
        "site_url": "https://shop.example.com",
        "vercel_project_id": "prj_123",
        "vercel_team_id": "team_1",
        "vercel_token_ciphertext": "vercel-cipher",
        "vercel_token_hint": "…oken",
        "log_retention_days": 7,
        "telemetry_last_pulled_at": None,
        "telemetry_last_error": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    row.update(overrides)
    return row


def connection_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": "connection-1",
        "project_id": "project-1",
        "provider": "github_app",
        "repo": "owner/name",
        "installation_id": 9001,
        "github_repo_id": 555,
        "enabled": True,
        "poll_interval_seconds": 1800,
        "last_polled_at": None,
        "last_error": None,
        "created_at": NOW,
    }
    row.update(overrides)
    return row


def test_projects_require_auth(client: TestClient, fake_session: FakeSession) -> None:
    assert client.get("/projects").status_code == 401
    response = client.post(
        "/projects",
        json={"name": "Demo", "repo": "owner/name"},
    )
    assert response.status_code == 401
    assert fake_session.statements == []


def test_create_project_creates_disconnected_github_app_connection(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/projects",
        json={
            "name": "Demo shop",
            "repo": "https://github.com/owner/name.git",
            "site_url": "https://shop.example.com",
            "vercel_project_id": "prj_123",
            "vercel_team_id": "team_1",
            "vercel_token": "vercel-secret-token",
        },
        headers=user_headers(client),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Demo shop"
    assert body["repo"] == "owner/name"
    assert body["github_installed"] is False
    assert body["github_connected"] is False
    assert body["github_error"] == "GitHub App not installed"
    assert "github_token_hint" not in body
    assert "github_token" not in body
    assert body["vercel_token_hint"] == "…oken"
    assert body["telemetry_configured"] is True
    assert "vercel_token" not in body
    assert "token_ciphertext" not in body
    assert "vercel-secret-token" not in response.text
    assert fake_session.committed is True
    assert len(fake_session.statements) == 2

    project_params = fake_session.statements[0].compile().params
    connection_params = fake_session.statements[1].compile().params
    assert project_params["owner_id"] == "local-user"
    assert project_params["vercel_token_ciphertext"] != "vercel-secret-token"
    assert connection_params["project_id"] == project_params["id"]
    assert connection_params["provider"] == "github_app"
    assert connection_params["installation_id"] is None
    assert connection_params["github_repo_id"] is None
    assert connection_params["enabled"] is False
    assert "token_ciphertext" not in connection_params


def test_create_project_rejects_invalid_inputs(
    client: TestClient, fake_session: FakeSession
) -> None:
    headers = user_headers(client)
    bad_repo = client.post(
        "/projects",
        json={"name": "Demo", "repo": "not a repo"},
        headers=headers,
    )
    assert bad_repo.status_code == 422
    bad_vercel = client.post(
        "/projects",
        json={
            "name": "Demo",
            "repo": "owner/name",
            "vercel_token": "vercel-secret",
        },
        headers=headers,
    )
    assert bad_vercel.status_code == 422
    bad_site = client.post(
        "/projects",
        json={
            "name": "Demo",
            "repo": "owner/name",
            "site_url": "javascript:alert(1)",
        },
        headers=headers,
    )
    assert bad_site.status_code == 422
    assert fake_session.statements == []


def test_list_projects_is_owner_scoped_and_hides_tokens(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.get("/projects", headers=user_headers(client))
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["repo"] == "owner/name"
    assert body[0]["github_installed"] is True
    assert body[0]["github_connected"] is True
    assert body[0]["github_error"] is None
    assert "github_token_hint" not in body[0]
    assert "token_ciphertext" not in body[0]
    assert "vercel_token_ciphertext" not in body[0]
    project_sql = str(fake_session.statements[0].compile())
    assert "projects.owner_id" in project_sql


def test_get_project_hides_other_users_projects(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.get("/projects/other-project", headers=user_headers(client))
    assert response.status_code == 404
    params = fake_session.statements[0].compile().params
    assert "local-user" in params.values()
    assert "other-project" in params.values()


def test_patch_project_preserves_blank_tokens(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.patch(
        "/projects/project-1",
        json={
            "name": "Renamed shop",
            "vercel_token": "",
        },
        headers=user_headers(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed shop"
    assert body["github_installed"] is True
    assert body["github_connected"] is True
    assert body["vercel_token_hint"] == "…oken"
    assert body["telemetry_configured"] is True
    assert len(fake_session.statements) == 3
    update_params = fake_session.statements[2].compile().params
    assert "vercel_token_ciphertext" not in update_params


def test_patch_project_rotates_vercel_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.patch(
        "/projects/project-1",
        json={"vercel_token": "vercel-new-token"},
        headers=user_headers(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["vercel_token_hint"] == "…oken"
    assert "vercel-new-token" not in response.text
    assert len(fake_session.statements) == 3
    settings = get_settings()
    project_params = fake_session.statements[2].compile().params
    assert (
        decrypt_token(project_params["vercel_token_ciphertext"], settings)
        == "vercel-new-token"
    )


def test_patch_repo_resets_github_app_connection(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.patch(
        "/projects/project-1",
        json={"repo": "new-owner/new-repo"},
        headers=user_headers(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["repo"] == "new-owner/new-repo"
    assert body["github_installed"] is False
    assert body["github_connected"] is False
    assert body["github_error"] == (
        "Repository changed; reconnect with the GitHub App"
    )
    assert len(fake_session.statements) == 4
    connection_params = fake_session.statements[2].compile().params
    assert connection_params["repo"] == "new-owner/new-repo"
    assert connection_params["provider"] == "github_app"
    assert connection_params["installation_id"] is None
    assert connection_params["github_repo_id"] is None
    assert connection_params["enabled"] is False


def test_patch_project_can_clear_vercel_configuration(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.patch(
        "/projects/project-1",
        json={"vercel_project_id": None},
        headers=user_headers(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["vercel_project_id"] is None
    assert body["vercel_team_id"] is None
    assert body["vercel_token_hint"] is None
    assert body["telemetry_configured"] is False


def test_patch_project_requires_token_for_new_vercel_project(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        project_row(
            vercel_project_id=None,
            vercel_token_ciphertext=None,
            vercel_token_hint=None,
        )
    )
    fake_session.queue(connection_row())
    response = client.patch(
        "/projects/project-1",
        json={"vercel_project_id": "prj_new"},
        headers=user_headers(client),
    )
    assert response.status_code == 422
    assert fake_session.committed is False


def test_patch_project_hides_other_users_projects(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.patch(
        "/projects/project-1",
        json={"name": "Hijacked"},
        headers=user_headers(client),
    )
    assert response.status_code == 404
    assert fake_session.committed is False


def test_check_project_repo_uses_installation_token(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    calls: list[tuple[str, str]] = []

    def fake_mint(_settings, installation_id: int):
        calls.append(("mint", str(installation_id)))
        return "ghs_installation", "2026-12-02T11:00:00+00:00"

    def fake_verify(repo: str, token: str) -> None:
        calls.append((repo, token))
        return None

    monkeypatch.setattr("app.routes.projects.mint_installation_token", fake_mint)
    monkeypatch.setattr("app.routes.projects.verify_github", fake_verify)
    response = client.post(
        "/projects/project-1/check-repo", headers=user_headers(client)
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert calls == [("mint", "9001"), ("owner/name", "ghs_installation")]
    assert fake_session.committed is True
    assert len(fake_session.statements) == 3


def test_check_project_repo_reports_missing_installation(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(
        connection_row(installation_id=None, github_repo_id=None, enabled=False)
    )
    response = client.post(
        "/projects/project-1/check-repo", headers=user_headers(client)
    )
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["error"] == "GitHub App is not connected"


def test_check_project_repo_hides_other_users_projects(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/projects/project-1/check-repo", headers=user_headers(client)
    )
    assert response.status_code == 404
    params = fake_session.statements[0].compile().params
    assert "local-user" in params.values()


def test_github_install_returns_signed_app_url(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.post(
        "/projects/project-1/github/install", headers=user_headers(client)
    )
    assert response.status_code == 200
    url = response.json()["url"]
    assert url.startswith(
        "https://github.com/apps/cyberguardian-test/installations/new?state="
    )
    state = url.split("state=", 1)[1]
    decoded = decode_github_state(get_settings(), state)
    assert decoded == {
        "project_id": "project-1",
        "user_id": "local-user",
        "repo": "owner/name",
    }


def test_github_disconnect_clears_installation(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.post(
        "/projects/project-1/github/disconnect", headers=user_headers(client)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["github_installed"] is False
    assert body["github_connected"] is False
    assert body["github_error"] == "GitHub App disconnected"
    assert fake_session.committed is True
    update_params = fake_session.statements[2].compile().params
    assert update_params["installation_id"] is None
    assert update_params["github_repo_id"] is None
    assert update_params["enabled"] is False
