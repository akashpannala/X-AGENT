from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

WINDOW_SECONDS = (10, 60, 300)
BRUTE_FORCE_PATH = "/login"
SENSITIVE_PATHS = {"/admin", "/.env", "/debug", "/server-status"}


def load_logs(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(normalize_log(json.loads(line)))
    return records


def normalize_log(raw: dict[str, Any]) -> dict[str, Any]:
    ts = raw.get("ts")
    if isinstance(ts, str):
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    elif isinstance(ts, datetime):
        parsed = ts
    else:
        raise ValueError("log record needs ts")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return {
        "ts": parsed.astimezone(timezone.utc),
        "run_id": str(raw.get("run_id") or "unknown"),
        "app_version": str(raw.get("app_version") or ""),
        "src_ip": str(raw.get("src_ip") or ""),
        "method": str(raw.get("method") or "").upper(),
        "path": str(raw.get("path") or ""),
        "query": str(raw.get("query") or ""),
        "status": int(raw.get("status") or 0),
        "size": int(raw.get("size") or 0),
        "user_agent": str(raw.get("user_agent") or ""),
        "session_id": str(raw.get("session_id") or ""),
        "label": str(raw.get("label") or "benign"),
    }


def reorder_buffer(records: Iterable[dict[str, Any]], buffer_seconds: int = 5) -> list[dict[str, Any]]:
    """Sort by timestamp with a short bounded buffer so live logs can be reordered."""

    ordered = sorted(records, key=lambda item: item["ts"])
    if not ordered:
        return []
    output: list[dict[str, Any]] = []
    holding: list[dict[str, Any]] = []
    latest_seen = ordered[0]["ts"]
    buffer = timedelta(seconds=buffer_seconds)
    for record in ordered:
        holding.append(record)
        latest_seen = max(latest_seen, record["ts"])
        cutoff = latest_seen - buffer
        holding.sort(key=lambda item: item["ts"])
        ready = [item for item in holding if item["ts"] <= cutoff]
        holding = [item for item in holding if item["ts"] > cutoff]
        output.extend(ready)
    output.extend(sorted(holding, key=lambda item: item["ts"]))
    return output


def _window_features(events: list[dict[str, Any]], seconds: int | None) -> dict[str, Any]:
    distinct_paths = len({event["path"] for event in events})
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
        "rate": len(events) / seconds if seconds else float(len(events)),
        "4xx_share": failures / len(events) if events else 0.0,
        "failed_logins": failed_logins,
        "distinct_paths": distinct_paths,
        "sensitive_paths": sensitive,
    }


def per_request_features(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "ts": record["ts"].isoformat(),
        "src_ip": record["src_ip"],
        "run_id": record["run_id"],
        "app_version": record["app_version"],
        "method": record["method"],
        "path": record["path"],
        "status": record["status"],
        "label": record["label"],
        "failed_login": int(record["path"].startswith(BRUTE_FORCE_PATH) and record["status"] >= 400),
        "sensitive_path": int(record["path"] in SENSITIVE_PATHS),
    }


def build_windows(
    records: Iterable[dict[str, Any]], *, window_seconds: int
) -> list[dict[str, Any]]:
    ordered = sorted(records, key=lambda item: item["ts"])
    by_ip: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in ordered:
        by_ip[record["src_ip"]].append(record)

    rows: list[dict[str, Any]] = []
    for ip, events in by_ip.items():
        for index, event in enumerate(events):
            end = event["ts"]
            start = end - timedelta(seconds=window_seconds)
            window = [
                item
                for item in events[: index + 1]
                if start < item["ts"] <= end
            ]
            row = {
                "ts": end.isoformat(),
                "src_ip": ip,
                "run_id": event["run_id"],
                "app_version": event["app_version"],
                "label": event["label"],
                **per_request_features(event),
                **_window_features(window, window_seconds),
            }
            rows.append(row)
    return rows


def global_features(records: Iterable[dict[str, Any]], *, window_seconds: int | None = None) -> list[dict[str, Any]]:
    ordered = sorted(records, key=lambda item: item["ts"])
    by_ip: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in ordered:
        by_ip[record["src_ip"]].append(record)
    rows = []
    for ip, events in by_ip.items():
        rows.append(
            {
                "ts": max((item["ts"] for item in events), default=None),
                "src_ip": ip,
                "run_ids": sorted({item["run_id"] for item in events}),
                "app_versions": sorted({item["app_version"] for item in events}),
                **_window_features(events, window_seconds),
            }
        )
    return rows


def build_feature_rows(
    records: Iterable[dict[str, Any]],
    *,
    windows: tuple[int, ...] = WINDOW_SECONDS,
) -> list[dict[str, Any]]:
    items = list(records)
    rows: list[dict[str, Any]] = []
    for seconds in windows:
        rows.extend(build_windows(items, window_seconds=seconds))
    return rows


def build_training_windows(log_file: str | Path) -> list[dict[str, Any]]:
    return build_feature_rows(load_logs(log_file))


def build_live_windows(log_file: str | Path) -> list[dict[str, Any]]:
    records = reorder_buffer(load_logs(log_file))
    return build_feature_rows(records)


def split_by_run(
    records: Iterable[dict[str, Any]], held_out_class: str = "scanning"
) -> dict[str, list[dict[str, Any]]]:
    """Run-based split; held-out attack class is excluded from train/val."""

    by_run: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_run[record["run_id"]].append(record)
    held_out: list[dict[str, Any]] = []
    eligible: list[str] = []
    for run_id in sorted(by_run):
        rows = by_run[run_id]
        labels = {row.get("label", "benign") for row in rows}
        if held_out_class in labels:
            held_out.extend(rows)
        else:
            eligible.append(run_id)

    if len(eligible) == 1:
        train_runs = eligible
        val_runs: list[str] = []
        test_runs: list[str] = []
    elif len(eligible) == 2:
        train_runs = eligible[:1]
        val_runs = []
        test_runs = eligible[1:]
    else:
        train_count = max(1, int(len(eligible) * 0.6))
        val_count = max(1, int(len(eligible) * 0.2))
        train_runs = eligible[:train_count]
        val_runs = eligible[train_count : train_count + val_count]
        test_runs = eligible[train_count + val_count :]

    def collect(run_ids: list[str]) -> list[dict[str, Any]]:
        return [row for run_id in run_ids for row in by_run[run_id]]

    return {
        "train": collect(train_runs),
        "validation": collect(val_runs),
        "test": collect(test_runs),
        "held_out": held_out,
    }


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> int:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, default=str, sort_keys=True) + "\n")
            count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="cyberguardian-lab-pipeline")
    parser.add_argument("--input", default="/data/logs/requests.jsonl")
    parser.add_argument("--output", default="/data/windows.jsonl")
    parser.add_argument("--split-output", default="/data/split.json")
    args = parser.parse_args(argv)
    records = reorder_buffer(load_logs(args.input))
    rows = build_feature_rows(records)
    write_jsonl(args.output, rows)
    split = split_by_run(rows)
    Path(args.split_output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.split_output).write_text(
        json.dumps(
            {
                name: {
                    "rows": len(items),
                    "runs": sorted({item["run_id"] for item in items}),
                }
                for name, items in split.items()
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
