from __future__ import annotations

import hashlib
import hmac
import json
import threading

from fastapi.testclient import TestClient

from connector.api import ApiClient
from connector.server import RateLimiter, TriggerWorker, create_app
from connector.settings import Settings

SECRET = "webhook-secret"


class FakeApi:
    def __init__(self, connection: dict | None = None) -> None:
        self.connection = connection or {
            "id": "c1",
            "project_id": "proj-1",
            "repo": "owner/name",
            "enabled": True,
        }
        self.lookups: list[tuple[int, int]] = []
        self.states: list[tuple[int, bool, str | None, bool]] = []
        self.disabled: list[tuple[str, str, str | None]] = []
        self.webhook_events: list[dict] = []
        self.unprocessed_events: list[dict] = []
        self.processed_events: list[str] = []
        self.state_event = threading.Event()
        self.disable_event = threading.Event()
        self.processed_event = threading.Event()

    def create_webhook_event(self, event_id, kind, installation_id, repository_id, payload):
        self.webhook_events.append(
            {
                "id": event_id,
                "kind": kind,
                "installation_id": installation_id,
                "repository_id": repository_id,
                "payload": payload,
            }
        )

    def list_unprocessed_webhook_events(self):
        return list(self.unprocessed_events)

    def mark_webhook_event_processed(self, event_id):
        self.processed_events.append(event_id)
        self.processed_event.set()

    def lookup_connection(self, installation_id: int, repository_id: int):
        self.lookups.append((installation_id, repository_id))
        return self.connection

    def set_installation_state(
        self,
        installation_id: int,
        *,
        enabled: bool,
        error: str | None,
        clear_mapping: bool = False,
    ) -> None:
        self.states.append((installation_id, enabled, error, clear_mapping))
        self.state_event.set()

    def disable_connection(
        self, project_id: str, connection_id: str, error: str | None = None
    ) -> None:
        self.disabled.append((project_id, connection_id, error))
        self.disable_event.set()


class FakePoller:
    def __init__(self, api: FakeApi | None = None) -> None:
        self.api = api or FakeApi()
        self.calls: list[str | None] = []
        self.event = threading.Event()

    def run_once(
        self, *, force: bool = False, connection_id: str | None = None
    ) -> list[str]:
        assert force is True
        self.calls.append(connection_id)
        self.event.set()
        return []


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()


def post_event(
    client: TestClient,
    event: str,
    payload: dict,
    *,
    secret: str = SECRET,
    signature: str | None = None,
    delivery: str | None = None,
):
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-GitHub-Event": event,
        "X-Hub-Signature-256": signature
        if signature is not None
        else sign(body, secret),
    }
    if delivery is not None:
        headers["X-GitHub-Delivery"] = delivery
    return client.post("/github/webhook", content=body, headers=headers)


def test_webhook_requires_configured_secret() -> None:
    app = create_app(Settings(), FakePoller())
    client = TestClient(app)
    response = post_event(
        client, "ping", {"zen": "ok"}, signature=sign(b"{}")
    )
    assert response.status_code == 503


def test_webhook_rejects_invalid_signature() -> None:
    app = create_app(Settings(github_app_webhook_secret=SECRET), FakePoller())
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    missing = client.post("/github/webhook", content=b"{}")
    assert missing.status_code == 401
    wrong = post_event(client, "ping", {"zen": "ok"}, signature="sha256=bad")
    assert wrong.status_code == 401


def test_webhook_ping_does_not_queue() -> None:
    poller = FakePoller()
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(client, "ping", {"zen": "ok"})
    assert response.status_code == 200
    assert response.json() == {"status": "pong"}
    assert poller.calls == []


def test_pull_request_webhook_polls_only_mapped_connection() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "pull_request",
        {
            "action": "opened",
            "installation": {"id": 9001},
            "repository": {"id": 555, "full_name": "owner/name"},
            "pull_request": {"number": 5, "merged": False},
        },
    )
    assert response.status_code == 202
    assert poller.event.wait(timeout=2)
    assert api.lookups == [(9001, 555)]
    assert poller.calls == ["c1"]


def test_closed_unmerged_pull_request_is_ignored() -> None:
    poller = FakePoller()
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "pull_request",
        {
            "action": "closed",
            "installation": {"id": 9001},
            "repository": {"id": 555},
            "pull_request": {"number": 5, "merged": False},
        },
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert poller.calls == []


def test_installation_suspend_and_unsuspend_queue_state_updates() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    suspended = post_event(
        client,
        "installation",
        {"action": "suspend", "installation": {"id": 9001}},
    )
    assert suspended.status_code == 202
    assert api.state_event.wait(timeout=2)
    assert api.states[-1] == (
        9001,
        False,
        "GitHub App installation is suspended",
        False,
    )
    api.state_event.clear()
    unsuspended = post_event(
        client,
        "installation",
        {"action": "unsuspend", "installation": {"id": 9001}},
    )
    assert unsuspended.status_code == 202
    assert api.state_event.wait(timeout=2)
    assert api.states[-1] == (9001, True, None, False)


def test_installation_deleted_clears_mapping() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "installation",
        {"action": "deleted", "installation": {"id": 9001}},
    )
    assert response.status_code == 202
    assert api.state_event.wait(timeout=2)
    assert api.states[-1] == (9001, False, "GitHub App was uninstalled", True)


def test_removed_installation_repository_disables_connection() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "installation_repositories",
        {
            "action": "removed",
            "installation": {"id": 9001},
            "repositories_removed": [{"id": 555, "full_name": "owner/name"}],
        },
    )
    assert response.status_code == 202
    assert api.disable_event.wait(timeout=2)
    assert api.lookups == [(9001, 555)]
    assert api.disabled == [
        (
            "proj-1",
            "c1",
            "Repository owner/name was removed from the GitHub App installation",
        )
    ]


def test_webhook_persists_full_item_and_marks_processed() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "installation_repositories",
        {
            "action": "removed",
            "installation": {"id": 9001},
            "repositories_removed": [{"id": 555, "full_name": "owner/name"}],
        },
        delivery="delivery-1",
    )
    assert response.status_code == 202
    assert api.disable_event.wait(timeout=2)
    assert api.processed_event.wait(timeout=2)
    assert api.webhook_events
    stored = api.webhook_events[-1]
    assert stored["id"] == "delivery-1:0"
    assert stored["payload"]["kind"] == "repository_removed"
    assert stored["payload"]["full_name"] == "owner/name"
    assert api.processed_events == [stored["id"]]


def test_replay_restores_full_item_and_marks_processed() -> None:
    api = FakeApi()
    api.unprocessed_events = [
        {
            "id": "evt-1",
            "kind": "installation_state",
            "installation_id": 9001,
            "repository_id": None,
            "payload": {
                "kind": "installation_state",
                "installation_id": 9001,
                "enabled": False,
                "error": "suspended",
                "clear_mapping": True,
            },
        }
    ]
    poller = FakePoller(api)
    worker = TriggerWorker(poller)
    assert worker.replay_unprocessed(api) == 1
    assert api.state_event.wait(timeout=2)
    assert api.processed_event.wait(timeout=2)
    assert api.states[-1] == (9001, False, "suspended", True)
    assert api.processed_events == ["evt-1"]


def test_webhook_rate_limiter_uses_real_ip_and_prunes() -> None:
    api = FakeApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    payload = {
        "action": "suspend",
        "installation": {"id": 9001},
    }
    body = json.dumps(payload).encode("utf-8")
    for _ in range(60):
        response = client.post(
            "/github/webhook",
            content=body,
            headers={
                "X-GitHub-Event": "installation",
                "X-Hub-Signature-256": sign(body),
                "X-Real-IP": "198.51.100.1",
                "X-Forwarded-For": "203.0.113.99",
            },
        )
        assert response.status_code == 202
    blocked = client.post(
        "/github/webhook",
        content=body,
        headers={
            "X-GitHub-Event": "installation",
            "X-Hub-Signature-256": sign(body),
            "X-Real-IP": "198.51.100.1",
            "X-Forwarded-For": "203.0.113.100",
        },
    )
    assert blocked.status_code == 429

    limiter = RateLimiter(1, 0.01)
    limiter._requests["old"] = [0.0]
    assert limiter.is_allowed("new") is True
    assert "old" not in limiter._requests


def test_webhook_persistence_failure_fails_closed() -> None:
    class FailingApi(FakeApi):
        def create_webhook_event(
            self, event_id, kind, installation_id, repository_id, payload
        ):
            raise RuntimeError("api unavailable")

    api = FailingApi()
    poller = FakePoller(api)
    app = create_app(Settings(github_app_webhook_secret=SECRET), poller)
    client = TestClient(app)
    response = post_event(
        client,
        "pull_request",
        {
            "action": "opened",
            "installation": {"id": 9001},
            "repository": {"id": 555, "full_name": "owner/name"},
            "pull_request": {"number": 5, "merged": False},
        },
        delivery="delivery-2",
    )
    assert response.status_code == 503
    assert api.webhook_events == []
    assert poller.calls == []


def test_api_client_paginates_unprocessed_webhook_events(monkeypatch) -> None:
    client = ApiClient("http://api", "token")
    calls: list[str] = []

    def fake_request(method, path, payload=None):
        calls.append(path)
        if "cursor_id" not in path:
            return [
                {"id": "e1", "created_at": "2026-12-30T10:00:00+00:00"},
                {"id": "e2", "created_at": "2026-12-30T10:00:01+00:00"},
            ]
        return [{"id": "e3", "created_at": "2026-12-30T10:00:02+00:00"}]

    monkeypatch.setattr(client, "_request", fake_request)
    events = client.list_unprocessed_webhook_events(limit=2)
    assert [event["id"] for event in events] == ["e1", "e2", "e3"]
    assert len(calls) == 2
    assert "cursor_created_at" in calls[1]
    assert "cursor_id=e2" in calls[1]
