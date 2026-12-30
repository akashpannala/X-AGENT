from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class ApiClient:
    """Service-token client for the CyberGuardian API.

    The connector never talks to PostgreSQL directly; every read and write goes
    through FastAPI.
    """

    def __init__(self, base_url: str, service_token: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self.timeout = timeout

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={
                "Content-Type": "application/json",
                "X-Service-Token": self.service_token,
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"API {method} {path} failed ({exc.code}): {detail}") from exc
        return json.loads(body) if body else None

    def connections(self) -> list[dict[str, Any]]:
        return self._request("GET", "/internal/connections") or []

    def due_connections(self) -> list[dict[str, Any]]:
        return self._request("GET", "/internal/connections/due") or []

    def mark_polled(
        self, project_id: str, connection_id: str, error: str | None
    ) -> None:
        self._request(
            "POST",
            f"/internal/connections/{connection_id}/polled",
            {"project_id": project_id, "error": error},
        )

    def lookup_connection(
        self, installation_id: int, repository_id: int
    ) -> dict[str, Any] | None:
        query = urllib.parse.urlencode(
            {
                "installation_id": installation_id,
                "repository_id": repository_id,
            }
        )
        return self._request("GET", f"/internal/connections/lookup?{query}")

    def installation_token(self, project_id: str, connection_id: str) -> str:
        payload = self._request(
            "POST",
            f"/internal/connections/{connection_id}/github-token",
            {"project_id": project_id},
        )
        if not isinstance(payload, dict) or not payload.get("token"):
            raise RuntimeError("API did not return a GitHub App installation token")
        return str(payload["token"])

    def set_installation_state(
        self,
        installation_id: int,
        *,
        enabled: bool,
        error: str | None,
        clear_mapping: bool = False,
    ) -> None:
        self._request(
            "POST",
            "/internal/connections/installation-state",
            {
                "installation_id": installation_id,
                "enabled": enabled,
                "error": error,
                "clear_mapping": clear_mapping,
            },
        )

    def disable_connection(
        self, project_id: str, connection_id: str, error: str | None = None
    ) -> None:
        self._request(
            "POST",
            f"/internal/connections/{connection_id}/disable",
            {"project_id": project_id, "error": error},
        )

    def get_review(
        self, project_id: str, connection_id: str, pr_number: int
    ) -> dict[str, Any] | None:
        query = urllib.parse.urlencode(
            {
                "project_id": project_id,
                "connection_id": connection_id,
                "pr_number": pr_number,
            }
        )
        return self._request("GET", f"/internal/reviews?{query}")

    def post_review(self, payload: dict[str, Any]) -> None:
        self._request("POST", "/internal/reviews", payload)

    def snapshot_exists(self, project_id: str, commit_sha: str) -> bool:
        query = urllib.parse.urlencode({"project_id": project_id})
        return (
            self._request("GET", f"/internal/snapshots/{commit_sha}?{query}")
            is not None
        )

    def latest_snapshot(self, project_id: str) -> dict[str, Any] | None:
        query = urllib.parse.urlencode({"project_id": project_id})
        return self._request("GET", f"/internal/snapshots/latest?{query}")

    def post_snapshot(self, payload: dict[str, Any]) -> None:
        self._request("POST", "/snapshots", payload)

    def post_journal(self, payload: dict[str, Any]) -> None:
        self._request("POST", "/journal", payload)

    def create_webhook_event(
        self,
        event_id: str,
        kind: str,
        installation_id: int | None,
        repository_id: int | None,
        payload: dict[str, Any],
    ) -> None:
        self._request(
            "POST",
            "/internal/webhook-events",
            {
                "id": event_id,
                "kind": kind,
                "installation_id": installation_id,
                "repository_id": repository_id,
                "payload": payload,
            },
        )

    def list_unprocessed_webhook_events(
        self, limit: int = 500
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        cursor_created_at: str | None = None
        cursor_id: str | None = None
        while True:
            query: dict[str, Any] = {"processed": "false", "limit": limit}
            if cursor_created_at is not None and cursor_id is not None:
                query["cursor_created_at"] = cursor_created_at
                query["cursor_id"] = cursor_id
            batch = (
                self._request(
                    "GET",
                    f"/internal/webhook-events?{urllib.parse.urlencode(query)}",
                )
                or []
            )
            events.extend(batch)
            if len(batch) < limit:
                break
            last = batch[-1]
            cursor_created_at = last.get("created_at")
            cursor_id = last.get("id")
            if not cursor_created_at or not cursor_id:
                break
        return events

    def mark_webhook_event_processed(self, event_id: str) -> None:
        self._request(
            "POST",
            f"/internal/webhook-events/{event_id}/processed",
            {"processed": True},
        )
