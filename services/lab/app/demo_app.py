from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

APP_VERSION = os.environ.get("APP_VERSION", "lab-demo-0.1.0")
LOG_PATH = Path(os.environ.get("LAB_LOG_PATH", "/data/logs/requests.jsonl"))
_LOG_LOCK = threading.Lock()

app = Flask(__name__)


def _write_log(record: dict[str, Any]) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    with _LOG_LOCK:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(line)


def _label() -> str:
    return request.headers.get("X-Lab-Label", "benign")


@app.after_request
def log_request(response: Response) -> Response:
    _write_log(
        {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": request.headers.get("X-Lab-Run-ID", "manual"),
            "app_version": APP_VERSION,
            "src_ip": request.headers.get("X-Lab-Client-IP")
            or request.headers.get("X-Forwarded-For", request.remote_addr or "127.0.0.1")
            .split(",")[0]
            .strip(),
            "method": request.method,
            "path": request.path,
            "query": request.query_string.decode("utf-8", errors="replace"),
            "status": response.status_code,
            "size": response.calculate_content_length() or 0,
            "user_agent": request.headers.get("User-Agent", ""),
            "session_id": request.headers.get("X-Lab-Session", ""),
            "label": _label(),
        }
    )
    return response


@app.get("/health")
def health() -> Any:
    return jsonify({"status": "ok", "app_version": APP_VERSION})


@app.route("/search")
def search() -> Any:
    query = request.args.get("q", "").lower()
    if any(token in query for token in ("' or ", "union select", "--")):
        return jsonify({"error": "rejected query"}), 400
    return jsonify({"results": [], "query": request.args.get("q", "")})


@app.post("/login")
def login() -> Any:
    body = request.get_json(silent=True) or request.form.to_dict()
    username = str(body.get("username", ""))
    password = str(body.get("password", ""))
    if username == "demo" and password == "lab-password":
        return jsonify({"status": "ok"})
    return jsonify({"error": "invalid credentials"}), 401


@app.get("/files/<path:name>")
def files(name: str) -> Any:
    if ".." in name or name.startswith("/"):
        return jsonify({"error": "invalid path"}), 403
    return jsonify({"file": name, "content": "lab fixture"})


@app.errorhandler(404)
def not_found(_error: Any) -> Any:
    return jsonify({"error": "not found"}), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8200")))
