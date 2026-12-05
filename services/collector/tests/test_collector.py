from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone

from cryptography.fernet import Fernet

from collector.normalize import normalize_vercel_record
from collector.settings import Settings
from collector.vercel import VercelClient, _extract_events
from collector.worker import Collector


def encrypt(value: str, secret: str) -> str:
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key).encrypt(value.encode()).decode()


def runtime_record(message: dict | str, **overrides: object) -> dict:
    record: dict[str, object] = {
        "domain": "demo.example.com",
        "level": "info",
        "message": message if isinstance(message, str) else json.dumps(message),
        "messageTruncated": False,
        "requestMethod": "POST",
        "requestPath": "/login",
        "responseStatusCode": 401,
        "rowId": "row-1",
        "source": "serverless",
        "timestampInMs": 1765000000000,
    }
    record.update(overrides)
    return record


def structured(**overrides: object) -> dict:
    payload: dict[str, object] = {
        "src_ip": "203.0.113.7",
        "method": "POST",
        "path": "/login",
        "query": "",
        "status": 401,
        "size": 120,
        "duration_ms": 12.5,
        "user_agent": "curl/8.0",
        "session_id": "sess-1",
        "app_version": "demo-0.2.0",
    }
    payload.update(overrides)
    return payload


def test_normalize_structured_request_log() -> None:
    normalized = normalize_vercel_record(runtime_record(structured()))
    assert normalized is not None
    assert normalized["src_ip"] == "203.0.113.7"
    assert normalized["method"] == "POST"
    assert normalized["path"] == "/login"
    assert normalized["status"] == 401
    assert normalized["app_version"] == "demo-0.2.0"
    assert normalized["source"] == "vercel"
    assert normalized["source_id"] == "row-1"
    assert normalized["ts"] == "2025-12-06T05:46:40+00:00"


def test_normalize_unwraps_history_wrapper() -> None:
    wrapped = {
        "type": "log",
        "data": runtime_record(structured(path="/admin?x=1")),
    }
    normalized = normalize_vercel_record(wrapped)
    assert normalized is not None
    assert normalized["path"] == "/admin"
    assert normalized["query"] == "x=1"


def test_normalize_skips_plain_messages_and_missing_ip() -> None:
    assert normalize_vercel_record(runtime_record("plain request log")) is None
    assert (
        normalize_vercel_record(runtime_record(structured(src_ip=""))) is None
    )
    assert (
        normalize_vercel_record(
            runtime_record(
                structured(),
                source="delimiter",
                level="error",
            )
        )
        is None
    )


def test_extract_history_events_accepts_shapes() -> None:
    assert _extract_events([{"id": 1}]) == [{"id": 1}]
    assert _extract_events({"events": [{"id": 2}]}) == [{"id": 2}]
    assert _extract_events('{"id": 3}\n{"id": 4}\n') == [{"id": 3}, {"id": 4}]


class FakeApi:
    def __init__(self, projects: list[dict] | None = None) -> None:
        self.project_list = projects or []
        self.events: list[tuple[str, list[dict]]] = []
        self.statuses: list[tuple[str, str | None]] = []
        self.purged = 0

    def projects(self):
        return self.project_list

    def post_events(self, project_id, events):
        self.events.append((project_id, events))
        return {"accepted": len(events)}

    def set_status(self, project_id, error):
        self.statuses.append((project_id, error))

    def purge(self):
        self.purged += 1
        return {"deleted": 0}


class FakeVercel:
    def __init__(self, records=None, error: Exception | None = None) -> None:
        self.records = records or []
        self.error = error
        self.calls: list[tuple] = []

    def latest_deployment(self, project_id, team_id):
        self.calls.append(("latest", project_id, team_id))
        if self.error:
            raise self.error
        return "dpl_1"

    def stream_runtime_logs(self, project_id, deployment_id, team_id):
        self.calls.append(("stream", project_id, deployment_id, team_id))
        return self.records

    def history_events(self, project_id, team_id, start, end):
        self.calls.append(("history", project_id, team_id, start, end))
        if self.error:
            raise self.error
        return self.records


def configured_project(secret: str) -> dict:
    return {
        "id": "project-1",
        "vercel_project_id": "prj_1",
        "vercel_team_id": "team_1",
        "vercel_token_ciphertext": encrypt("vercel-secret", secret),
        "log_retention_days": 7,
    }


def test_collector_streams_and_ingests_structured_logs() -> None:
    secret = "shared-secret"
    settings = Settings(
        secret_encryption_key=secret,
        vercel_mode="stream",
        stream_seconds=1,
        max_lines=10,
    )
    api = FakeApi([configured_project(secret)])
    fake_vercel = FakeVercel(records=[runtime_record(structured())])

    def factory(token, base_url, **kwargs):
        assert token == "vercel-secret"
        assert base_url == settings.vercel_api_url
        assert kwargs["max_lines"] == 10
        return fake_vercel

    errors = Collector(
        settings, api, vercel_factory=factory
    ).run_once()
    assert errors == []
    assert fake_vercel.calls == [("latest", "prj_1", "team_1"), ("stream", "prj_1", "dpl_1", "team_1")]
    assert len(api.events) == 1
    assert api.events[0][0] == "project-1"
    assert api.events[0][1][0]["path"] == "/login"
    assert api.statuses == [("project-1", None)]
    assert api.purged == 1


def test_collector_history_mode_and_error_isolation() -> None:
    secret = "shared-secret"
    settings = Settings(
        secret_encryption_key=secret,
        vercel_mode="history",
        history_lookback_seconds=60,
    )
    broken = configured_project(secret)
    broken["id"] = "project-bad"
    broken["vercel_token_ciphertext"] = encrypt("bad", secret)
    api = FakeApi([configured_project(secret), broken])
    now = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
    records = [runtime_record(structured())]

    class Factory:
        def __new__(cls, token, base_url, **kwargs):
            if token == "bad":
                return FakeVercel(error=RuntimeError("Vercel 403"))
            return FakeVercel(records=records)

    errors = Collector(
        settings, api, vercel_factory=Factory, now=lambda: now
    ).run_once()
    assert len(errors) == 1
    assert "project-bad" in errors[0]
    assert api.events[0][0] == "project-1"
    statuses = dict(api.statuses)
    assert statuses["project-1"] is None
    assert "Vercel 403" in statuses["project-bad"]
    assert api.purged == 1


def test_collector_skips_unconfigured_projects() -> None:
    settings = Settings(secret_encryption_key="secret")
    api = FakeApi([{"id": "project-1", "vercel_project_id": None, "vercel_token_ciphertext": None}])
    errors = Collector(settings, api, vercel_factory=FakeVercel).run_once()
    assert errors == []
    assert api.events == []
    assert api.statuses == []
    assert api.purged == 1
