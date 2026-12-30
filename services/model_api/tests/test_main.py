from __future__ import annotations

import os

os.environ.setdefault("MODEL_API_MODE", "ai_studio")
os.environ.setdefault("MODEL_API_TOKEN", "test-model-token")
os.environ.setdefault("MODEL_API_AI_STUDIO_API_KEY", "test-key")
os.environ.setdefault("MODEL_API_AGENTS_MODEL", "models/gemini-agents-test")

import pytest
from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"X-Service-Token": "test-model-token"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_health_reports_ai_studio_mode(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "ai_studio"}


def test_agents_ai_studio_returns_no_report(client: TestClient) -> None:
    response = client.post(
        "/v1/agents/report",
        json={"alert": {"id": "a1"}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["report"] is None
    assert response.json()["mode"] == "ai_studio"


def test_model_endpoints_require_service_token(client: TestClient) -> None:
    response = client.post("/v1/agents/report", json={"alert": {}})
    assert response.status_code == 401


from app.main import Settings, get_settings


def _ai_studio_settings(**overrides):
    values = {
        "mode": "ai_studio",
        "token": "test-model-token",
        "ai_studio_api_key": "test-key",
        "agents_model": "models/gemini-agents-test",
    }
    values.update(overrides)
    return Settings(**values)


def test_ai_studio_requires_explicit_key_and_model(
    client: TestClient,
) -> None:
    app.dependency_overrides[get_settings] = lambda: _ai_studio_settings(
        ai_studio_api_key=""
    )
    try:
        response = client.post(
            "/v1/agents/report",
            json={"alert": {"id": "a1"}},
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    assert "MODEL_API_AI_STUDIO_API_KEY" in response.json()["detail"]


def test_ai_studio_report_filters_fields_and_rejects_invalid_severity(
    client: TestClient, monkeypatch
) -> None:
    app.dependency_overrides[get_settings] = lambda: _ai_studio_settings()
    monkeypatch.setattr(
        "app.main.generate_json",
        lambda **kwargs: {
            "hypothesis": "credential stuffing",
            "severity": "urgent",
            "severity_inputs": {"confidence": 0.8},
            "suggested_fix": "add rate limiting",
            "evidence": [{"ts": "2026-12-05T10:00:00Z"}],
            "memory_citations": [],
            "complete": True,
            "enforcement": "ban the ip",
        },
    )
    try:
        response = client.post(
            "/v1/agents/report",
            json={"alert": {"id": "a1"}},
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "ai_studio"
    assert body["report"]["hypothesis"] == "credential stuffing"
    assert body["report"]["severity"] is None
    assert "enforcement" not in body["report"]


def test_ai_studio_invalid_shape_returns_no_report(
    client: TestClient, monkeypatch
) -> None:
    app.dependency_overrides[get_settings] = lambda: _ai_studio_settings()
    monkeypatch.setattr("app.main.generate_json", lambda **kwargs: {"note": "hi"})
    try:
        response = client.post(
            "/v1/agents/report",
            json={"alert": {"id": "a1"}},
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    assert response.json()["report"] is None
    assert response.json()["status"] == "invalid_model_response"


def test_model_endpoints_fail_closed_without_configured_token(client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: _ai_studio_settings(token="")
    try:
        response = client.post(
            "/v1/agents/report",
            json={"alert": {"id": "a1"}},
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503


def test_removed_dead_model_routes_are_absent(client: TestClient) -> None:
    assert client.post("/v1/left-shift/review", json={}, headers=HEADERS).status_code == 404
    assert client.post("/v1/detector/score", json={}, headers=HEADERS).status_code == 404
