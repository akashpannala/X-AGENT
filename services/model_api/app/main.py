from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MODEL_API_", env_file=".env", extra="ignore"
    )

    mode: str = "stub"
    token: str = ""
    left_shift_model: str = ""
    agents_model: str = ""
    detector_model: str = ""


def get_settings() -> Settings:
    return Settings()


def require_token(
    x_service_token: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    if settings.token and (
        not x_service_token or not hmac.compare_digest(x_service_token, settings.token)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid service token"
        )
    return "service"


class FunctionIn(BaseModel):
    path: str = ""
    line: int = 0
    function: str = ""
    source: str


class ReviewIn(BaseModel):
    function: FunctionIn | None = None
    source: str | None = None
    repo: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class ReportIn(BaseModel):
    alert: dict[str, Any]
    events: list[dict[str, Any]] = Field(default_factory=list)
    memory: list[dict[str, Any]] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)


class ScoreIn(BaseModel):
    ip: str
    features: dict[str, Any] = Field(default_factory=dict)
    app_version: str = ""


app = FastAPI(title="CyberGuardian Model API", version="0.1.0")


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    return {"status": "ok", "mode": settings.mode}


@app.post("/v1/left-shift/review")
def left_shift_review(
    _body: ReviewIn,
    _service: Annotated[str, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if settings.mode != "stub":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                "real left-shift model is not bundled; configure a real reviewer "
                "extension or set MODEL_API_MODE=stub"
            ),
        )
    return {
        "finding": None,
        "model": settings.left_shift_model or "stub-left-shift",
        "mode": "stub",
    }


@app.post("/v1/agents/report")
def agents_report(
    _body: ReportIn,
    _service: Annotated[str, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if settings.mode != "stub":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="real agents model is not bundled; set MODEL_API_MODE=stub",
        )
    return {
        "report": None,
        "status": "stub_no_report",
        "model": settings.agents_model or "stub-agents",
        "mode": "stub",
    }


@app.post("/v1/detector/score")
def detector_score(
    _body: ScoreIn,
    _service: Annotated[str, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if settings.mode != "stub":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="real detector artifact is not bundled; set MODEL_API_MODE=stub",
        )
    return {
        "score": 0.0,
        "predicted_class": "benign",
        "auto_ban": False,
        "model": settings.detector_model or "stub-detector",
        "mode": "stub",
    }
