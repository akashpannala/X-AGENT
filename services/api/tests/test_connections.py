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


def admin_headers(test_client: TestClient) -> dict[str, str]:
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


def test_create_connection_requires_admin(client: TestClient) -> None:
    response = client.post(
        "/connections", json={"repo": "owner/name", "token": "ghp_secret"}
    )
    assert response.status_code == 401


def test_create_connection_encrypts_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/connections",
        json={
            "repo": "https://github.com/owner/name",
            "token": "ghp_secret_value",
        },
        headers=admin_headers(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["repo"] == "owner/name"
    assert body["token_hint"] == "…alue"
    assert "token" not in body
    assert fake_session.committed is True


def test_list_connections_hides_ciphertext(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "c1",
            "repo": "owner/name",
            "token_ciphertext": "cipher",
            "token_hint": "…abcd",
        }
    )
    response = client.get("/connections", headers=admin_headers(client))
    assert response.status_code == 200
    assert response.json()[0]["repo"] == "owner/name"
    assert "token_ciphertext" not in response.json()[0]


def test_check_connection_reports_ok(
    client: TestClient, fake_session: FakeSession, monkeypatch
) -> None:
    settings = get_settings()
    fake_session.queue(
        {
            "id": "c1",
            "repo": "owner/name",
            "token_ciphertext": encrypt_token("ghp_secret", settings),
        }
    )
    monkeypatch.setattr(
        "app.routes.connections.verify_github", lambda _repo, _token: None
    )
    response = client.post("/connections/c1/check", headers=admin_headers(client))
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_internal_connections_requires_service(client: TestClient) -> None:
    assert client.get("/internal/connections").status_code == 401


def test_internal_connections_returns_ciphertext(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "c1", "repo": "owner/name", "token_ciphertext": "cipher"})
    response = client.get("/internal/connections", headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()[0]["token_ciphertext"] == "cipher"


def test_upsert_review_requires_service(client: TestClient) -> None:
    payload = {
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
        "connection_id": "c1",
        "repo": "owner/name",
        "pr_number": 1,
        "head_sha": "abc",
        "state": "failure",
        "severity": "high",
        "reviewed_functions": 3,
        "findings": {"failed": True, "blocking": [{"file": "a.py"}]},
    }
    response = client.post(
        "/internal/reviews", json=payload, headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    assert fake_session.committed is True


def test_internal_review_not_found(client: TestClient) -> None:
    response = client.get(
        "/internal/reviews?connection_id=c1&pr_number=1", headers=SERVICE_HEADERS
    )
    assert response.status_code == 404


def test_reviews_require_admin(client: TestClient) -> None:
    assert client.get("/reviews").status_code == 401
    assert client.get("/reviews/abc").status_code == 401


def test_get_review_not_found(client: TestClient) -> None:
    response = client.get("/reviews/abc", headers=admin_headers(client))
    assert response.status_code == 404
