from __future__ import annotations

import pytest

from app import runtime
from app.windows import build_live_windows


class AttackScorer:
    def score(self, row: dict) -> dict:
        return {
            "score": 0.97,
            "predicted_class": "brute_force",
            "auto_ban": True,
        }


def _log(**overrides: object) -> dict:
    row = {
        "project_id": "project-1",
        "src_ip": "203.0.113.9",
        "ts": "2026-12-07T10:00:00Z",
        "method": "POST",
        "path": "/login",
        "status": 401,
        "app_version": "demo-1.0.0",
    }
    row.update(overrides)
    return row


def test_build_live_windows_keeps_projects_separate_and_computes_features() -> None:
    rows = build_live_windows(
        [
            _log(),
            _log(
                ts="2026-12-07T10:00:01Z",
                path="/admin",
                status=403,
            ),
            _log(project_id="project-2", src_ip="203.0.113.10"),
            _log(src_ip="", path="/ignored"),
        ],
        windows=(60,),
    )
    assert len(rows) == 2
    project_one = next(row for row in rows if row["project_id"] == "project-1")
    assert project_one["src_ip"] == "203.0.113.9"
    assert project_one["window_seconds"] == 60
    assert project_one["requests"] == 2
    assert project_one["failed_logins"] == 1
    assert project_one["sensitive_paths"] == 1
    assert project_one["distinct_paths"] == 2


def test_process_window_posts_project_scoped_alert_and_decision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, token: str, payload: dict) -> dict:
        calls.append((url, payload))
        if url.endswith("/alerts"):
            return {"alert_id": "alert-1"}
        return {
            "project_id": payload["project_id"],
            "banned": True,
            "auto_banned": True,
        }

    monkeypatch.setattr(runtime, "_post", fake_post)
    row = build_live_windows([_log()], windows=(60,))[0]
    result = runtime.process_window(
        row, AttackScorer(), "http://api:8000", "service-token"
    )
    assert result is not None
    assert result["project_id"] == "project-1"
    assert result["alert_id"] == "alert-1"
    assert [url for url, _ in calls] == [
        "http://api:8000/internal/enforcement/decision",
        "http://api:8000/alerts",
    ]
    decision = calls[0][1]
    assert decision["project_id"] == "project-1"
    assert decision["alert_id"] == runtime.alert_id_for(row)
    alert = calls[1][1]
    assert alert["project_id"] == "project-1"
    assert alert["alert_id"] == runtime.alert_id_for(row)
    assert alert["src_ip"] == "203.0.113.9"
    assert alert["auto_banned"] is True
    assert alert["status"] == "auto_banned"


def test_process_window_requires_project_id() -> None:
    result = runtime.process_window(
        {"src_ip": "203.0.113.9", "requests": 1},
        AttackScorer(),
        "http://api:8000",
        "token",
    )
    assert result is None


def test_run_once_from_api_scores_runtime_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def fake_get(url: str, token: str) -> list[dict]:
        calls.append(url)
        return [_log()]

    def fake_post(url: str, token: str, payload: dict) -> dict:
        calls.append(url)
        if url.endswith("/alerts"):
            return {"alert_id": runtime.alert_id_for(payload)}
        return {"banned": True}

    monkeypatch.setattr(runtime, "_get", fake_get)
    monkeypatch.setattr(runtime, "_post", fake_post)
    monkeypatch.setattr(runtime, "load_scorer", lambda: AttackScorer())
    results = runtime.run_once_from_api(
        "http://api:8000", service_token="token", lookback_seconds=60
    )
    assert results
    assert calls[0].startswith("http://api:8000/internal/telemetry/runtime-logs?")
    assert results[0]["project_id"] == "project-1"


def test_runtime_logs_paginate_with_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = [
        [
            {"id": f"log-{index}", "ts": "2026-12-07T10:00:00Z"}
            for index in range(2)
        ],
        [{"id": "log-2", "ts": "2026-12-07T10:00:01Z"}],
    ]
    urls: list[str] = []

    def fake_get(url: str, token: str) -> list[dict]:
        urls.append(url)
        return pages[len(urls) - 1]

    monkeypatch.setattr(runtime, "_get", fake_get)
    from datetime import datetime, timezone

    rows = runtime._runtime_logs_from_api(
        "http://api:8000",
        "token",
        datetime(2026, 12, 7, tzinfo=timezone.utc),
        limit=2,
    )
    assert [row["id"] for row in rows] == ["log-0", "log-1", "log-2"]
    assert "cursor_ts=" in urls[1]
    assert "cursor_id=log-1" in urls[1]


def test_process_window_posts_not_auto_banned_when_denied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, token: str, payload: dict) -> dict:
        calls.append((url, payload))
        if url.endswith("/alerts"):
            return {"alert_id": "alert-1"}
        return {"project_id": payload["project_id"], "auto_banned": False}

    monkeypatch.setattr(runtime, "_post", fake_post)
    row = build_live_windows([_log()], windows=(60,))[0]
    result = runtime.process_window(
        row, AttackScorer(), "http://api:8000", "service-token"
    )
    assert result is not None
    assert calls[1][1]["auto_banned"] is False
    assert calls[1][1]["status"] == "alert_posted"
