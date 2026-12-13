from __future__ import annotations

import json
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .features import entropy, is_login_path, is_sensitive_path

WINDOW_SECONDS = (10, 60, 300)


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


def _normalize_log(raw: dict[str, Any], *, require_project: bool) -> dict[str, Any] | None:
    project_id = str(raw.get("project_id") or "")
    src_ip = str(raw.get("src_ip") or "")
    if not src_ip or (require_project and not project_id):
        return None
    ts = _parse_ts(raw.get("ts"))
    path = str(raw.get("path") or "")
    query = str(raw.get("query") or "")
    method = str(raw.get("method") or "").upper()
    status = int(raw.get("status") or 0)
    return {
        "project_id": project_id,
        "run_id": str(raw.get("run_id") or "unknown"),
        "ts": ts,
        "ts_epoch": ts.timestamp(),
        "src_ip": src_ip,
        "method": method,
        "path": path,
        "query": query,
        "status": status,
        "size": int(raw.get("size") or 0),
        "duration_ms": float(raw.get("duration_ms") or 0.0),
        "user_agent": str(raw.get("user_agent") or ""),
        "session_id": str(raw.get("session_id") or ""),
        "app_version": str(raw.get("app_version") or ""),
        "label": str(raw.get("label") or ""),
        "path_len": len(path),
        "query_len": len(query),
        "path_entropy": entropy(path.lower()),
        "query_entropy": entropy(query.lower()),
        "sensitive": 1 if is_sensitive_path(path) else 0,
        "login": 1 if is_login_path(path) else 0,
        "failed_login": 1 if is_login_path(path) and status >= 400 else 0,
        "login_success": 1 if is_login_path(path) and 0 < status < 400 else 0,
    }


class _WindowState:
    def __init__(self) -> None:
        self.events: deque[dict[str, Any]] = deque()
        self.total = 0
        self.status_2xx = 0
        self.status_3xx = 0
        self.status_4xx = 0
        self.status_5xx = 0
        self.failed_logins = 0
        self.login_attempts = 0
        self.login_successes = 0
        self.sensitive = 0
        self.sum_size = 0
        self.sum_duration = 0.0
        self.max_duration = 0.0
        self.sum_path_len = 0
        self.sum_query_len = 0
        self.max_query_len = 0
        self.sum_path_entropy = 0.0
        self.sum_query_entropy = 0.0
        self.ips: Counter[str] = Counter()
        self.paths: Counter[str] = Counter()
        self.methods: Counter[str] = Counter()
        self.sessions: Counter[str] = Counter()
        self.user_agents: Counter[str] = Counter()
        self.login_ips: Counter[str] = Counter()

    def add(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        self.total += 1
        status = event["status"]
        if 200 <= status < 300:
            self.status_2xx += 1
        elif 300 <= status < 400:
            self.status_3xx += 1
        elif 400 <= status < 500:
            self.status_4xx += 1
        elif 500 <= status < 600:
            self.status_5xx += 1
        self.failed_logins += event["failed_login"]
        self.login_attempts += event["login"]
        self.login_successes += event["login_success"]
        self.sensitive += event["sensitive"]
        self.sum_size += event["size"]
        self.sum_duration += event["duration_ms"]
        self.max_duration = max(self.max_duration, event["duration_ms"])
        self.sum_path_len += event["path_len"]
        self.sum_query_len += event["query_len"]
        self.max_query_len = max(self.max_query_len, event["query_len"])
        self.sum_path_entropy += event["path_entropy"]
        self.sum_query_entropy += event["query_entropy"]
        self.ips[event["src_ip"]] += 1
        self.paths[event["path"]] += 1
        self.methods[event["method"]] += 1
        self.sessions[event["session_id"]] += 1
        self.user_agents[event["user_agent"]] += 1
        if event["login"]:
            self.login_ips[event["src_ip"]] += 1

    def _decrement(self, counter: Counter[str], key: str) -> None:
        value = counter.get(key, 0)
        if value <= 1:
            counter.pop(key, None)
        else:
            counter[key] = value - 1

    def remove(self) -> None:
        event = self.events.popleft()
        self.total -= 1
        status = event["status"]
        if 200 <= status < 300:
            self.status_2xx -= 1
        elif 300 <= status < 400:
            self.status_3xx -= 1
        elif 400 <= status < 500:
            self.status_4xx -= 1
        elif 500 <= status < 600:
            self.status_5xx -= 1
        self.failed_logins -= event["failed_login"]
        self.login_attempts -= event["login"]
        self.login_successes -= event["login_success"]
        self.sensitive -= event["sensitive"]
        self.sum_size -= event["size"]
        self.sum_duration -= event["duration_ms"]
        if event["duration_ms"] == self.max_duration:
            self.max_duration = max((item["duration_ms"] for item in self.events), default=0.0)
        self.sum_path_len -= event["path_len"]
        self.sum_query_len -= event["query_len"]
        if event["query_len"] == self.max_query_len:
            self.max_query_len = max((item["query_len"] for item in self.events), default=0)
        self.sum_path_entropy -= event["path_entropy"]
        self.sum_query_entropy -= event["query_entropy"]
        self._decrement(self.ips, event["src_ip"])
        self._decrement(self.paths, event["path"])
        self._decrement(self.methods, event["method"])
        self._decrement(self.sessions, event["session_id"])
        self._decrement(self.user_agents, event["user_agent"])
        if event["login"]:
            self._decrement(self.login_ips, event["src_ip"])

    def prune(self, cutoff_epoch: float) -> None:
        while self.events and self.events[0]["ts_epoch"] <= cutoff_epoch:
            self.remove()


def _peak_rps(events: deque[dict[str, Any]]) -> float:
    if not events:
        return 0.0
    buckets = Counter(int(event["ts_epoch"]) for event in events)
    return float(max(buckets.values()))


def _phase_features(state: _WindowState, seconds: int) -> dict[str, float]:
    total = state.total
    duration = max(seconds, 1)
    return {
        "window_seconds": float(seconds),
        "requests": float(total),
        "rate": total / duration,
        "4xx_share": state.status_4xx / total if total else 0.0,
        "5xx_share": state.status_5xx / total if total else 0.0,
        "success_share": state.status_2xx / total if total else 0.0,
        "failed_logins": float(state.failed_logins),
        "login_attempts": float(state.login_attempts),
        "login_successes": float(state.login_successes),
        "login_failure_share": state.failed_logins / state.login_attempts
        if state.login_attempts
        else 0.0,
        "distinct_paths": float(len(state.paths)),
        "sensitive_paths": float(state.sensitive),
        "distinct_sessions": float(len(state.sessions)),
        "max_session_requests": float(max(state.sessions.values(), default=0)),
        "peak_rps": _peak_rps(state.events),
        "distinct_user_agents": float(len(state.user_agents)),
        "distinct_methods": float(len(state.methods)),
        "post_share": state.methods.get("POST", 0) / total if total else 0.0,
        "get_share": state.methods.get("GET", 0) / total if total else 0.0,
        "avg_size": state.sum_size / total if total else 0.0,
        "avg_duration_ms": state.sum_duration / total if total else 0.0,
        "max_duration_ms": state.max_duration,
        "avg_path_len": state.sum_path_len / total if total else 0.0,
        "avg_query_len": state.sum_query_len / total if total else 0.0,
        "max_query_len": float(state.max_query_len),
        "avg_path_entropy": state.sum_path_entropy / total if total else 0.0,
        "avg_query_entropy": state.sum_query_entropy / total if total else 0.0,
        "inter_arrival_mean": (
            (state.events[-1]["ts_epoch"] - state.events[0]["ts_epoch"]) / (total - 1)
            if total > 1
            else 0.0
        ),
    }


def _feature_row(
    ip_state: _WindowState,
    global_state: _WindowState,
    seconds: int,
    event: dict[str, Any],
) -> dict[str, Any]:
    ip_features = _phase_features(ip_state, seconds)
    global_features = _phase_features(global_state, seconds)
    global_total = global_state.total
    return {
        "project_id": event["project_id"],
        "run_id": event["run_id"],
        "ts": event["ts"].isoformat(),
        "src_ip": event["src_ip"],
        "app_version": event["app_version"],
        "method": event["method"],
        "path": event["path"],
        "query": event["query"],
        "status": event["status"],
        "size": event["size"],
        "duration_ms": event["duration_ms"],
        "user_agent": event["user_agent"],
        "session_id": event["session_id"],
        "label": event["label"],
        **ip_features,
        "global_requests": float(global_total),
        "global_distinct_ips": float(len(global_state.ips)),
        "global_distinct_paths": float(len(global_state.paths)),
        "global_failed_logins": float(global_state.failed_logins),
        "global_login_attempts": float(global_state.login_attempts),
        "global_login_failures": float(global_state.failed_logins),
        "global_login_ips": float(len(global_state.login_ips)),
        "global_sensitive_paths": float(global_state.sensitive),
        "global_4xx_share": global_features["4xx_share"],
        "global_post_share": global_features["post_share"],
        "global_requests_per_ip": global_total / max(len(global_state.ips), 1),
        "global_paths_per_ip": len(global_state.paths) / max(len(global_state.ips), 1),
        "global_login_failures_per_ip": global_state.failed_logins
        / max(len(global_state.ips), 1),
        "global_distinct_sessions": float(len(global_state.sessions)),
        "ip_share_of_global_requests": ip_state.total / global_total if global_total else 0.0,
    }


def _build_windows(
    records: list[dict[str, Any]],
    *,
    windows: tuple[int, ...],
    latest_only: bool,
    group_field: str,
    require_project: bool,
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in records:
        event = _normalize_log(raw, require_project=require_project)
        if event is None:
            continue
        group = str(event.get(group_field) or "")
        if not group:
            if group_field == "run_id":
                group = "unknown"
            else:
                continue
        grouped[group].append(event)

    output: list[dict[str, Any]] = []
    for group in sorted(grouped):
        events = sorted(grouped[group], key=lambda item: (item["ts_epoch"], item["src_ip"]))
        if not events:
            continue
        for seconds in windows:
            global_state = _WindowState()
            ip_states: dict[str, _WindowState] = {}
            for event in events:
                if not latest_only:
                    cutoff = event["ts_epoch"] - seconds
                    global_state.prune(cutoff)
                global_state.add(event)
                ip = event["src_ip"]
                state = ip_states.setdefault(ip, _WindowState())
                if not latest_only:
                    state.prune(cutoff)
                state.add(event)
                if not latest_only:
                    output.append(_feature_row(state, global_state, seconds, event))
            if latest_only:
                end_epoch = events[-1]["ts_epoch"]
                cutoff = end_epoch - seconds
                global_state.prune(cutoff)
                latest_rows: list[dict[str, Any]] = []
                for ip in sorted(ip_states):
                    state = ip_states[ip]
                    state.prune(cutoff)
                    if state.total:
                        latest_rows.append(
                            _feature_row(state, global_state, seconds, state.events[-1])
                        )
                output.extend(latest_rows)
    return output


def build_live_windows(
    logs: list[dict[str, Any]], windows: tuple[int, ...] = WINDOW_SECONDS
) -> list[dict[str, Any]]:
    return _build_windows(
        logs,
        windows=windows,
        latest_only=True,
        group_field="project_id",
        require_project=True,
    )


def build_training_windows(
    logs: list[dict[str, Any]], windows: tuple[int, ...] = WINDOW_SECONDS
) -> list[dict[str, Any]]:
    return _build_windows(
        logs,
        windows=windows,
        latest_only=False,
        group_field="run_id",
        require_project=False,
    )


def load_log_file(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def build_training_windows_from_file(
    path: str | Path, windows: tuple[int, ...] = WINDOW_SECONDS
) -> list[dict[str, Any]]:
    return build_training_windows(load_log_file(path), windows=windows)
