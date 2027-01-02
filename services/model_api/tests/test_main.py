from __future__ import annotations

import os

os.environ.setdefault("MODEL_API_TOKEN", "test-model-token")
os.environ.setdefault(
    "MODEL_API_RIGHT_SHIFT_ENDPOINT", "https://models.example/v1/chat/completions"
)
os.environ.setdefault("MODEL_API_RIGHT_SHIFT_API_KEY", "right-api-key")
os.environ.setdefault("MODEL_API_RIGHT_SHIFT_MODEL", "right-model")
os.environ.setdefault(
    "MODEL_API_LEFT_SHIFT_ENDPOINT", "https://models.example/v1/chat/completions"
)
os.environ.setdefault("MODEL_API_LEFT_SHIFT_API_KEY", "left-api-key")
os.environ.setdefault("MODEL_API_LEFT_SHIFT_MODEL", "left-model")

import pytest
from fastapi.testclient import TestClient

from app.main import Settings, app, get_settings
from app.openai_compatible import OpenAICompatibleError

HEADERS = {"X-Service-Token": "test-model-token"}
REVIEW_BODY = {
    "file": "app.py",
    "function": "handler",
    "line": 7,
    "code": "def handler(value):\n    return eval(value)\n",
}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _settings(**overrides) -> Settings:
    values = {
        "token": "test-model-token",
        "right_shift_endpoint": "https://models.example/v1/chat/completions",
        "right_shift_api_key": "right-api-key",
        "right_shift_model": "right-model",
        "left_shift_endpoint": "https://models.example/v1/chat/completions",
        "left_shift_api_key": "left-api-key",
        "left_shift_model": "left-model",
    }
    values.update(overrides)
    return Settings(**values)


def _use(settings: Settings) -> None:
    app.dependency_overrides[get_settings] = lambda: settings


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_model_endpoints_require_service_token(client: TestClient) -> None:
    assert client.post("/v1/agents/report", json={"alert": {}}).status_code == 401
    assert client.post("/v1/left-shift/review", json=REVIEW_BODY).status_code == 401


def test_model_endpoints_fail_closed_without_configured_token(client: TestClient) -> None:
    _use(_settings(token=""))
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {"id": "a1"}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503


def test_openai_compatible_requires_endpoint_and_model(client: TestClient) -> None:
    _use(_settings(right_shift_endpoint=""))
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    assert "MODEL_API_RIGHT_SHIFT_ENDPOINT" in response.json()["detail"]

    _use(_settings(right_shift_model=""))
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    assert "MODEL_API_RIGHT_SHIFT_MODEL" in response.json()["detail"]

    _use(_settings(left_shift_endpoint=""))
    try:
        response = client.post("/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS)
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    assert "MODEL_API_LEFT_SHIFT_ENDPOINT" in response.json()["detail"]

    _use(_settings(left_shift_model=""))
    try:
        response = client.post("/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS)
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    assert "MODEL_API_LEFT_SHIFT_MODEL" in response.json()["detail"]


def test_openai_compatible_report_filters_fields(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())
    captured: dict = {}

    def fake_generate_json(**kwargs):
        captured.update(kwargs)
        return {
            "hypothesis": "credential stuffing",
            "severity": "urgent",
            "severity_inputs": {"confidence": 0.8},
            "suggested_fix": "add rate limiting",
            "evidence": [{"ts": "2026-12-05T10:00:00Z"}],
            "memory_citations": [],
            "complete": True,
            "enforcement": "ban the ip",
        }

    monkeypatch.setattr("app.main.generate_openai_json", fake_generate_json)
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {"id": "a1"}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "right-model"
    assert body["report"]["hypothesis"] == "credential stuffing"
    assert body["report"]["severity"] is None
    assert "enforcement" not in body["report"]
    assert captured["endpoint"] == "https://models.example/v1/chat/completions"
    assert captured["api_key"] == "right-api-key"
    assert captured["model"] == "right-model"
    assert "untrusted" in captured["system_instruction"].lower()


def test_openai_compatible_report_invalid_shape_returns_no_report(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())
    monkeypatch.setattr("app.main.generate_openai_json", lambda **kwargs: {"note": "hi"})
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {"id": "a1"}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    assert response.json()["report"] is None
    assert response.json()["status"] == "invalid_model_response"


def test_openai_compatible_report_service_unavailable(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())

    def fail(**kwargs):
        raise OpenAICompatibleError("upstream down")

    monkeypatch.setattr("app.main.generate_openai_json", fail)
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {"id": "a1"}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    body = response.json()
    assert body["report"] is None
    assert body["status"] == "report_service_unavailable"
    assert body["model"] == "right-model"


def test_openai_compatible_unexpected_report_error_is_contained(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())

    def fail(**kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.main.generate_openai_json", fail)
    try:
        response = client.post(
            "/v1/agents/report", json={"alert": {"id": "a1"}}, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    assert response.json()["status"] == "report_service_unavailable"


def test_openai_compatible_left_shift_review_maps_vulnerable_response(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())
    captured: dict = {}

    def fake_generate_json(**kwargs):
        captured.update(kwargs)
        return {
            "security_vulnerability": True,
            "confidence": 0.91,
            "category": "injection",
            "cwe": "CWE-95",
            "evidence": "eval of untrusted input",
            "fix": "avoid eval",
            "action": "ban the ip",
        }

    monkeypatch.setattr("app.main.generate_openai_json", fake_generate_json)
    try:
        response = client.post(
            "/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "left-model"
    assert body["finding"] == {
        "file": "app.py",
        "line": 7,
        "function": "handler",
        "cwe": "CWE-95",
        "confidence": 0.91,
        "explanation": "eval of untrusted input",
        "fix": "avoid eval",
    }
    assert captured["endpoint"] == "https://models.example/v1/chat/completions"
    assert captured["api_key"] == "left-api-key"
    assert captured["model"] == "left-model"
    assert "untrusted" in captured["system_instruction"].lower()
    assert "eval(value)" in captured["prompt"]


def test_openai_compatible_left_shift_returns_null_for_clean_code(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())
    monkeypatch.setattr(
        "app.main.generate_openai_json",
        lambda **kwargs: {"security_vulnerability": False, "confidence": 0.99},
    )
    try:
        response = client.post(
            "/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 200
    assert response.json()["finding"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"security_vulnerability": True},
        {"security_vulnerability": True, "confidence": 1.5},
        {"security_vulnerability": True, "confidence": "0.9"},
        {"security_vulnerability": "true", "confidence": 0.9},
    ],
)
def test_openai_compatible_left_shift_rejects_invalid_model_response(
    client: TestClient, monkeypatch, payload: dict
) -> None:
    _use(_settings())
    monkeypatch.setattr("app.main.generate_openai_json", lambda **kwargs: payload)
    try:
        response = client.post(
            "/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 502
    assert "invalid left-shift review response" in response.json()["detail"]


def test_openai_compatible_left_shift_service_unavailable(
    client: TestClient, monkeypatch
) -> None:
    _use(_settings())

    def fail(**kwargs):
        raise OpenAICompatibleError("upstream down")

    monkeypatch.setattr("app.main.generate_openai_json", fail)
    try:
        response = client.post(
            "/v1/left-shift/review", json=REVIEW_BODY, headers=HEADERS
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 502
    assert "left-shift review service unavailable" in response.json()["detail"]


def test_detector_model_route_is_absent(client: TestClient) -> None:
    assert client.post("/v1/detector/score", json={}, headers=HEADERS).status_code == 404
