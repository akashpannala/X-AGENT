from fastapi.testclient import TestClient

from app.config import get_settings
from app.crypto import decrypt_token, encrypt_token, token_hint
from app.github_app import GitHubAppError
from app.routes.connections import normalize_repo, verify_github
from test_api import (  # noqa: F401 - pytest fixtures imported for collection
    SERVICE_HEADERS,
    USER_HEADERS,
    FakeSession,
    client,
    fake_session,
)


def user_headers(test_client: TestClient) -> dict[str, str]:
    return USER_HEADERS


def test_normalize_repo_accepts_owner_and_url() -> None:
    assert normalize_repo("owner/name") == "owner/name"
    assert normalize_repo("https://github.com/owner/name.git") == "owner/name"
    assert normalize_repo("owner/name/") == "owner/name"


def test_normalize_repo_rejects_bad_value() -> None:
    try:
        normalize_repo("not a repo")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_stored_secret_encryption_round_trip_and_hint() -> None:
    settings = get_settings()
    ciphertext = encrypt_token("vercel-secret-value", settings)
    assert ciphertext != "vercel-secret-value"
    assert decrypt_token(ciphertext, settings) == "vercel-secret-value"
    assert token_hint("vercel-secret-value") == "…alue"


def test_internal_connections_requires_service(client: TestClient) -> None:
    assert client.get("/internal/connections").status_code == 401


def test_internal_connections_returns_project_and_installation(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "installation_id": 9001,
            "github_repo_id": 555,
        }
    )
    response = client.get("/internal/connections", headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()[0]["installation_id"] == 9001
    assert response.json()[0]["github_repo_id"] == 555
    assert response.json()[0]["project_id"] == "p1"
    assert "token_ciphertext" not in response.json()[0]


def test_internal_lookup_connection_matches_installation_repository(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "installation_id": 9001,
            "github_repo_id": 555,
            "enabled": True,
        }
    )
    response = client.get(
        "/internal/connections/lookup?installation_id=9001&repository_id=555",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["id"] == "c1"
    params = fake_session.statements[0].compile().params
    assert 9001 in params.values()
    assert 555 in params.values()


def test_internal_lookup_connection_returns_404(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.get(
        "/internal/connections/lookup?installation_id=1&repository_id=2",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 404


def test_internal_github_token_requires_active_connection(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "installation_id": 9001,
            "enabled": False,
        }
    )
    response = client.post(
        "/internal/connections/c1/github-token",
        json={"project_id": "p1"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 409


def test_internal_github_token_mints_installation_token(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "installation_id": 9001,
            "enabled": True,
        }
    )
    calls: list[int] = []

    def fake_mint(_settings, installation_id: int):
        calls.append(installation_id)
        return "ghs_token", "2026-12-17T11:00:00+00:00"

    monkeypatch.setattr("app.routes.internal.mint_installation_token", fake_mint)
    response = client.post(
        "/internal/connections/c1/github-token",
        json={"project_id": "p1"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json() == {
        "token": "ghs_token",
        "expires_at": "2026-12-17T11:00:00+00:00",
    }
    assert calls == [9001]


def test_internal_github_token_reports_github_error(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "installation_id": 9001,
            "enabled": True,
        }
    )

    def fake_mint(_settings, _installation_id: int):
        raise GitHubAppError("GitHub API returned 401")

    monkeypatch.setattr("app.routes.internal.mint_installation_token", fake_mint)
    response = client.post(
        "/internal/connections/c1/github-token",
        json={"project_id": "p1"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 502


def test_internal_installation_state_disables_installation(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/connections/installation-state",
        json={
            "installation_id": 9001,
            "enabled": False,
            "error": "GitHub App suspended",
            "clear_mapping": False,
        },
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert fake_session.committed is True
    params = fake_session.statements[0].compile().params
    assert 9001 in params.values()
    assert False in params.values()
    assert "GitHub App suspended" in params.values()
    assert "installation_id" not in params


def test_internal_installation_state_clears_deleted_mapping(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/connections/installation-state",
        json={
            "installation_id": 9001,
            "enabled": False,
            "error": "GitHub App uninstalled",
            "clear_mapping": True,
        },
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    params = fake_session.statements[0].compile().params
    assert None in params.values()


def test_internal_disable_connection_clears_mapping(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/connections/c1/disable",
        json={"project_id": "p1", "error": "Repository removed"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert fake_session.committed is True
    params = fake_session.statements[0].compile().params
    assert "p1" in params.values()
    assert "c1" in params.values()
    assert False in params.values()
    assert "Repository removed" in params.values()


def test_internal_polled_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/connections/c1/polled",
        json={"project_id": "p1", "error": None},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    params = fake_session.statements[0].compile().params
    assert "p1" in params.values()
    assert "c1" in params.values()


def test_upsert_review_requires_service(client: TestClient) -> None:
    payload = {
        "project_id": "p1",
        "connection_id": "c1",
        "repo": "owner/name",
        "pr_number": 1,
        "head_sha": "abc",
        "state": "success",
        "severity": "none",
        "reviewed_functions": 2,
        "findings": {"failed": False},
    }
    assert client.post("/internal/reviews", json=payload).status_code == 401


def test_upsert_review_accepts_service(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "p1",
        "connection_id": "c1",
        "repo": "owner/name",
        "pr_number": 1,
        "head_sha": "abc",
        "state": "failure",
        "severity": "high",
        "reviewed_functions": 3,
        "findings": {"failed": True, "blocking": [{"file": "a.py"}]},
    }
    fake_session.queue({"project_id": "p1"})
    response = client.post(
        "/internal/reviews", json=payload, headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    assert fake_session.committed is True
    upsert_params = fake_session.statements[1].compile().params
    assert upsert_params["project_id"] == "p1"


def test_upsert_review_rejects_cross_project_connection(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "p1",
        "connection_id": "c1",
        "repo": "owner/name",
        "pr_number": 1,
        "head_sha": "abc",
        "state": "failure",
        "severity": "high",
        "reviewed_functions": 3,
        "findings": {"failed": True},
    }
    fake_session.queue({"project_id": "other-project"})
    response = client.post(
        "/internal/reviews", json=payload, headers=SERVICE_HEADERS
    )
    assert response.status_code == 404
    assert fake_session.committed is False


def test_internal_review_not_found(client: TestClient) -> None:
    response = client.get(
        "/internal/reviews?project_id=p1&connection_id=c1&pr_number=1",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 404


def test_internal_review_lookup_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "r1", "project_id": "p1"})
    response = client.get(
        "/internal/reviews?project_id=p1&connection_id=c1&pr_number=1",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    params = fake_session.statements[0].compile().params
    assert "p1" in params.values()


def test_reviews_require_user(client: TestClient) -> None:
    assert client.get("/reviews?project_id=p1").status_code == 401
    assert client.get("/reviews/abc?project_id=p1").status_code == 401


def test_get_review_not_found(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1", "owner_id": "test-user-123"})
    response = client.get(
        "/reviews/abc?project_id=p1", headers=user_headers(client)
    )
    assert response.status_code == 404


def test_internal_snapshot_lookup_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "s1", "project_id": "p1", "commit_sha": "abc"})
    response = client.get(
        "/internal/snapshots/abc?project_id=p1", headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    params = fake_session.statements[0].compile().params
    assert "p1" in params.values()
    assert "abc" in params.values()


def test_internal_latest_snapshot_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "s1", "project_id": "p1", "commit_sha": "abc"})
    response = client.get(
        "/internal/snapshots/latest?project_id=p1", headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    params = fake_session.statements[0].compile().params
    assert "p1" in params.values()


def test_verify_github_uses_token_hash_and_caches(monkeypatch) -> None:
    import app.routes.connections as connections

    connections._github_cache.clear()
    calls: list[str] = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        return Response()

    monkeypatch.setattr(connections.urllib.request, "urlopen", fake_urlopen)
    assert verify_github("owner/name", "token-one") is None
    assert verify_github("owner/name", "token-one") is None
    assert calls == ["https://api.github.com/repos/owner/name"]
    assert verify_github("owner/name", "token-two") is None
    assert len(calls) == 2
