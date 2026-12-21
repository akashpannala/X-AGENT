from __future__ import annotations

import json
import os

os.environ.setdefault("DETECTOR_MODE", "remote")
os.environ.setdefault("DETECTOR_REMOTE_URL", "https://detector.example")
os.environ.setdefault("DETECTOR_REMOTE_TOKEN", "service-secret")

import pytest
from fastapi import HTTPException

from app.main import require_service_token
from app.scorer import RemoteScorer, load_scorer


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def test_remote_scorer_posts_window_to_detector_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        captured["url"] = request.full_url
        captured["headers"] = {
            key.lower(): value for key, value in request.header_items()
        }
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse(
            {
                "score": 0.93,
                "predicted_class": "brute_force",
                "auto_ban": True,
            }
        )

    monkeypatch.setattr(
        "app.scorer.urllib.request.urlopen",
        fake_urlopen,
    )
    row = {
        "src_ip": "203.0.113.9",
        "app_version": "demo-1.0.0",
        "requests": 10,
        "failed_logins": 4,
    }
    result = RemoteScorer(
        "https://detector.example/", token="service-secret", timeout=12
    ).score(row)
    assert result["predicted_class"] == "brute_force"
    assert captured["url"] == "https://detector.example/v1/score"
    assert captured["headers"]["x-service-token"] == "service-secret"
    assert captured["timeout"] == 12
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["src_ip"] == "203.0.113.9"
    assert payload["features"]["requests"] == 10
    assert payload["window"] == {}


def test_load_scorer_uses_remote_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DETECTOR_MODE", "remote")
    monkeypatch.setenv("DETECTOR_REMOTE_URL", "https://detector.example")
    monkeypatch.setenv("DETECTOR_REMOTE_TOKEN", "service-secret")
    scorer = load_scorer()
    assert isinstance(scorer, RemoteScorer)
    assert scorer.base_url == "https://detector.example"
    assert scorer.token == "service-secret"


def test_load_scorer_requires_remote_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DETECTOR_MODE", "remote")
    monkeypatch.delenv("DETECTOR_REMOTE_URL", raising=False)
    with pytest.raises(ValueError, match="DETECTOR_REMOTE_URL"):
        load_scorer()


def test_score_requires_configured_service_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DETECTOR_SERVICE_TOKEN", raising=False)
    with pytest.raises(HTTPException) as exc:
        require_service_token(None)
    assert exc.value.status_code == 503

    monkeypatch.setenv("DETECTOR_SERVICE_TOKEN", "service-secret")
    with pytest.raises(HTTPException) as exc:
        require_service_token("wrong")
    assert exc.value.status_code == 401
    assert require_service_token("service-secret") is None
