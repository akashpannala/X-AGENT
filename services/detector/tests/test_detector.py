from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.features import FEATURE_NAMES, feature_vector, is_attack_label
from app.scorer import ArtifactScorer, load_scorer
from app.train import calibrate_threshold, train


def test_feature_vector_matches_declared_order() -> None:
    row = {
        "requests": 10,
        "rate": 1.0,
        "4xx_share": 0.5,
        "failed_logins": 4,
        "distinct_paths": 3,
        "sensitive_paths": 2,
        "method": "GET",
        "path": "/search",
        "query": "q=hello",
        "status": 200,
    }
    vector = feature_vector(row)
    assert len(vector) == len(FEATURE_NAMES)
    assert len(FEATURE_NAMES) == 354
    assert vector[FEATURE_NAMES.index("requests")] == 10.0
    assert vector[FEATURE_NAMES.index("rate")] == 1.0
    assert vector[FEATURE_NAMES.index("4xx_share")] == 0.5
    assert vector[FEATURE_NAMES.index("failed_logins")] == 4.0
    assert vector[FEATURE_NAMES.index("distinct_paths")] == 3.0
    assert vector[FEATURE_NAMES.index("sensitive_paths")] == 2.0


def test_attack_label_helper() -> None:
    assert is_attack_label("sql_injection")
    assert not is_attack_label("benign")
    assert not is_attack_label("")


def test_calibrate_threshold_requires_precision_target() -> None:
    threshold, metrics = calibrate_threshold(
        [0.95, 0.9, 0.2, 0.1], [1, 1, 0, 0], min_precision=0.9
    )
    assert threshold == 0.9
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0


def test_calibrate_threshold_rejects_unattainable_precision() -> None:
    try:
        calibrate_threshold([0.9, 0.8], [0, 0], min_precision=0.9)
    except ValueError:
        return
    raise AssertionError("expected ValueError when precision cannot reach target")


def _row(run: str, attack: bool, index: int) -> dict:
    return {
        "run_id": run,
        "src_ip": f"10.0.0.{index % 3}",
        "ts": f"2026-11-01T00:00:{index:02d}+00:00",
        "label": "brute_force" if attack else "benign",
        "requests": 40 + index if attack else 4 + index % 3,
        "rate": 4.0 + index * 0.1 if attack else 0.4,
        "4xx_share": 0.9 if attack else 0.0,
        "failed_logins": 20 + index if attack else 0,
        "distinct_paths": 5 if attack else 1,
        "sensitive_paths": 4 if attack else 0,
    }


def test_train_writes_frozen_artifacts_and_records_splits(tmp_path: Path) -> None:
    rows = []
    for run_index in range(10):
        run = f"run-{run_index}"
        attack = run_index % 2 == 1
        for index in range(8):
            rows.append(_row(run, attack, index))
    dataset = tmp_path / "windows.jsonl"
    dataset.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
    )
    output = tmp_path / "runtime"
    artifact = train(dataset, output, min_precision=0.9)
    assert (output / "lightgbm.txt").exists()
    assert (output / "metadata.json").exists()
    assert (output / "isolation_forest.joblib").exists()
    assert 0.0 < artifact["threshold"] < 1.0
    assert artifact["test_metrics"]["precision"] >= 0.9
    assert set(artifact["split"]["train_runs"]).isdisjoint(artifact["split"]["test_runs"])
    assert set(artifact["split"]["validation_runs"]).isdisjoint(artifact["split"]["test_runs"])


def test_artifact_scorer_loads_local_artifact_and_checks_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = []
    for run_index in range(10):
        run = f"run-{run_index}"
        attack = run_index % 2 == 1
        for index in range(8):
            rows.append(_row(run, attack, index))
    dataset = tmp_path / "windows.jsonl"
    dataset.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
    )
    output = tmp_path / "runtime"
    artifact = train(dataset, output, min_precision=0.9)

    monkeypatch.setenv("DETECTOR_MODEL_DIR", str(output))
    monkeypatch.setenv("AUTO_BAN_THRESHOLD", str(artifact["threshold"]))
    scorer = load_scorer()
    assert isinstance(scorer, ArtifactScorer)
    result = scorer.score(_row("run-0", False, 0))
    assert result["mode"] == "artifact"
    assert 0.0 <= result["score"] <= 1.0

    monkeypatch.setenv(
        "AUTO_BAN_THRESHOLD", str(float(artifact["threshold"]) + 0.1)
    )
    with pytest.raises(ValueError, match="does not match"):
        load_scorer()


def test_load_scorer_fails_without_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DETECTOR_MODEL_DIR", str(tmp_path / "missing"))
    monkeypatch.delenv("AUTO_BAN_THRESHOLD", raising=False)
    with pytest.raises(RuntimeError, match="DETECTOR_MODEL_DIR"):
        load_scorer()


def test_payload_and_global_window_features_are_extracted() -> None:
    from app.features import canonical_label
    from app.windows import build_live_windows

    rows = build_live_windows(
        [
            {
                "project_id": "p1",
                "ts": "2026-01-01T00:00:00Z",
                "src_ip": "203.0.113.1",
                "method": "GET",
                "path": "/search",
                "query": "q=<script>alert(1)</script>",
                "status": 400,
                "user_agent": "sqlmap/1.8",
                "session_id": "s1",
            },
            {
                "project_id": "p1",
                "ts": "2026-01-01T00:00:01Z",
                "src_ip": "203.0.113.2",
                "method": "POST",
                "path": "/login",
                "status": 401,
                "session_id": "s2",
            },
        ],
        windows=(60,),
    )
    assert len(rows) == 2
    first = next(row for row in rows if row["src_ip"] == "203.0.113.1")
    assert first["global_distinct_ips"] == 2.0
    assert first["global_login_ips"] == 1.0
    vector = feature_vector(first)
    assert vector[FEATURE_NAMES.index("kw_script")] == 1.0
    assert vector[FEATURE_NAMES.index("kw_onerror")] == 0.0
    assert vector[FEATURE_NAMES.index("kw_alert")] == 1.0
    assert vector[FEATURE_NAMES.index("kw_ua_suspicious")] == 1.0
    assert any(vector[FEATURE_NAMES.index(name)] > 0 for name in ("ngram_000", "ngram_191"))
    assert canonical_label("benign_unusual") == "benign"
    assert not is_attack_label("benign_unusual")
