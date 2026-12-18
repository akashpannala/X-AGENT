from __future__ import annotations

import hashlib
import hmac
import json
import threading

from fastapi.testclient import TestClient

from connector.server import create_app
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
        self.state_event = threading.Event()
        self.disable_event = threading.Event()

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
):
    body = json.dumps(payload).encode("utf-8")
    return client.post(
        "/github/webhook",
        content=body,
        headers={
            "X-GitHub-Event": event,
            "X-Hub-Signature-256": signature
            if signature is not None
            else sign(body, secret),
        },
    )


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
