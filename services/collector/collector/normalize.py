from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
from urllib.parse import urlsplit


def _first(data: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None


def _parse_ts(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        numeric = float(value)
        if numeric < 10_000_000_000:
            numeric *= 1000
        return datetime.fromtimestamp(numeric / 1000, tz=timezone.utc)
    if isinstance(value, str):
        try:
            numeric = float(value)
        except ValueError:
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        return _parse_ts(numeric)
    return None


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _unwrap(record: dict[str, Any]) -> dict[str, Any]:
    if record.get("type") in {"log", "request", "invocation"} and isinstance(
        record.get("data"), dict
    ):
        return record["data"]
    return record


def normalize_vercel_record(record: dict[str, Any]) -> dict[str, Any] | None:
    data = _unwrap(record)
    if data.get("source") == "delimiter" and data.get("level") == "error":
        return None
    message = data.get("message")
    structured: dict[str, Any] = {}
    if isinstance(message, dict):
        structured = message
    elif isinstance(message, str) and message.strip().startswith("{"):
        try:
            parsed = json.loads(message)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            structured = parsed
    if not structured:
        return None

    src_ip = _first(structured, ("src_ip", "client_ip", "ip"))
    if not isinstance(src_ip, str) or not src_ip.strip():
        return None
    raw_path = _first(structured, ("path", "request_path")) or data.get("requestPath")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    raw_path = raw_path.strip()
    parsed_path = urlsplit(raw_path)
    path = parsed_path.path or raw_path
    query = _first(structured, ("query", "query_string"))
    if not query:
        query = parsed_path.query or ""

    ts = _parse_ts(
        _first(data, ("timestampInMs", "timestamp", "time"))
        or _first(structured, ("ts", "timestamp", "time"))
    )
    if ts is None:
        return None

    method = str(
        _first(structured, ("method", "request_method"))
        or data.get("requestMethod")
        or ""
    ).upper()
    status = _int_or_none(
        _first(structured, ("status", "status_code", "response_status"))
        or data.get("responseStatusCode")
    )
    size = _int_or_none(
        _first(structured, ("size", "response_size", "bytes", "content_length"))
    )
    duration_ms = _float_or_none(
        _first(structured, ("duration_ms", "duration", "latency_ms"))
    )
    user_agent = _first(structured, ("user_agent", "http_user_agent"))
    session_id = _first(structured, ("session_id", "session"))
    app_version = _first(structured, ("app_version", "version"))
    row_id = _first(data, ("rowId", "row_id", "id"))
    source_id = str(row_id) if row_id else sha256(
        json.dumps(record, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:32]
    return {
        "ts": ts.isoformat(),
        "src_ip": src_ip.strip(),
        "method": method[:16] if method else None,
        "path": path,
        "query": str(query),
        "status": status,
        "size": size,
        "duration_ms": duration_ms,
        "user_agent": str(user_agent) if user_agent else None,
        "session_id": str(session_id)[:128] if session_id else None,
        "app_version": str(app_version)[:128] if app_version else None,
        "source": "vercel",
        "source_id": source_id[:128],
        "raw": record,
    }
