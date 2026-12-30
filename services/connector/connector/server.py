"""GitHub App webhook server and targeted connector queue."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response, status

from .poller import Poller
from .settings import Settings

PULL_REQUEST_ACTIONS = {"opened", "synchronize", "reopened"}
INSTALLATION_ACTIONS = {"deleted", "suspend", "unsuspend"}

WEBHOOK_RATE_LIMIT_MAX = 60
WEBHOOK_RATE_LIMIT_WINDOW = 60.0


class RateLimiter:
    """Sliding window rate limiter for webhook requests."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            for existing_key in list(self._requests):
                kept = [t for t in self._requests[existing_key] if t > cutoff]
                if kept:
                    self._requests[existing_key] = kept
                else:
                    del self._requests[existing_key]
            requests = self._requests.get(key, [])
            if len(requests) >= self.max_requests:
                return False
            requests.append(now)
            self._requests[key] = requests
            return True


_webhook_rate_limiter = RateLimiter(WEBHOOK_RATE_LIMIT_MAX, WEBHOOK_RATE_LIMIT_WINDOW)


class TriggerWorker:
    """Serializes targeted poll and installation-state events."""

    def __init__(self, poller: Poller) -> None:
        self.poller = poller
        self._pending: deque[tuple[str, dict[str, Any]]] = deque()
        self._keys: set[str] = set()
        self._condition = threading.Condition()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def trigger(self, item: dict[str, Any]) -> bool:
        key = json.dumps(item, sort_keys=True)
        with self._condition:
            if key in self._keys:
                return False
            self._keys.add(key)
            self._pending.append((key, item))
            self._condition.notify()
        return True

    def replay_unprocessed(self, api: Any) -> int:
        """Fetch unprocessed webhook events from the API and queue them."""
        events = api.list_unprocessed_webhook_events()
        count = 0
        for event in events:
            payload = event.get("payload")
            payload = dict(payload) if isinstance(payload, dict) else {}
            if "kind" in payload or "installation_id" in payload:
                item = payload
                item.setdefault("kind", event.get("kind", ""))
                item.setdefault("installation_id", event.get("installation_id"))
                item.setdefault("repository_id", event.get("repository_id"))
            else:
                item = {
                    "kind": event.get("kind", ""),
                    "installation_id": event.get("installation_id"),
                    "repository_id": event.get("repository_id"),
                    **payload,
                }
            item["_webhook_event_id"] = event.get("id")
            if self.trigger(item):
                count += 1
        return count

    def _next(self) -> dict[str, Any]:
        with self._condition:
            while not self._pending:
                self._condition.wait()
            key, item = self._pending.popleft()
            self._keys.discard(key)
            return item

    def _run(self) -> None:
        while True:
            item = self._next()
            try:
                self._dispatch(item)
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                print(f"connector: webhook handling failed: {exc}", flush=True)

    def _dispatch(self, item: dict[str, Any]) -> None:
        api = getattr(self.poller, "api", None)
        kind = item.get("kind")
        event_id = item.get("_webhook_event_id")
        if kind == "poll":
            if api is None:
                return
            connection = api.lookup_connection(
                int(item["installation_id"]), int(item["repository_id"])
            )
            if not connection or not connection.get("enabled"):
                if event_id:
                    api.mark_webhook_event_processed(event_id)
                return
            errors = self.poller.run_once(
                force=True, connection_id=str(connection["id"])
            )
            for error in errors:
                print(f"connector: {error}", flush=True)
            if event_id:
                api.mark_webhook_event_processed(event_id)
        elif kind == "installation_state":
            if api is None:
                return
            api.set_installation_state(
                int(item["installation_id"]),
                enabled=bool(item.get("enabled")),
                error=item.get("error"),
                clear_mapping=bool(item.get("clear_mapping")),
            )
            if event_id:
                api.mark_webhook_event_processed(event_id)
        elif kind == "repository_removed":
            if api is None:
                return
            connection = api.lookup_connection(
                int(item["installation_id"]), int(item["repository_id"])
            )
            if not connection:
                if event_id:
                    api.mark_webhook_event_processed(event_id)
                return
            name = item.get("full_name") or item["repository_id"]
            api.disable_connection(
                str(connection["project_id"]),
                str(connection["id"]),
                f"Repository {name} was removed from the GitHub App installation",
            )
            if event_id:
                api.mark_webhook_event_processed(event_id)


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _event_items(event: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    if event == "ping":
        return []
    if event == "pull_request":
        action = payload.get("action")
        merged = bool((payload.get("pull_request") or {}).get("merged"))
        if action not in PULL_REQUEST_ACTIONS and not (
            action == "closed" and merged
        ):
            return []
        installation = payload.get("installation") or {}
        repository = payload.get("repository") or {}
        installation_id = _as_int(installation.get("id"))
        repository_id = _as_int(repository.get("id"))
        if installation_id is None or repository_id is None:
            return []
        return [
            {
                "kind": "poll",
                "installation_id": installation_id,
                "repository_id": repository_id,
            }
        ]
    if event == "installation" and payload.get("action") in INSTALLATION_ACTIONS:
        installation = payload.get("installation") or {}
        installation_id = _as_int(installation.get("id"))
        if installation_id is None:
            return []
        action = payload.get("action")
        if action == "deleted":
            return [
                {
                    "kind": "installation_state",
                    "installation_id": installation_id,
                    "enabled": False,
                    "error": "GitHub App was uninstalled",
                    "clear_mapping": True,
                }
            ]
        if action == "suspend":
            return [
                {
                    "kind": "installation_state",
                    "installation_id": installation_id,
                    "enabled": False,
                    "error": "GitHub App installation is suspended",
                    "clear_mapping": False,
                }
            ]
        return [
            {
                "kind": "installation_state",
                "installation_id": installation_id,
                "enabled": True,
                "error": None,
                "clear_mapping": False,
            }
        ]
    if (
        event == "installation_repositories"
        and payload.get("action") == "removed"
    ):
        installation = payload.get("installation") or {}
        installation_id = _as_int(installation.get("id"))
        if installation_id is None:
            return []
        items: list[dict[str, Any]] = []
        for repository in payload.get("repositories_removed") or []:
            repository_id = _as_int(repository.get("id"))
            if repository_id is None:
                continue
            items.append(
                {
                    "kind": "repository_removed",
                    "installation_id": installation_id,
                    "repository_id": repository_id,
                    "full_name": repository.get("full_name"),
                }
            )
        return items
    return []


def _verify_signature(secret: str, body: bytes, signature: str | None) -> None:
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App webhook secret is not configured",
        )
    if not signature or not signature.startswith("sha256="):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid webhook signature",
        )
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid webhook signature",
        )


def create_app(
    settings: Settings, poller: Poller, worker: TriggerWorker | None = None
) -> FastAPI:
    worker = worker or TriggerWorker(poller)
    app = FastAPI(title="CyberGuardian Connector", version="1.0.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/github/webhook")
    async def github_webhook(
        request: Request,
        response: Response,
        x_hub_signature_256: str | None = Header(default=None),
        x_github_event: str | None = Header(default=None),
        x_github_delivery: str | None = Header(default=None),
    ) -> dict[str, str]:
        client_ip = request.headers.get("x-real-ip", "").strip() or (
            request.client.host if request.client else "unknown"
        )
        if not _webhook_rate_limiter.is_allowed(client_ip):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="webhook rate limit exceeded",
            )
        body = await request.body()
        _verify_signature(
            settings.github_app_webhook_secret, body, x_hub_signature_256
        )
        try:
            payload = json.loads(body or b"{}")
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="invalid webhook JSON",
            ) from exc
        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="invalid webhook payload",
            )
        event = x_github_event or ""
        if event == "ping":
            return {"status": "pong"}
        items = _event_items(event, payload)
        if not items:
            return {"status": "ignored"}

        # Persist events to database via API for crash recovery
        api = getattr(poller, "api", None)
        if api is not None:
            delivery = (x_github_delivery or "").strip() or uuid.uuid4().hex
            for index, item in enumerate(items):
                event_id = f"{delivery}:{index}"
                try:
                    api.create_webhook_event(
                        event_id=event_id,
                        kind=item.get("kind", ""),
                        installation_id=item.get("installation_id"),
                        repository_id=item.get("repository_id"),
                        payload=item,
                    )
                    item["_webhook_event_id"] = event_id
                except Exception as exc:
                    print(f"connector: failed to persist webhook event: {exc}", flush=True)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="failed to persist webhook event",
                    ) from exc

        queued = [worker.trigger(item) for item in items]
        response.status_code = status.HTTP_202_ACCEPTED
        return {
            "status": "queued" if any(queued) else "already_queued"
        }

    return app


def serve(settings: Settings, poller: Poller) -> None:
    import logging
    import uvicorn

    worker = TriggerWorker(poller)
    # Replay unprocessed webhook events from previous runs
    api = getattr(poller, "api", None)
    if api is not None:
        try:
            replayed = worker.replay_unprocessed(api)
            if replayed:
                logging.getLogger("cyberguardian.connector").info(
                    "Replayed %d unprocessed webhook events", replayed
                )
        except Exception as exc:
            logging.getLogger("cyberguardian.connector").warning(
                "Failed to replay webhook events: %s", exc
            )
    app = create_app(settings, poller, worker)
    uvicorn.run(app, host=settings.http_host, port=settings.http_port, log_level="info")
