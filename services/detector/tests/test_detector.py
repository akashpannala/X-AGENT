from __future__ import annotations

import json
from pathlib import Path

from app.features import FEATURE_NAMES, feature_vector, is_attack_label
from app.scorer import StubScorer
from app.train import calibrate_threshold, train


def test_feature_vector_matches_declared_order() -> None:
    row = {
        "requests": 10,
        "rate": 1.0,
        "4xx_share": 0.5,
        "failed_logins": 4,
        "distinct_paths": 3,
        "sensitive_paths": 2,
    }
    assert feature_vector(row) == [10.0, 1.0, 0.5, 4.0, 3.0, 2.0]
    assert len(FEATURE_NAMES) == 6


def test_attack_label_helper() -> None:
    assert is_attack_label("sql_injection")
    assert not is_attack_label("benign")
    assert not is_attack_label("")


def test_stub_scorer_never_auto_bans() -> None:
    result = StubScorer().score({"requests": 1000, "failed_logins": 100})
    assert result["score"] == 0.0
    assert result["auto_ban"] is False
    assert result["predicted_class"] == "benign"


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
