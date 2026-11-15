from __future__ import annotations

import json

from app.extractor import FunctionUnit
from app.reviewer import HttpReviewer, NullReviewer


class FakeResponse:
    def __init__(self, body: dict) -> None:
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return json.dumps(self._body).encode("utf-8")


def _unit() -> FunctionUnit:
    return FunctionUnit(
        path="app.py",
        qualname="handler",
        name="handler",
        lineno=10,
        end_lineno=12,
        source="def handler(x):\n    return x\n",
    )


def test_null_reviewer_has_no_findings() -> None:
    assert NullReviewer().review(_unit()) is None


def test_http_reviewer_maps_stub_null_to_no_finding(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.reviewer.urllib.request.urlopen",
        lambda request, timeout: FakeResponse({"finding": None, "mode": "stub"}),
    )
    reviewer = HttpReviewer("http://model-api:8100", service_token="token")
    assert reviewer.review(_unit()) is None


def test_http_reviewer_maps_finding(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.reviewer.urllib.request.urlopen",
        lambda request, timeout: FakeResponse(
            {
                "finding": {
                    "cwe": "CWE-89",
                    "confidence": 0.97,
                    "explanation": "controlled test finding",
                    "fix": "parameterize",
                }
            }
        ),
    )
    reviewer = HttpReviewer("http://model-api:8100", service_token="token")
    finding = reviewer.review(_unit())
    assert finding is not None
    assert finding.file == "app.py"
    assert finding.line == 10
    assert finding.function == "handler"
    assert finding.cwe == "CWE-89"
    assert finding.confidence == 0.97
