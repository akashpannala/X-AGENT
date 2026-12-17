from __future__ import annotations

from urllib.parse import urlencode

from fastapi.testclient import TestClient

from app.config import get_settings
from app.github_app import GitHubAppError, issue_github_state
from test_api import FakeSession, client, fake_session  # noqa: F401
from test_projects import connection_row, project_row


def callback_url(state: str) -> str:
    query = urlencode(
        {
            "state": state,
            "installation_id": "9001",
            "setup_action": "install",
        }
    )
    return f"/integrations/github/callback?{query}"


def test_github_callback_connects_project(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    settings = get_settings()
    fake_session.queue(project_row())
    fake_session.queue(
        connection_row(
            installation_id=None,
            github_repo_id=None,
            enabled=False,
            last_error="GitHub App not installed",
        )
    )
    monkeypatch.setattr(
        "app.routes.github_app.mint_installation_token",
        lambda _settings, _installation_id: (
            "ghs_token",
            "2026-12-17T11:00:00+00:00",
        ),
    )
    monkeypatch.setattr(
        "app.routes.github_app.get_repository",
        lambda _repo, _token: {"id": 555, "full_name": "Owner/Name"},
    )
    state = issue_github_state(settings, "project-1", "test-user-123", "owner/name")

    response = client.get(callback_url(state), follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"] == (
        "https://dashboard.example/?project=project-1&github=connected"
    )
    assert fake_session.committed is True
    assert len(fake_session.statements) == 4
    duplicate_sql = str(fake_session.statements[2].compile())
    assert "repo_connections.installation_id" in duplicate_sql
    assert "repo_connections.github_repo_id" in duplicate_sql
    update_params = fake_session.statements[3].compile().params
    assert update_params["provider"] == "github_app"
    assert update_params["installation_id"] == 9001
    assert update_params["github_repo_id"] == 555
    assert update_params["enabled"] is True
    assert update_params["last_error"] is None


def test_github_callback_rejects_missing_or_invalid_state(
    client: TestClient, fake_session: FakeSession
) -> None:
    assert (
        client.get(
            "/integrations/github/callback?installation_id=9001",
            follow_redirects=False,
        ).status_code
        == 400
    )
    assert (
        client.get(
            callback_url("not-a-valid-state"), follow_redirects=False
        ).status_code
        == 400
    )
    assert fake_session.committed is False


def test_github_callback_rejects_missing_installation(
    client: TestClient,
) -> None:
    state = issue_github_state(
        get_settings(), "project-1", "test-user-123", "owner/name"
    )
    response = client.get(
        f"/integrations/github/callback?state={state}",
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_github_callback_rejects_changed_repository(
    client: TestClient, fake_session: FakeSession
) -> None:
    state = issue_github_state(
        get_settings(), "project-1", "test-user-123", "other/repo"
    )
    fake_session.queue(project_row())
    fake_session.queue(connection_row())
    response = client.get(callback_url(state), follow_redirects=False)
    assert response.status_code == 409
    assert fake_session.committed is False


def test_github_callback_rejects_duplicate_connection(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    state = issue_github_state(
        get_settings(), "project-1", "test-user-123", "owner/name"
    )
    fake_session.queue(project_row())
    fake_session.queue(connection_row(installation_id=None, github_repo_id=None))
    monkeypatch.setattr(
        "app.routes.github_app.mint_installation_token",
        lambda _settings, _installation_id: ("token", "2099-01-01T00:00:00+00:00"),
    )
    monkeypatch.setattr(
        "app.routes.github_app.get_repository",
        lambda _repo, _token: {"id": 555, "full_name": "owner/name"},
    )
    fake_session.queue({"id": "other-connection"})
    response = client.get(callback_url(state), follow_redirects=False)
    assert response.status_code == 409
    assert fake_session.committed is False


def test_github_callback_reports_github_verification_failure(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    state = issue_github_state(
        get_settings(), "project-1", "test-user-123", "owner/name"
    )
    fake_session.queue(project_row())
    fake_session.queue(connection_row(installation_id=None, github_repo_id=None))

    def fail(_settings, _installation_id):
        raise GitHubAppError("GitHub API returned 401")

    monkeypatch.setattr("app.routes.github_app.mint_installation_token", fail)
    response = client.get(callback_url(state), follow_redirects=False)
    assert response.status_code == 502
    assert fake_session.committed is False


def test_app_jwt_signs_with_github_app_id(tmp_path) -> None:
    from datetime import datetime, timezone

    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app import github_app as github_app_module

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path / "github-app.pem"
    key_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    settings = get_settings().model_copy(
        update={
            "github_app_id": "12345",
            "github_app_private_key_path": str(key_path),
        }
    )
    now = datetime.now(timezone.utc)
    token = github_app_module.app_jwt(settings, now)
    claims = jwt.decode(
        token,
        private_key.public_key(),
        algorithms=["RS256"],
        issuer="12345",
    )
    assert claims["iss"] == "12345"
    assert claims["exp"] - claims["iat"] == 600


def test_mint_installation_token_caches_short_lived_token(monkeypatch) -> None:
    from datetime import datetime, timedelta, timezone

    from app import github_app as github_app_module

    calls: list[tuple[str, str, str]] = []

    def fake_request(method, path, token, payload=None, timeout=15.0):
        calls.append((method, path, token))
        return {
            "token": "ghs_installation",
            "expires_at": "2026-12-17T12:00:00Z",
        }

    monkeypatch.setattr(
        github_app_module, "app_jwt", lambda _settings, _now=None: "app-jwt"
    )
    monkeypatch.setattr(github_app_module, "_github_request", fake_request)
    settings = get_settings().model_copy(update={"github_app_id": "12345"})
    now = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    github_app_module.clear_token_cache()
    try:
        first = github_app_module.mint_installation_token(settings, 9001, now)
        second = github_app_module.mint_installation_token(
            settings, 9001, now + timedelta(minutes=5)
        )
    finally:
        github_app_module.clear_token_cache()
    assert first == second
    assert first[0] == "ghs_installation"
    assert calls == [
        ("POST", "/app/installations/9001/access_tokens", "app-jwt")
    ]
