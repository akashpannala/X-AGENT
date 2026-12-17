from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import configure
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


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure(settings.database_url)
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
