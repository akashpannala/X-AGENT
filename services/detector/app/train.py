from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from .features import FEATURE_NAMES, feature_vector, is_attack_label


def _load_rows(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def calibrate_threshold(
    scores: list[float], labels: list[int], min_precision: float = 0.9
) -> tuple[float, dict[str, float]]:
    """Pick the lowest threshold on validation meeting the precision target."""

    if len(scores) != len(labels) or not scores:
        raise ValueError("scores and labels must be non-empty and aligned")
    candidates = sorted(set(float(score) for score in scores), reverse=True)
    best: tuple[float, float, float] | None = None
    for threshold in candidates:
        selected = [index for index, score in enumerate(scores) if score >= threshold]
        if not selected:
            continue
        tp = sum(1 for index in selected if labels[index])
        precision = tp / len(selected)
        recall = tp / sum(labels) if sum(labels) else 0.0
        if precision >= min_precision:
            if best is None or recall > best[1]:
                best = (threshold, recall, precision)
    if best is None:
        raise ValueError(
            f"no threshold reaches precision {min_precision}; cannot freeze a gate"
        )
    threshold, recall, precision = best
    return threshold, {"precision": precision, "recall": recall}


def train(
    dataset: str | Path,
    output_dir: str | Path,
    *,
    min_precision: float = 0.9,
    random_state: int = 42,
) -> dict[str, Any]:
    import lightgbm as lgb
    from sklearn.ensemble import IsolationForest

    rows = _load_rows(dataset)
    if not rows:
        raise ValueError("dataset is empty")
    run_ids = sorted({str(row.get("run_id", "unknown")) for row in rows})
    if len(run_ids) < 3:
        raise ValueError("need at least three runs for train/validation/test split")
    # Run-based split: no run crosses splits.
    train_runs = set(run_ids[: max(1, int(len(run_ids) * 0.6))])
    val_runs = set(run_ids[max(1, int(len(run_ids) * 0.6)) : max(2, int(len(run_ids) * 0.8))])
    test_runs = set(run_ids) - train_runs - val_runs

    def split(run_set: set[str]) -> list[dict[str, Any]]:
        return [row for row in rows if str(row.get("run_id", "unknown")) in run_set]

    train_rows = split(train_runs)
    val_rows = split(val_runs)
    test_rows = split(test_runs)
    if not train_rows or not val_rows or not test_rows:
        raise ValueError("all three splits must have rows")

    X_train = np.array([feature_vector(row) for row in train_rows], dtype=float)
    y_train = np.array(
        [1 if is_attack_label(str(row.get("label", ""))) else 0 for row in train_rows],
        dtype=int,
    )
    X_val = np.array([feature_vector(row) for row in val_rows], dtype=float)
    y_val = np.array(
        [1 if is_attack_label(str(row.get("label", ""))) else 0 for row in val_rows],
        dtype=int,
    )
    X_test = np.array([feature_vector(row) for row in test_rows], dtype=float)
    y_test = np.array(
        [1 if is_attack_label(str(row.get("label", ""))) else 0 for row in test_rows],
        dtype=int,
    )

    classifier = lgb.LGBMClassifier(
        n_estimators=100,
        learning_rate=0.1,
        num_leaves=15,
        random_state=random_state,
        verbosity=-1,
    )
    classifier.fit(X_train, y_train)
    val_scores = [float(score) for score in classifier.predict_proba(X_val)[:, 1]]
    threshold, validation_metrics = calibrate_threshold(
        val_scores, [int(label) for label in y_val], min_precision=min_precision
    )
    test_scores = [float(score) for score in classifier.predict_proba(X_test)[:, 1]]
    predictions = [1 if score >= threshold else 0 for score in test_scores]
    tp = sum(1 for pred, label in zip(predictions, y_test) if pred and label)
    fp = sum(1 for pred, label in zip(predictions, y_test) if pred and not label)
    fn = sum(1 for pred, label in zip(predictions, y_test) if not pred and label)
    tn = sum(1 for pred, label in zip(predictions, y_test) if not pred and not label)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    normal_train = X_train[y_train == 0]
    isolation = IsolationForest(
        n_estimators=100, contamination="auto", random_state=random_state
    )
    if len(normal_train) >= 2:
        isolation.fit(normal_train)
    else:
        isolation.fit(X_train)

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    classifier.booster_.save_model(str(output / "lightgbm.txt"))
    joblib.dump(isolation, output / "isolation_forest.joblib")
    artifact = {
        "feature_names": list(FEATURE_NAMES),
        "threshold": threshold,
        "validation_metrics": validation_metrics,
        "test_metrics": {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "false_positive_rate": fpr,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
        },
        "split": {
            "train_runs": sorted(train_runs),
            "validation_runs": sorted(val_runs),
            "test_runs": sorted(test_runs),
        },
        "train_rows": len(train_rows),
        "validation_rows": len(val_rows),
        "test_rows": len(test_rows),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (output / "metadata.json").write_text(
        json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8"
    )
    return artifact


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cyberguardian-detector-train")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output-dir", default="/models/runtime")
    parser.add_argument("--min-precision", type=float, default=0.9)
    args = parser.parse_args(argv)
    artifact = train(
        args.dataset, args.output_dir, min_precision=args.min_precision
    )
    print(json.dumps(artifact, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
