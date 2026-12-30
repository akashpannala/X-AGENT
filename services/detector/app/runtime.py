from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from .scorer import load_scorer
from .windows import build_live_windows

logger = logging.getLogger("cyberguardian.detector")


def _request(
    url: str,
    token: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> Any:
    headers = {"X-Service-Token": token}
    data = None
    method = "GET"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
        method = "POST"
    request = urllib.request.Request(
        url, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API call failed ({exc.code}): {detail}") from exc


def _post(url: str, token: str, payload: dict[str, Any], timeout: float = 15.0) -> Any:
    return _request(url, token, payload, timeout=timeout)


def _get(url: str, token: str, timeout: float = 15.0) -> Any:
    return _request(url, token, None, timeout=timeout)


def alert_id_for(row: dict[str, Any]) -> str:
    key = (
        f"{row.get('project_id', '')}:{row.get('src_ip', '')}:"
        f"{row.get('ts', '')}:{row.get('window_seconds', '')}"
    )
    return sha256(key.encode("utf-8")).hexdigest()[:32]


def alert_payload(alert: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_id": alert.get("project_id", ""),
        "alert_id": alert_id_for(alert),
        "ts": alert.get("ts"),
        "src_ip": alert.get("src_ip", ""),
        "predicted_class": alert.get("predicted_class", "unknown"),
        "confidence": float(alert.get("score", 0.0)),
        "window": alert.get("window", {}),
        "top_features": alert.get("top_features", []),
        "endpoints": alert.get("endpoints", []),
        "app_version": alert.get("app_version", ""),
        "model_versions": alert.get("model_versions", {}),
        "auto_banned": bool(alert.get("auto_banned", False)),
        "status": alert.get("status", "alert_posted"),
    }


def process_window(
    row: dict[str, Any],
    scorer: Any,
    api_url: str,
    service_token: str,
) -> dict[str, Any] | None:
    project_id = str(row.get("project_id") or "")
    if not project_id:
        logger.warning("Detector window is missing project_id")
        return None
    try:
        scored = scorer.score(row)
    except Exception as exc:
        logger.warning("Scorer failed for project %s: %s", project_id, exc)
        return None
    predicted_class = str(scored.get("predicted_class", "benign"))
    if predicted_class in {"benign", "unknown", ""}:
        return None
    window_keys = (
        "window_seconds",
        "requests",
        "rate",
        "4xx_share",
        "failed_logins",
        "distinct_paths",
        "sensitive_paths",
    )
    alert = {
        **row,
        **scored,
        "project_id": project_id,
        "score": scored.get("score", 0.0),
        "window": {key: row.get(key) for key in window_keys},
    }
    alert_id = alert_id_for(alert)
    try:
        decision = _post(
            f"{api_url.rstrip('/')}/internal/enforcement/decision",
            service_token,
            {
                "project_id": project_id,
                "ip": row.get("src_ip", ""),
                "score": float(scored.get("score", 0.0)),
                "predicted_class": scored.get("predicted_class", "unknown"),
                "alert_id": alert_id,
            },
        )
    except Exception as exc:
        logger.warning("Enforcement decision failed for project %s: %s", project_id, exc)
        decision = {}
    alert["auto_banned"] = bool(
        decision.get("auto_banned", decision.get("banned", False))
    )
    alert["status"] = "auto_banned" if alert["auto_banned"] else "alert_posted"
    try:
        response = _post(
            f"{api_url.rstrip('/')}/alerts", service_token, alert_payload(alert)
        )
    except Exception as exc:
        logger.warning("Failed to post alert for project %s: %s", project_id, exc)
        return None
    posted_alert_id = response.get("alert_id") if isinstance(response, dict) else None
    return {
        "project_id": project_id,
        "alert_id": posted_alert_id or alert_id,
        "score": scored,
        "enforcement": decision,
    }


def _runtime_logs_from_api(
    api_url: str,
    token: str,
    since: datetime,
    *,
    limit: int = 500,
) -> list[dict[str, Any]]:
    logs: list[dict[str, Any]] = []
    cursor_ts: str | None = None
    cursor_id: str | None = None
    for _ in range(1000):
        params: dict[str, Any] = {
            "since": since.isoformat(),
            "limit": limit,
        }
        if cursor_ts is not None and cursor_id is not None:
            params["cursor_ts"] = cursor_ts
            params["cursor_id"] = cursor_id
        query = urllib.parse.urlencode(params)
        batch = _get(
            f"{api_url.rstrip('/')}/internal/telemetry/runtime-logs?{query}",
            token,
        )
        if not isinstance(batch, list) or not batch:
            break
        logs.extend(batch)
        if len(batch) < limit:
            break
        last = batch[-1]
        cursor_ts = last.get("ts")
        cursor_id = last.get("id")
        if not cursor_ts or not cursor_id:
            break
    return logs


def run_once(
    feature_file: str | Path,
    api_url: str,
    service_token: str | None = None,
    project_id: str | None = None,
) -> list[dict[str, Any]]:
    scorer = load_scorer()
    token = service_token or os.environ.get("SERVICE_TOKEN", "")
    path = Path(feature_file)
    if not path.exists():
        return []
    results: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if project_id and not row.get("project_id"):
            row["project_id"] = project_id
        result = process_window(row, scorer, api_url, token)
        if result is not None:
            results.append(result)
    return results


def run_once_from_api(
    api_url: str,
    service_token: str | None = None,
    lookback_seconds: int = 300,
) -> list[dict[str, Any]]:
    scorer = load_scorer()
    token = service_token or os.environ.get("SERVICE_TOKEN", "")
    since = datetime.now(timezone.utc) - timedelta(seconds=lookback_seconds)
    logs = _runtime_logs_from_api(api_url, token, since)
    results: list[dict[str, Any]] = []
    for row in build_live_windows(logs):
        result = process_window(row, scorer, api_url, token)
        if result is not None:
            results.append(result)
    return results


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    source = os.environ.get("DETECTOR_SOURCE", "api").strip().lower()
    feature_file = os.environ.get("DETECTOR_FEATURE_FILE", "/data/windows.jsonl")
    project_id = os.environ.get("DETECTOR_PROJECT_ID") or None
    api_url = os.environ.get("DETECTOR_API_URL", "http://api:8000")
    interval = int(os.environ.get("DETECTOR_POLL_SECONDS", "30"))
    lookback = int(os.environ.get("DETECTOR_LOOKBACK_SECONDS", "300"))
    while True:
        try:
            if source == "file":
                run_once(feature_file, api_url, project_id=project_id)
            else:
                run_once_from_api(api_url, lookback_seconds=lookback)
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"detector: {exc}", file=sys.stderr, flush=True)
            if "--once" in args:
                return 1
        if "--once" in args:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
