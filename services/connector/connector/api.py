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

    def mark_polled(
        self, project_id: str, connection_id: str, error: str | None
    ) -> None:
        self._request(
            "POST",
            f"/internal/connections/{connection_id}/polled",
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
