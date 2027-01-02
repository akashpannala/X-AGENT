from __future__ import annotations

import json

import pytest

from app.openai_compatible import OpenAICompatibleError, generate_json


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return self.payload if isinstance(self.payload, bytes) else json.dumps(self.payload).encode()


def test_generate_json_posts_openai_compatible_chat_completion(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(
            {"choices": [{"message": {"content": '{"ok": true}'}}]}
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generate_json(
        endpoint="http://localhost:11434/v1/chat/completions",
        api_key="",
        model="llama3",
        system_instruction="system",
        prompt="user",
        timeout=12,
        max_output_tokens=256,
    )
    assert result == {"ok": True}
    request = captured["request"]
    assert request.full_url == "http://localhost:11434/v1/chat/completions"
    assert "Authorization" not in request.headers
    assert captured["timeout"] == 12
    body = json.loads(request.data.decode())
    assert body["model"] == "llama3"
    assert body["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "user"},
    ]
    assert body["max_tokens"] == 256


def test_generate_json_sends_bearer_key_and_strips_fences(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return FakeResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"security_vulnerability": false}\n```'
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generate_json(
        endpoint="https://models.example/v1/chat/completions",
        api_key="secret-key",
        model="some-model",
        system_instruction="system",
        prompt="user",
    )
    assert result == {"security_vulnerability": False}
    assert captured["request"].headers["Authorization"] == "Bearer secret-key"


def test_generate_json_requires_endpoint_and_model() -> None:
    with pytest.raises(OpenAICompatibleError):
        generate_json(
            endpoint="",
            api_key="",
            model="model",
            system_instruction="system",
            prompt="user",
        )
    with pytest.raises(OpenAICompatibleError):
        generate_json(
            endpoint="https://models.example/v1/chat/completions",
            api_key="",
            model="",
            system_instruction="system",
            prompt="user",
        )


@pytest.mark.parametrize(
    "content",
    ["not json", "[]", ""],
)
def test_generate_json_rejects_invalid_content(monkeypatch, content: str) -> None:
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout: FakeResponse(
            {"choices": [{"message": {"content": content}}]}
        ),
    )
    with pytest.raises(OpenAICompatibleError):
        generate_json(
            endpoint="https://models.example/v1/chat/completions",
            api_key="",
            model="model",
            system_instruction="system",
            prompt="user",
        )


def test_generate_json_rejects_missing_choices(monkeypatch) -> None:
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout: FakeResponse({"error": "bad"}),
    )
    with pytest.raises(OpenAICompatibleError):
        generate_json(
            endpoint="https://models.example/v1/chat/completions",
            api_key="",
            model="model",
            system_instruction="system",
            prompt="user",
        )
