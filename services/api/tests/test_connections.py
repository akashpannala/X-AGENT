from fastapi.testclient import TestClient

from app.config import get_settings
from app.crypto import decrypt_token, encrypt_token, token_hint
from app.routes.connections import normalize_repo
from test_api import (  # noqa: F401 - pytest fixtures imported for collection
    SERVICE_HEADERS,
    FakeSession,
    client,
    fake_session,
    login,
)


def user_headers(test_client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(test_client)}"}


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


def test_token_round_trip_and_hint() -> None:
    settings = get_settings()
    ciphertext = encrypt_token("ghp_secret_value", settings)
    assert ciphertext != "ghp_secret_value"
    assert decrypt_token(ciphertext, settings) == "ghp_secret_value"
    assert token_hint("ghp_secret_value") == "…alue"


def test_internal_connections_requires_service(client: TestClient) -> None:
    assert client.get("/internal/connections").status_code == 401


def test_internal_connections_returns_project_and_ciphertext(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "project_id": "p1",
            "repo": "owner/name",
            "token_ciphertext": "cipher",
        }
    )
    response = client.get("/internal/connections", headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()[0]["token_ciphertext"] == "cipher"
    assert response.json()[0]["project_id"] == "p1"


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
    fake_session.queue({"id": "p1", "owner_id": "local-user"})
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
