from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app

SERVICE_HEADERS = {"X-Service-Token": "test-service-token"}


class FakeMappings:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def first(self) -> dict | None:
        return self._rows[0] if self._rows else None

    def all(self) -> list[dict]:
        return list(self._rows)


class FakeResult:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.rowcount = len(rows)

    def mappings(self) -> FakeMappings:
        return FakeMappings(self._rows)


class FakeSession:
    def __init__(self) -> None:
        self.statements: list[object] = []
        self.committed = False
        self._queued: list[list[dict]] = []

    def queue(self, *rows: dict) -> None:
        self._queued.append(list(rows))

    def execute(self, statement: object) -> FakeResult:
        self.statements.append(statement)
        rows = self._queued.pop(0) if self._queued else []
        return FakeResult(rows)

    def commit(self) -> None:
        self.committed = True


@pytest.fixture
def fake_session() -> FakeSession:
    return FakeSession()


@pytest.fixture
def client(fake_session: FakeSession):
    def override_session():
        yield fake_session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def login(client: TestClient) -> str:
    response = client.post("/login", json={"password": "test-admin-password"})
    assert response.status_code == 200
    return response.json()["token"]


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_success(client: TestClient) -> None:
    response = client.post("/login", json={"password": "test-admin-password"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["token"]


def test_login_failure(client: TestClient) -> None:
    response = client.post("/login", json={"password": "wrong-password"})
    assert response.status_code == 401


def test_me_requires_user(client: TestClient) -> None:
    assert client.get("/me").status_code == 401
    token = login(client)
    response = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {"subject": "local-user"}


def test_create_alert_requires_service_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "project-1",
        "src_ip": "10.0.0.7",
        "predicted_class": "brute_force",
        "confidence": 0.97,
    }
    assert client.post("/alerts", json=payload).status_code == 401
    assert fake_session.statements == []


def test_create_alert_stores_through_session(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1"})
    payload = {
        "project_id": "project-1",
        "src_ip": "10.0.0.7",
        "predicted_class": "brute_force",
        "confidence": 0.97,
        "auto_banned": True,
    }
    response = client.post("/alerts", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "alert_posted"
    assert body["alert_id"]
    assert fake_session.committed is True
    assert len(fake_session.statements) == 2
    insert_params = fake_session.statements[1].compile().params
    assert insert_params["project_id"] == "project-1"
    assert insert_params["id"] == body["alert_id"]


def test_create_alert_rejects_unknown_project(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "missing",
        "src_ip": "10.0.0.7",
        "predicted_class": "brute_force",
        "confidence": 0.97,
    }
    response = client.post("/alerts", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 404
    assert fake_session.committed is False


def test_list_alerts_requires_user(client: TestClient) -> None:
    assert client.get("/alerts?project_id=project-1").status_code == 401


def test_create_snapshot_requires_service_token(client: TestClient) -> None:
    payload = {
        "project_id": "project-1",
        "commit_sha": "abc123",
        "data": {"routes": []},
    }
    assert client.post("/snapshots", json=payload).status_code == 401


def test_create_snapshot_stores_snapshot_and_diff(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "project-1",
        "commit_sha": "abc123",
        "pr_number": 7,
        "author": "dev",
        "check_result": "success",
        "data": {"routes": ["GET /login"]},
        "diff": {"from_sha": "def456", "diff": {"routes_added": []}},
    }
    response = client.post("/snapshots", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    expected_id = sha256(b"project-1:abc123").hexdigest()[:32]
    assert response.json() == {"id": expected_id, "commit_sha": "abc123"}
    assert fake_session.committed is True
    assert len(fake_session.statements) == 2
    assert fake_session.statements[0].compile().params["project_id"] == "project-1"
    assert fake_session.statements[1].compile().params["project_id"] == "project-1"


def test_get_snapshot_requires_user(client: TestClient) -> None:
    assert (
        client.get("/snapshots/abc123?project_id=project-1").status_code == 401
    )
    assert client.get("/snapshots?project_id=project-1").status_code == 401


def test_create_journal_entry_requires_auth(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {"project_id": "project-1", "kind": "pr_merge", "body": "merged"}
    assert client.post("/journal", json=payload).status_code == 401
    assert fake_session.statements == []


def test_create_journal_entry_with_service_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "project-1",
        "kind": "pr_merge",
        "author": "dev",
        "pr_number": 7,
        "files": ["app/main.py"],
        "route_keys": ["POST /login"],
        "body": "merged",
        "source": "github",
        "trust_level": "T1",
    }
    response = client.post("/journal", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()["id"]
    assert fake_session.committed is True
    assert fake_session.statements[0].compile().params["project_id"] == "project-1"


def test_create_journal_entry_with_user_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1", "owner_id": "local-user"})
    token = login(client)
    response = client.post(
        "/journal",
        json={
            "project_id": "project-1",
            "kind": "note",
            "body": "expected traffic",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["id"]
    assert fake_session.committed is True


def test_list_journal_requires_user(client: TestClient) -> None:
    assert client.get("/journal?project_id=project-1").status_code == 401
