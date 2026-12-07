from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

WINDOW_SECONDS = (10, 60, 300)
BRUTE_FORCE_PATH = "/login"
SENSITIVE_PATHS = {"/admin", "/.env", "/debug", "/server-status"}


def _parse_ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("runtime log needs ts")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _normalize_log(raw: dict[str, Any]) -> dict[str, Any] | None:
    project_id = str(raw.get("project_id") or "")
    src_ip = str(raw.get("src_ip") or "")
    if not project_id or not src_ip:
        return None
    return {
        "project_id": project_id,
        "ts": _parse_ts(raw.get("ts")),
        "src_ip": src_ip,
        "method": str(raw.get("method") or "").upper(),
        "path": str(raw.get("path") or ""),
        "status": int(raw.get("status") or 0),
        "app_version": str(raw.get("app_version") or ""),
    }


def _window_features(events: list[dict[str, Any]], seconds: int) -> dict[str, Any]:
    statuses = [event["status"] for event in events]
    failures = sum(1 for status in statuses if status >= 400)
    failed_logins = sum(
        1
        for event in events
        if event["path"].startswith(BRUTE_FORCE_PATH) and event["status"] >= 400
    )
    sensitive = sum(1 for event in events if event["path"] in SENSITIVE_PATHS)
    return {
        "window_seconds": seconds,
        "requests": len(events),
        "rate": len(events) / seconds,
        "4xx_share": failures / len(events) if events else 0.0,
        "failed_logins": failed_logins,
        "distinct_paths": len({event["path"] for event in events}),
        "sensitive_paths": sensitive,
    }


def build_live_windows(
    logs: list[dict[str, Any]], windows: tuple[int, ...] = WINDOW_SECONDS
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for raw in logs:
        event = _normalize_log(raw)
        if event is not None:
            grouped[(event["project_id"], event["src_ip"])].append(event)

    rows: list[dict[str, Any]] = []
    for (project_id, src_ip), events in sorted(grouped.items()):
        ordered = sorted(events, key=lambda item: item["ts"])
        end = ordered[-1]["ts"]
        for seconds in windows:
            start = end - timedelta(seconds=seconds)
            window = [event for event in ordered if start < event["ts"] <= end]
            if not window:
                continue
            latest = window[-1]
            rows.append(
                {
                    "project_id": project_id,
                    "ts": end.isoformat(),
                    "src_ip": src_ip,
                    "app_version": latest["app_version"],
                    "method": latest["method"],
                    "path": latest["path"],
                    "status": latest["status"],
                    **_window_features(window, seconds),
                }
            )
    return rows
