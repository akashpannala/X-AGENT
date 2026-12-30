from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from cryptography.fernet import Fernet

from collector.normalize import normalize_vercel_record
from collector.settings import Settings
from collector.vercel import VercelClient, _extract_events
from collector.worker import Collector


FERNET_KEY = "VECNVSyNkz2Rj87P--qOoNHZwZUTNdBW_bFmWxJp8cw="


def encrypt(value: str, secret: str = FERNET_KEY) -> str:
    return Fernet(secret.encode()).encrypt(value.encode()).decode()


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

    def projects(self):
        return self.project_list

    def post_events(self, project_id, events):
        self.events.append((project_id, events))
        return {"accepted": len(events)}

    def set_status(self, project_id, error):
        self.statuses.append((project_id, error))

    def bans(self, project_id):
        return []

    def sync_bans(self, project_id, updates):
        return {"updated": len(updates)}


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
    secret = FERNET_KEY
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


def test_collector_batches_events_under_api_limit() -> None:
    secret = FERNET_KEY
    settings = Settings(
        secret_encryption_key=secret,
        vercel_mode="stream",
        max_lines=10,
        max_events_per_post=2,
    )
    records = [
        runtime_record(structured(), rowId=f"row-{index}") for index in range(5)
    ]
    api = FakeApi([configured_project(secret)])
    fake_vercel = FakeVercel(records=records)
    errors = Collector(
        settings, api, vercel_factory=lambda *args, **kwargs: fake_vercel
    ).run_once()
    assert errors == []
    assert [len(events) for _project, events in api.events] == [2, 2, 1]


def test_collector_history_mode_and_error_isolation() -> None:
    secret = FERNET_KEY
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


def test_collector_skips_unconfigured_projects() -> None:
    settings = Settings(secret_encryption_key=FERNET_KEY)
    api = FakeApi([{"id": "project-1", "vercel_project_id": None, "vercel_token_ciphertext": None}])
    errors = Collector(settings, api, vercel_factory=FakeVercel).run_once()
    assert errors == []
    assert api.events == []
    assert api.statuses == []


class FirewallApi(FakeApi):
    def __init__(self, bans):
        super().__init__([])
        self._bans = bans
        self.syncs: list[tuple[str, list[dict]]] = []

    def bans(self, project_id):
        return self._bans

    def sync_bans(self, project_id, updates):
        self.syncs.append((project_id, updates))
        return {"updated": len(updates)}


class FirewallVercel:
    def __init__(self, config=None, put_error: Exception | None = None):
        self.config = config or {
            "firewallEnabled": True,
            "rules": [{"id": "rule_keep", "name": "Keep me"}],
            "ips": [
                {
                    "id": "ip_keep",
                    "ip": "198.51.100.1",
                    "hostname": "app.example.com",
                    "action": "challenge",
                    "notes": "manual rule",
                }
            ],
        }
        self.put_error = put_error
        self.get_calls = 0
        self.put_calls: list[dict] = []

    def get_firewall_config(self, project_id, team_id):
        self.get_calls += 1
        return self.config

    def put_firewall_config(self, project_id, team_id, config):
        if self.put_error:
            raise self.put_error
        self.put_calls.append(config)
        ips = []
        for index, rule in enumerate(config.get("ips") or []):
            ips.append({"id": f"ip_new_{index}", **rule})
        self.config = {**self.config, **config, "ips": ips}
        return self.config


def firewall_project(secret: str) -> dict:
    project = configured_project(secret)
    project["site_url"] = "https://app.example.com"
    return project


def ban_row(**overrides: object) -> dict:
    row: dict[str, object] = {
        "id": "b1",
        "project_id": "project-1",
        "ip": "203.0.113.50",
        "source": "manual",
        "expires_at": "2026-12-09T11:00:00+00:00",
        "revoked_at": None,
        "created_at": "2026-12-09T10:00:00+00:00",
        "sync_state": "pending",
        "vercel_rule_id": None,
    }
    row.update(overrides)
    return row


def test_firewall_sync_adds_owned_rule_and_preserves_unrelated() -> None:
    from collector.firewall import MARKER_PREFIX, sync_project_bans

    now = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    project = firewall_project(FERNET_KEY)
    api = FirewallApi([ban_row()])
    vercel = FirewallVercel()
    errors = sync_project_bans(
        Settings(secret_encryption_key=FERNET_KEY, max_ip_blocks=10),
        api,
        vercel,
        project,
        api.bans("project-1"),
        now=now,
    )
    assert errors == []
    assert len(vercel.put_calls) == 1
    sent = vercel.put_calls[0]
    assert sent["firewallEnabled"] is True
    assert sent["rules"] == [{"id": "rule_keep", "name": "Keep me"}]
    unrelated, owned = sent["ips"]
    assert unrelated["id"] == "ip_keep"
    assert owned == {
        "hostname": "app.example.com",
        "ip": "203.0.113.50",
        "action": "deny",
        "notes": f"{MARKER_PREFIX}b1",
    }
    assert api.syncs[0][0] == "project-1"
    update = api.syncs[0][1][0]
    assert update["ban_id"] == "b1"
    assert update["sync_state"] == "applied"
    assert update["vercel_rule_id"] == "ip_new_1"
    assert update["sync_error"] is None


def test_firewall_sync_removes_expired_owned_rule() -> None:
    from collector.firewall import MARKER_PREFIX, sync_project_bans

    now = datetime(2026, 12, 9, 11, 0, tzinfo=timezone.utc)
    project = firewall_project(FERNET_KEY)
    api = FirewallApi(
        [
            ban_row(
                sync_state="applied",
                vercel_rule_id="ip_old",
                expires_at="2026-12-09T10:59:00+00:00",
            )
        ]
    )
    vercel = FirewallVercel(
        config={
            "firewallEnabled": True,
            "ips": [
                {
                    "id": "ip_keep",
                    "ip": "198.51.100.1",
                    "hostname": "app.example.com",
                    "action": "challenge",
                    "notes": "manual rule",
                },
                {
                    "id": "ip_old",
                    "ip": "203.0.113.50",
                    "hostname": "app.example.com",
                    "action": "deny",
                    "notes": f"{MARKER_PREFIX}b1",
                },
            ],
        }
    )
    errors = sync_project_bans(
        Settings(secret_encryption_key=FERNET_KEY),
        api,
        vercel,
        project,
        api.bans("project-1"),
        now=now,
    )
    assert errors == []
    assert [rule["id"] for rule in vercel.put_calls[0]["ips"]] == ["ip_keep"]
    update = api.syncs[0][1][0]
    assert update["sync_state"] == "removed"
    assert update["vercel_rule_id"] is None


def test_firewall_sync_never_claims_on_limit_or_api_failure() -> None:
    from collector.firewall import sync_project_bans

    now = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    project = firewall_project(FERNET_KEY)
    api = FirewallApi([ban_row()])
    vercel = FirewallVercel()
    errors = sync_project_bans(
        Settings(secret_encryption_key=FERNET_KEY, max_ip_blocks=1),
        api,
        vercel,
        project,
        api.bans("project-1"),
        now=now,
    )
    assert errors and "limit" in errors[0]
    assert vercel.put_calls == []
    assert api.syncs[0][1][0]["sync_state"] == "failed"
    assert "limit" in api.syncs[0][1][0]["sync_error"]

    api_fail = FirewallApi([ban_row()])
    failing = FirewallVercel(put_error=RuntimeError("Vercel 400"))
    errors = sync_project_bans(
        Settings(secret_encryption_key=FERNET_KEY),
        api_fail,
        failing,
        project,
        api_fail.bans("project-1"),
        now=now,
    )
    assert errors and "Vercel 400" in errors[0]
    assert api_fail.syncs[0][1][0]["sync_state"] == "failed"


class BanWorkerVercel(FirewallVercel):
    def latest_deployment(self, project_id, team_id):
        return "dpl_1"

    def stream_runtime_logs(self, project_id, deployment_id, team_id):
        return []


def test_collector_worker_runs_firewall_sync() -> None:
    from collector.worker import Collector

    secret = FERNET_KEY
    now = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    project = firewall_project(secret)
    api = FirewallApi([ban_row()])
    api.project_list = [project]
    api.statuses = []
    vercel = BanWorkerVercel()
    errors = Collector(
        Settings(
            secret_encryption_key=secret,
            vercel_mode="stream",
            stream_seconds=1,
            max_ip_blocks=10,
            tick_seconds=1,
        ),
        api,
        vercel_factory=lambda *args, **kwargs: vercel,
        now=lambda: now,
    ).run_once()
    assert errors == []
    assert len(vercel.put_calls) == 1
    assert api.syncs[0][1][0]["sync_state"] == "applied"


def test_api_client_paginates_bans_and_chunks_sync() -> None:
    from collector.api import ApiClient

    calls: list[tuple[str, str, object]] = []

    def fake_request(self, method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET":
            if "offset=0" in path:
                return [{"id": f"b-{index}"} for index in range(500)]
            return [{"id": "b-500"}]
        return {"updated": len(payload["updates"])}

    import collector.api as api_module

    original = api_module.ApiClient._request
    api_module.ApiClient._request = fake_request
    try:
        client = ApiClient("http://api:8000", "token")
        bans = client.bans("project-1")
        assert len(bans) == 501
        assert "offset=500" in calls[1][1]
        result = client.sync_bans(
            "project-1",
            [{"ban_id": f"b-{index}", "sync_state": "applied"} for index in range(1001)],
        )
        assert result == {"updated": 1001}
        sync_calls = [call for call in calls if call[0] == "POST"]
        assert [len(call[2]["updates"]) for call in sync_calls] == [1000, 1]
    finally:
        api_module.ApiClient._request = original


def test_collector_rejects_max_events_above_api_limit() -> None:
    with pytest.raises(ValueError):
        Settings(max_events_per_post=1001)
