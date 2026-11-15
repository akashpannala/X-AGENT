from __future__ import annotations

import os

os.environ.setdefault("MODEL_API_MODE", "stub")
os.environ.setdefault("MODEL_API_TOKEN", "test-model-token")

import pytest
from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"X-Service-Token": "test-model-token"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_health_reports_stub_mode(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "stub"}


def test_left_shift_stub_returns_no_finding(client: TestClient) -> None:
    response = client.post(
        "/v1/left-shift/review",
        json={"function": {"path": "a.py", "line": 1, "function": "f", "source": "def f():\n    return 1\n"}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["finding"] is None
    assert response.json()["mode"] == "stub"


def test_agents_stub_returns_no_report(client: TestClient) -> None:
    response = client.post(
        "/v1/agents/report",
        json={"alert": {"id": "a1"}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["report"] is None
    assert response.json()["status"] == "stub_no_report"


def test_detector_stub_never_auto_bans(client: TestClient) -> None:
    response = client.post(
        "/v1/detector/score",
        json={"ip": "10.0.0.1", "features": {}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["score"] == 0.0
    assert body["auto_ban"] is False
    assert body["predicted_class"] == "benign"


def test_model_endpoints_require_service_token(client: TestClient) -> None:
    response = client.post("/v1/agents/report", json={"alert": {}})
    assert response.status_code == 401
