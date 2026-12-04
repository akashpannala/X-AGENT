"""HTTP writer for snapshots and journal entries (the API is the only DB writer)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class ApiWriter:
    def __init__(
        self,
        base_url: str | None = None,
        service_token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("CYBERGUARDIAN_API_URL", "")).rstrip("/")
        self.service_token = service_token or os.environ.get(
            "CYBERGUARDIAN_SERVICE_TOKEN", ""
        )
        self.timeout = timeout
        if not self.base_url or not self.service_token:
            raise ValueError(
                "API URL and service token are required (or set "
                "CYBERGUARDIAN_API_URL and CYBERGUARDIAN_SERVICE_TOKEN)."
            )

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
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
            raise RuntimeError(f"API {path} failed ({exc.code}): {detail}") from exc

    @staticmethod
    def _require_project(payload: dict[str, Any]) -> None:
        if not str(payload.get("project_id") or "").strip():
            raise ValueError("project_id is required in snapshot and journal payloads")

    def post_snapshot(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_project(payload)
        return self._post("/snapshots", payload)

    def post_journal(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_project(payload)
        return self._post("/journal", payload)
