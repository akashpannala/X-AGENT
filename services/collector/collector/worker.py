from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .api import ApiClient
from .crypto import decrypt_token
from .firewall import sync_project_bans
from .normalize import normalize_vercel_record
from .settings import Settings
from .vercel import VercelClient


class Collector:
    def __init__(
        self,
        settings: Settings,
        api: ApiClient,
        *,
        vercel_factory: Any = VercelClient,
        now: Any = None,
    ) -> None:
        self.settings = settings
        self.api = api
        self.vercel_factory = vercel_factory
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _records_for(
        self, client: VercelClient, project: dict[str, Any]
    ) -> list[dict[str, Any]]:
        project_id = str(project["vercel_project_id"])
        team_id = project.get("vercel_team_id")
        if self.settings.vercel_mode == "history":
            end = self._now()
            start = end - timedelta(
                seconds=self.settings.history_lookback_seconds
            )
            return client.history_events(project_id, team_id, start, end)
        deployment_id = client.latest_deployment(project_id, team_id)
        if not deployment_id:
            return []
        return client.stream_runtime_logs(project_id, str(deployment_id), team_id)

    def run_once(self) -> list[str]:
        errors: list[str] = []
        for project in self.api.projects():
            project_id = str(project.get("id") or "")
            ciphertext = project.get("vercel_token_ciphertext")
            vercel_project_id = project.get("vercel_project_id")
            if not project_id or not ciphertext or not vercel_project_id:
                continue
            try:
                token = decrypt_token(ciphertext, self.settings.shared_secret)
                client = self.vercel_factory(
                    token,
                    self.settings.vercel_api_url,
                    timeout=self.settings.vercel_timeout,
                    stream_seconds=self.settings.stream_seconds,
                    max_lines=self.settings.max_lines,
                )
            except Exception as exc:  # noqa: BLE001 - isolate failures per project
                message = str(exc)[:1000] or exc.__class__.__name__
                errors.append(f"{project_id}: {message}")
                try:
                    self.api.set_status(project_id, message)
                except Exception as status_exc:  # noqa: BLE001
                    errors.append(f"{project_id}: status update failed: {status_exc}")
                continue

            try:
                records = self._records_for(client, project)
                events = [
                    normalized
                    for record in records
                    if (normalized := normalize_vercel_record(record)) is not None
                ]
                if events:
                    self.api.post_events(project_id, events)
                self.api.set_status(project_id, None)
            except Exception as exc:  # noqa: BLE001 - isolate failures per project
                message = str(exc)[:1000] or exc.__class__.__name__
                errors.append(f"{project_id}: {message}")
                try:
                    self.api.set_status(project_id, message)
                except Exception as status_exc:  # noqa: BLE001
                    errors.append(f"{project_id}: status update failed: {status_exc}")

            try:
                bans = self.api.bans(project_id)
                if bans:
                    errors.extend(
                        sync_project_bans(
                            self.settings,
                            self.api,
                            client,
                            project,
                            bans,
                            now=self._now(),
                        )
                    )
            except Exception as exc:  # noqa: BLE001 - isolate per-project failures
                errors.append(f"{project_id}: ban sync failed: {exc}")
        try:
            self.api.purge()
        except Exception as exc:  # noqa: BLE001 - retry on the next tick
            errors.append(f"purge failed: {exc}")
        return errors
