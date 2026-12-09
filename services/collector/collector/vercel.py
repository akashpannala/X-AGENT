from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any


class VercelError(RuntimeError):
    pass


def _query(params: dict[str, str]) -> str:
    return urllib.parse.urlencode({key: value for key, value in params.items() if value})


class VercelClient:
    def __init__(
        self,
        token: str,
        base_url: str = "https://api.vercel.com",
        *,
        timeout: float = 30.0,
        stream_seconds: int = 30,
        max_lines: int = 5000,
    ) -> None:
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.stream_seconds = stream_seconds
        self.max_lines = max_lines

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        data = None
        request_headers = self._headers(headers)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise VercelError(f"Vercel {path} failed ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise VercelError(f"Vercel {path} failed: {exc.reason}") from exc


    def get_firewall_config(
        self, project_id: str, team_id: str | None
    ) -> dict[str, Any]:
        query = _query(
            {"projectId": project_id, "teamId": team_id or ""}
        )
        payload = self._request_json(
            "GET", f"/v1/security/firewall/config/active?{query}"
        )
        return _extract_firewall_config(payload)

    def put_firewall_config(
        self,
        project_id: str,
        team_id: str | None,
        config: dict[str, Any],
    ) -> dict[str, Any]:
        query = _query(
            {"projectId": project_id, "teamId": team_id or ""}
        )
        payload = self._request_json(
            "PUT",
            f"/v1/security/firewall/config?{query}",
            body=config,
        )
        return _extract_firewall_config(payload)

    def latest_deployment(
        self, project_id: str, team_id: str | None
    ) -> str | None:
        query = _query(
            {
                "projectId": project_id,
                "teamId": team_id or "",
                "state": "READY",
                "limit": "1",
            }
        )
        payload = self._request_json("GET", f"/v6/deployments?{query}")
        deployments = (payload or {}).get("deployments") or []
        if not deployments:
            return None
        deployment = deployments[0] or {}
        return deployment.get("uid") or deployment.get("id") or deployment.get("url")

    def stream_runtime_logs(
        self, project_id: str, deployment_id: str, team_id: str | None
    ) -> list[dict[str, Any]]:
        project = urllib.parse.quote(str(project_id), safe="")
        deployment = urllib.parse.quote(str(deployment_id), safe="")
        query = _query(
            {
                "teamId": team_id or "",
                "format": "lines",
            }
        )
        path = (
            f"/v1/projects/{project}/deployments/{deployment}/runtime-logs?{query}"
        )
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers({"Accept": "application/stream+json"}),
            method="GET",
        )
        records: list[dict[str, Any]] = []
        try:
            with urllib.request.urlopen(
                request, timeout=max(1.0, float(self.stream_seconds))
            ) as response:
                while len(records) < self.max_lines:
                    line = response.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    try:
                        record = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(record, dict):
                        records.append(record)
        except (socket.timeout, TimeoutError):
            pass
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise VercelError(f"Vercel runtime logs failed ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise VercelError(f"Vercel runtime logs failed: {exc.reason}") from exc
        return records

    def history_events(
        self,
        project_id: str,
        team_id: str | None,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        scope: dict[str, Any] = {"projectIds": [project_id]}
        if team_id:
            scope["ownerId"] = team_id
        body: dict[str, Any] = {
            "event": "vercel.log",
            "scope": scope,
            "timeRange": {
                "start": start.astimezone(timezone.utc).isoformat(),
                "end": end.astimezone(timezone.utc).isoformat(),
            },
            "limit": self.max_lines,
        }
        query = _query({"teamId": team_id or ""})
        payload = self._request_json(
            "POST",
            f"/v1/observability/events?{query}",
            body=body,
            headers={"x-vercel-observability-query-reason": "cyberguardian-log-collection"},
        )
        return _extract_events(payload)


def _extract_events(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, str):
        events: list[dict[str, Any]] = []
        for line in payload.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                events.append(item)
        return events
    if isinstance(payload, dict):
        for key in ("events", "logs", "results", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, str):
                return _extract_events(value)
    return []


def _extract_firewall_config(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    for key in ("firewallConfig", "active", "config"):
        value = payload.get(key)
        if isinstance(value, dict):
            return value
    return payload
