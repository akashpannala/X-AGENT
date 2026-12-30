from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class ApiError(RuntimeError):
    pass


class ApiClient:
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
            detail = exc.read().decode("utf-8", errors="replace")
            raise ApiError(f"API {method} {path} failed ({exc.code}): {detail}") from exc
        return json.loads(body) if body else None

    def alerts(
        self,
        *,
        unreported: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = urllib.parse.urlencode(
            {
                "unreported": "true" if unreported else "false",
                "limit": limit,
                "offset": offset,
            }
        )
        return self._request("GET", f"/internal/alerts?{query}") or []

    def unreported_alerts(self, limit: int = 500) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []
        offset = 0
        for _ in range(1000):
            batch = self.alerts(unreported=True, limit=limit, offset=offset)
            if not batch:
                break
            alerts.extend(batch)
            if len(batch) < limit:
                break
            offset += len(batch)
        return alerts

    def reports(self) -> list[dict[str, Any]]:
        return self._request("GET", "/internal/reports") or []

    def memory_context(self, alert: dict[str, Any]) -> dict[str, Any]:
        project_id = str(alert.get("project_id") or "")
        if not project_id:
            raise ValueError("alert is missing project_id")
        values = {
            "project_id": project_id,
            **{
                key: alert[key]
                for key in ("commit_sha", "method", "path")
                if alert.get(key)
            },
        }
        query = urllib.parse.urlencode(values)
        return self._request("GET", f"/memory/context?{query}") or {}

    def post_report(self, payload: dict[str, Any]) -> Any:
        return self._request("POST", "/internal/reports", payload)

    def post_agent_run(self, payload: dict[str, Any]) -> Any:
        return self._request("POST", "/internal/agent-runs", payload)


class ModelGateway:
    def __init__(
        self,
        base_url: str,
        service_token: str = "",
        timeout: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self.timeout = timeout

    def report(
        self,
        alert: dict[str, Any],
        events: list[dict[str, Any]],
        memory: dict[str, Any],
    ) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}/v1/agents/report",
            data=json.dumps(
                {"alert": alert, "events": events, "memory": memory}
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Service-Token": self.service_token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ApiError(
                f"model API report failed ({exc.code}): {detail}"
            ) from exc
