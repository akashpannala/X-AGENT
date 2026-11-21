from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .scorer import load_scorer


def _post(url: str, token: str, payload: dict[str, Any], timeout: float = 15.0) -> Any:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Service-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API call failed ({exc.code}): {detail}") from exc


def alert_payload(alert: dict[str, Any]) -> dict[str, Any]:
    return {
        "src_ip": alert.get("src_ip", ""),
        "predicted_class": alert.get("predicted_class", "unknown"),
        "confidence": float(alert.get("score", 0.0)),
        "window": alert.get("window", {}),
        "top_features": alert.get("top_features", []),
        "endpoints": alert.get("endpoints", []),
        "app_version": alert.get("app_version", ""),
        "model_versions": alert.get("model_versions", {}),
        "auto_banned": bool(alert.get("auto_ban", False)),
        "status": "alert_posted",
    }


def process_window(
    row: dict[str, Any],
    scorer: Any,
    api_url: str,
    service_token: str,
) -> dict[str, Any] | None:
    scored = scorer.score(row)
    attack = scored.get("predicted_class") not in {"benign", "unknown", "unknown_anomaly"}
    if not attack:
        return None
    alert = {
        **row,
        **scored,
        "score": scored.get("score", 0.0),
        "window": {key: row.get(key) for key in ("window_seconds", "requests", "rate", "4xx_share", "failed_logins", "distinct_paths", "sensitive_paths")},
    }
    alert_id = None
    response = _post(f"{api_url.rstrip('/')}/alerts", service_token, alert_payload(alert))
    if isinstance(response, dict):
        alert_id = response.get("alert_id")
    decision = _post(
        f"{api_url.rstrip('/')}/internal/enforcement/decision",
        service_token,
        {
            "ip": row.get("src_ip", ""),
            "score": float(scored.get("score", 0.0)),
            "predicted_class": scored.get("predicted_class", "unknown"),
            "alert_id": alert_id,
        },
    )
    return {"alert_id": alert_id, "score": scored, "enforcement": decision}


def run_once(
    feature_file: str | Path,
    api_url: str,
    service_token: str | None = None,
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
        result = process_window(row, scorer, api_url, token)
        if result is not None:
            results.append(result)
    return results


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    feature_file = os.environ.get("DETECTOR_FEATURE_FILE", "/data/windows.jsonl")
    api_url = os.environ.get("DETECTOR_API_URL", "http://api:8000")
    interval = int(os.environ.get("DETECTOR_POLL_SECONDS", "30"))
    while True:
        try:
            run_once(feature_file, api_url)
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"detector: {exc}", file=sys.stderr, flush=True)
            if "--once" in args:
                return 1
        if "--once" in args:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
