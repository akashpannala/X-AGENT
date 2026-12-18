from __future__ import annotations

import os

os.environ.setdefault("MODEL_API_MODE", "ai_studio")
os.environ.setdefault("MODEL_API_TOKEN", "test-model-token")
os.environ.setdefault("MODEL_API_AI_STUDIO_API_KEY", "test-key")
os.environ.setdefault("MODEL_API_LEFT_SHIFT_MODEL", "models/gemini-left-test")
os.environ.setdefault("MODEL_API_AGENTS_MODEL", "models/gemini-agents-test")
os.environ.setdefault("MODEL_API_DETECTOR_MODEL", "models/gemini-detector-test")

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


def test_left_shift_ai_studio_returns_no_finding(client: TestClient) -> None:
    response = client.post(
        "/v1/left-shift/review",
        json={"function": {"path": "a.py", "line": 1, "function": "f", "source": "def f():\n    return 1\n"}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["finding"] is None
    assert response.json()["mode"] == "ai_studio"


def test_agents_ai_studio_returns_no_report(client: TestClient) -> None:
    response = client.post(
        "/v1/agents/report",
        json={"alert": {"id": "a1"}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["report"] is None
    assert response.json()["mode"] == "ai_studio"


def test_detector_ai_studio_score(client: TestClient) -> None:
    response = client.post(
        "/v1/detector/score",
        json={"ip": "10.0.0.1", "features": {}},
        headers=HEADERS,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "ai_studio"


def test_model_endpoints_require_service_token(client: TestClient) -> None:
    response = client.post("/v1/agents/report", json={"alert": {}})
    assert response.status_code == 401


from app.main import Settings, get_settings


def _ai_studio_settings(**overrides):
    values = {
        "mode": "ai_studio",
        "token": "test-model-token",
        "ai_studio_api_key": "test-key",
        "left_shift_model": "models/gemini-left-test",
        "agents_model": "models/gemini-agents-test",
    }
    values.update(overrides)
    return Settings(**values)


def test_ai_studio_review_maps_finding(client: TestClient, monkeypatch) -> None:
    settings = _ai_studio_settings()
    app.dependency_overrides[get_settings] = lambda: settings
    captured: dict = {}

    def fake_generate(**kwargs):
        captured.update(kwargs)
        return {
            "security_vulnerability": True,
            "category": "sql_injection",
            "cwe": "CWE-89",
            "confidence": 0.92,
            "evidence": "query built from input",
            "fix": "use parameters",
        }

    monkeypatch.setattr("app.main.generate_json", fake_generate)
    try:
        response = client.post(
            "/v1/left-shift/review",
            json={
                "function": {
                    "path": "app.py",
                    "line": 12,
                    "function": "login",
                    "source": "def login():\n    return 1\n",
                }
            },
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "ai_studio"
    assert body["finding"]["cwe"] == "CWE-89"
    assert body["finding"]["file"] == "app.py"
    assert body["finding"]["confidence"] == 0.92
    assert captured["api_key"] == "test-key"
    assert captured["model"] == "models/gemini-left-test"
    assert "untrusted" in captured["system_instruction"].lower()


def test_ai_studio_review_returns_no_finding_when_clean(
    client: TestClient, monkeypatch
) -> None:
    app.dependency_overrides[get_settings] = lambda: _ai_studio_settings()
    monkeypatch.setattr(
        "app.main.generate_json",
        lambda **kwargs: {"security_vulnerability": False, "evidence": "safe"},
    )
    try:
        response = client.post(
            "/v1/left-shift/review",
            json={
                "function": {
                    "path": "app.py",
                    "line": 1,
                    "function": "f",
                    "source": "def f():\n    return 1\n",
                }
            },
            headers=HEADERS,
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    assert response.json()["finding"] is None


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
