from __future__ import annotations

import io
import json
import urllib.error

import pytest

from app.extractor import FunctionUnit
from app.reviewer import ModelAPIReviewer


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def _unit() -> FunctionUnit:
    return FunctionUnit(
        path="app.py",
        qualname="handler",
        name="handler",
        lineno=3,
        end_lineno=4,
        source="def handler(value):\n    return eval(value)\n",
    )


def test_model_api_reviewer_maps_finding(monkeypatch: pytest.MonkeyPatch) -> None:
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
                "finding": {
                    "file": "app.py",
                    "line": 3,
                    "function": "handler",
                    "cwe": "CWE-95",
                    "confidence": 0.93,
                    "explanation": "eval of untrusted input",
                    "fix": "avoid eval",
                }
            }
        )

    monkeypatch.setattr("app.reviewer.urllib.request.urlopen", fake_urlopen)
    reviewer = ModelAPIReviewer(
        "http://model-api:8100/", service_token="service-token", timeout=12
    )
    finding = reviewer.review(_unit())
    assert finding is not None
    assert finding.file == "app.py"
    assert finding.line == 3
    assert finding.function == "handler"
    assert finding.cwe == "CWE-95"
    assert finding.confidence == 0.93
    assert finding.explanation == "eval of untrusted input"
    assert finding.fix == "avoid eval"

    assert captured["url"] == "http://model-api:8100/v1/left-shift/review"
    assert captured["headers"]["x-service-token"] == "service-token"
    assert captured["timeout"] == 12
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload == {
        "file": "app.py",
        "function": "handler",
        "line": 3,
        "code": "def handler(value):\n    return eval(value)\n",
    }


def test_model_api_reviewer_returns_none_for_clean_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.reviewer.urllib.request.urlopen",
        lambda request, timeout: FakeResponse({"finding": None}),
    )
    reviewer = ModelAPIReviewer("http://model-api:8100", service_token="token")
    assert reviewer.review(_unit()) is None


def test_model_api_reviewer_raises_on_http_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(request: object, timeout: float) -> FakeResponse:
        raise urllib.error.HTTPError(
            "http://model-api:8100/v1/left-shift/review",
            502,
            "bad gateway",
            {},
            io.BytesIO(b'{"detail":"left-shift review service unavailable"}'),
        )

    monkeypatch.setattr("app.reviewer.urllib.request.urlopen", fail)
    reviewer = ModelAPIReviewer("http://model-api:8100", service_token="token")
    with pytest.raises(RuntimeError, match="502"):
        reviewer.review(_unit())


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"finding": "not-a-dict"},
        {"finding": {"file": "app.py", "line": 3, "function": "handler"}},
        {
            "finding": {
                "file": "app.py",
                "line": 3,
                "function": "handler",
                "confidence": 1.5,
                "explanation": "bad",
            }
        },
    ],
)
def test_model_api_reviewer_rejects_malformed_response(
    monkeypatch: pytest.MonkeyPatch, payload: dict
) -> None:
    monkeypatch.setattr(
        "app.reviewer.urllib.request.urlopen",
        lambda request, timeout: FakeResponse(payload),
    )
    reviewer = ModelAPIReviewer("http://model-api:8100", service_token="token")
    with pytest.raises(RuntimeError, match="malformed"):
        reviewer.review(_unit())


def test_model_api_reviewer_requires_url_and_token() -> None:
    with pytest.raises(ValueError, match="URL"):
        ModelAPIReviewer("", service_token="token")
    with pytest.raises(ValueError, match="token"):
        ModelAPIReviewer("http://model-api:8100", service_token="")
