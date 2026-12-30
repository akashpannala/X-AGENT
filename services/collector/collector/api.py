from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(
        self, base_url: str, service_token: str, timeout: float = 30.0
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self.timeout = timeout

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        data = None
        headers = {"X-Service-Token": self.service_token}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
                return json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ApiError(f"API {path} failed ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise ApiError(f"API {path} failed: {exc.reason}") from exc

    def projects(self) -> list[dict[str, Any]]:
        return self._request("GET", "/internal/telemetry/projects") or []

    def post_events(
        self, project_id: str, events: list[dict[str, Any]]
    ) -> dict[str, Any]:
        quoted = urllib.parse.quote(project_id, safe="")
        return self._request(
            "POST",
            f"/internal/telemetry/projects/{quoted}/events",
            {"events": events},
        )

    def set_status(self, project_id: str, error: str | None) -> None:
        quoted = urllib.parse.quote(project_id, safe="")
        self._request(
            "POST",
            f"/internal/telemetry/projects/{quoted}/status",
            {"error": error},
        )

    def bans(self, project_id: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        limit = 500
        offset = 0
        for _ in range(1000):
            query = urllib.parse.urlencode(
                {"project_id": project_id, "limit": limit, "offset": offset}
            )
            batch = (
                self._request("GET", f"/internal/enforcement/bans?{query}") or []
            )
            if not batch:
                break
            rows.extend(batch)
            if len(batch) < limit:
                break
            offset += len(batch)
        return rows

    def sync_bans(
        self, project_id: str, updates: list[dict[str, Any]]
    ) -> dict[str, Any]:
        updated = 0
        for offset in range(0, len(updates), 1000):
            result = self._request(
                "POST",
                "/internal/enforcement/bans/sync",
                {
                    "project_id": project_id,
                    "updates": updates[offset : offset + 1000],
                },
            ) or {}
            updated += int(result.get("updated", 0) or 0)
        return {"updated": updated}
