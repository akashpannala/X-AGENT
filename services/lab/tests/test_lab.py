from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import demo_app
from app.pipeline import (
    build_live_windows,
    build_training_windows,
    normalize_log,
    reorder_buffer,
    split_by_run,
    write_jsonl,
)
from app.traffic import run_attack, run_benign


def _make_log_record(index: int, label: str = "benign", status: int = 200) -> dict:
    return {
        "ts": (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=index)).isoformat(),
        "run_id": "run-a",
        "app_version": "demo-0.1.0",
        "src_ip": "198.51.100.1",
        "method": "GET",
        "path": "/search" if status < 400 else "/login",
        "query": "q=hi",
        "status": status,
        "size": 10,
        "user_agent": "test",
        "session_id": "s1",
        "label": label,
    }


def _write_log(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_demo_app_writes_unified_log_with_app_version(tmp_path: Path, monkeypatch) -> None:
    log_path = tmp_path / "requests.jsonl"
    monkeypatch.setattr(demo_app, "LOG_PATH", log_path)
    monkeypatch.setattr(demo_app, "APP_VERSION", "demo-0.1.0")
    client = demo_app.app.test_client()
    response = client.get(
        "/health",
        headers={"X-Lab-Run-ID": "r1", "X-Lab-Client-IP": "198.51.100.2"},
    )
    assert response.status_code == 200
    record = json.loads(log_path.read_text(encoding="utf-8").strip())
    assert record["app_version"] == "demo-0.1.0"
    assert record["run_id"] == "r1"
    assert record["src_ip"] == "198.51.100.2"
    assert record["path"] == "/health"
    assert record["status"] == 200


def test_demo_app_attack_fixtures_return_expected_statuses(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(demo_app, "LOG_PATH", tmp_path / "requests.jsonl")
    client = demo_app.app.test_client()
    assert client.get("/search?q=x%27%20OR%201=1--").status_code == 400
    assert client.post("/login", json={"username": "demo", "password": "bad"}).status_code == 401
    assert client.get("/files/..%2F..%2Fetc%2Fpasswd").status_code == 403
    assert client.get("/admin").status_code == 404
    assert client.post("/login", json={"username": "demo", "password": "lab-password"}).status_code == 200


def test_reorder_buffer_preserves_order_by_timestamp() -> None:
    rows = [normalize_log(_make_log_record(i)) for i in (2, 0, 1)]
    ordered = reorder_buffer(rows)
    assert [row["ts"] for row in ordered] == sorted(row["ts"] for row in ordered)


def test_training_and_live_window_builders_match(tmp_path: Path) -> None:
    rows = [_make_log_record(i, "benign", 200 if i % 3 else 401) for i in range(12)]
    log_path = tmp_path / "log.jsonl"
    _write_log(log_path, rows)
    assert build_training_windows(log_path) == build_live_windows(log_path)


def test_window_features_include_bruteforce_and_sensitive_counts() -> None:
    rows = [_make_log_record(i) for i in range(5)]
    for index in range(5):
        rows.append(_make_log_record(index, "brute_force", 401) | {"path": "/login"})
    from app.pipeline import build_windows

    normalized = [normalize_log(row) for row in rows]
    windows = build_windows(normalized, window_seconds=10)
    assert any(row["failed_logins"] >= 4 for row in windows)
    assert all(0 <= row["4xx_share"] <= 1 for row in windows)


def test_split_by_run_keeps_runs_whole_and_holds_out_class() -> None:
    rows = []
    for run in range(8):
        label = "scanning" if run == 7 else ("brute_force" if run % 2 else "benign")
        for index in range(3):
            row = _make_log_record(index, label)
            row["run_id"] = f"run-{run}"
            rows.append(row)
    split = split_by_run(rows)
    splits = ["train", "validation", "test", "held_out"]
    seen: dict[str, str] = {}
    for name in splits:
        run_ids = {row["run_id"] for row in split[name]}
        for run_id in run_ids:
            assert seen.get(run_id, name) == name
            seen[run_id] = name
        assert len(run_ids) == len({row["run_id"] for row in split[name]})
    assert {row["run_id"] for row in split["held_out"]} == {"run-7"}
    assert all("scanning" not in {row["label"] for row in split[name]} for name in ("train", "validation", "test"))
    assert split["train"] and split["validation"] and split["test"]


def test_traffic_generator_hits_demo_app(tmp_path: Path, monkeypatch) -> None:
    import threading
    from werkzeug.serving import make_server

    log_path = tmp_path / "requests.jsonl"
    monkeypatch.setattr(demo_app, "LOG_PATH", log_path)
    server = make_server("127.0.0.1", 0, demo_app.app)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        benign = run_benign(base, log_path, "r-benign", count=4)
        attack = run_attack(base, log_path, "brute_force", "r-attack", client_ip="198.51.100.9")
        assert len(benign) == 4
        assert len(attack) == 10
        assert all(row["label"] == "brute_force" for row in attack)
    finally:
        server.shutdown()
        thread.join(timeout=5)
    write_jsonl(tmp_path / "out.jsonl", benign + attack)
