"""Internal trigger server so GitHub Actions can request a poll on demand."""

from __future__ import annotations

import hmac
import queue
import threading
from typing import Any

from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from .poller import Poller
from .settings import Settings


class TriggerIn(BaseModel):
    repo: str | None = None
    pr_number: int | None = None


class TriggerWorker:
    """Coalescing background worker: one poll at a time, latest event wins."""

    def __init__(self, poller: Poller) -> None:
        self.poller = poller
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=1)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def trigger(self, payload: dict[str, Any] | None = None) -> bool:
        try:
            self._queue.put_nowait(payload or {})
            return True
        except queue.Full:
            return False

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            try:
                errors = self.poller.run_once(force=True)
                for error in errors:
                    print(f"connector: {error}", flush=True)
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                print(f"connector: trigger failed: {exc}", flush=True)


def create_app(settings: Settings, poller: Poller) -> FastAPI:
    worker = TriggerWorker(poller)
    app = FastAPI(title="CyberGuardian Connector", version="1.0.0")

    def check_token(token: str | None) -> None:
        expected = settings.service_token
        if not expected or not token or not hmac.compare_digest(token, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="unauthorized",
            )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/trigger", status_code=status.HTTP_202_ACCEPTED)
    def trigger(
        body: TriggerIn,
        x_service_token: str | None = Header(default=None),
    ) -> dict[str, str]:
        check_token(x_service_token)
        queued = worker.trigger(body.model_dump())
        return {"status": "queued" if queued else "already_queued"}

    return app


def serve(settings: Settings, poller: Poller) -> None:
    import uvicorn

    app = create_app(settings, poller)
    uvicorn.run(app, host=settings.http_host, port=settings.http_port, log_level="info")
