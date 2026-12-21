from __future__ import annotations

import hmac
import os
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from .scorer import load_scorer

app = FastAPI(title="CyberGuardian Detector", version="0.1.0")
_scorer = load_scorer()


def require_service_token(
    x_service_token: Annotated[str | None, Header()] = None,
) -> None:
    expected = os.environ.get("DETECTOR_SERVICE_TOKEN", "")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="DETECTOR_SERVICE_TOKEN is not configured",
        )
    if not x_service_token or not hmac.compare_digest(x_service_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid service token",
        )


class ScoreIn(BaseModel):
    src_ip: str = ""
    features: dict[str, Any] = Field(default_factory=dict)
    app_version: str = ""
    window: dict[str, Any] = Field(default_factory=dict)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": getattr(_scorer, "mode", "remote")}


@app.post("/v1/score")
def score(
    body: ScoreIn,
    _service: Annotated[None, Depends(require_service_token)],
) -> dict[str, Any]:
    row = {**body.features, **body.window, "src_ip": body.src_ip, "app_version": body.app_version}
    return _scorer.score(row)
