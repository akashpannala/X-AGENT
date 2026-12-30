from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import threading
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import configure, get_session
from .routes import (
    alerts,
    auth,
    enforcement,
    github_app,
    internal,
    journal,
    memory,
    observability,
    projects,
    reports,
    reviews,
    snapshots,
)
from .routes.enforcement import expire_stale_bans
from .routes.observability import purge_expired_logs


_PURGE_INTERVAL_SECONDS = 300  # 5 minutes


def _purge_loop() -> None:
    """Background thread that periodically purges expired runtime logs."""
    while True:
        time.sleep(_PURGE_INTERVAL_SECONDS)
        try:
            with next(get_session()) as session:
                purge_expired_logs(session)
                expire_stale_bans(session)
        except Exception:
            pass  # never let the purge thread crash


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure(settings.database_url)
    # Start background purge thread for expired runtime logs
    purge_thread = threading.Thread(target=_purge_loop, daemon=True)
    purge_thread.start()
    yield


app = FastAPI(title="CyberGuardian API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(alerts.router)
app.include_router(snapshots.router)
app.include_router(journal.router)
app.include_router(projects.router)
app.include_router(github_app.router)
app.include_router(observability.router)
app.include_router(reviews.router)
app.include_router(reports.router)
app.include_router(enforcement.router)
app.include_router(memory.router)
app.include_router(internal.router)
app.include_router(observability.internal_router)
app.include_router(reports.internal_router)
app.include_router(enforcement.internal_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
