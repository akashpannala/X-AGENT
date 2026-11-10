from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from connector.server import create_app
from connector.settings import Settings


class FakePoller:
    def __init__(self) -> None:
        self.calls = 0
        self.event = threading.Event()

    def run_once(self, *, force: bool = False) -> list[str]:
        assert force is True
        self.calls += 1
        self.event.set()
        return []


def test_trigger_requires_service_token() -> None:
    app = create_app(Settings(service_token="secret"), FakePoller())
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/trigger", json={}).status_code == 401
    assert (
        client.post(
            "/trigger", json={}, headers={"X-Service-Token": "wrong"}
        ).status_code
        == 401
    )


def test_trigger_queues_forced_poll() -> None:
    poller = FakePoller()
    app = create_app(Settings(service_token="secret"), poller)
    client = TestClient(app)
    response = client.post(
        "/trigger",
        json={"repo": "owner/name", "pr_number": 5},
        headers={"X-Service-Token": "secret"},
    )
    assert response.status_code == 202
    assert response.json()["status"] in {"queued", "already_queued"}
    assert poller.event.wait(timeout=2)
    assert poller.calls == 1
