from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from .features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    NGRAM_BUCKET_COUNT,
    canonical_label,
    feature_vector,
    is_attack_label,
)


def _load_rows(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def calibrate_threshold(
    scores: list[float], labels: list[int], min_precision: float = 0.9
) -> tuple[float, dict[str, float]]:
    if len(scores) != len(labels) or not scores:
        raise ValueError("scores and labels must be non-empty and aligned")
    candidates = sorted(set(float(score) for score in scores), reverse=True)
    positives = sum(labels)
    best: tuple[float, float, float, float] | None = None
    for threshold in candidates:
        selected = [index for index, score in enumerate(scores) if score >= threshold]
        if not selected:
            continue
        tp = sum(1 for index in selected if labels[index])
        precision = tp / len(selected)
        recall = tp / positives if positives else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if precision >= min_precision:
            if best is None or f1 > best[3] or (f1 == best[3] and recall > best[1]):
                best = (threshold, recall, precision, f1)
    if best is None:
        raise ValueError(
            f"no threshold reaches precision {min_precision}; cannot freeze a gate"
        )
    threshold, recall, precision, f1 = best
    return threshold, {"precision": precision, "recall": recall, "f1": f1}


def _split_rows(
    rows: list[dict[str, Any]], random_state: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], set[str], set[str], set[str]]:
    run_ids = sorted({str(row.get("run_id", "unknown")) for row in rows})
    if len(run_ids) < 3:
        raise ValueError("need at least three runs for train/validation/test split")
    train_end = max(1, int(len(run_ids) * 0.6))
    val_end = max(train_end + 1, int(len(run_ids) * 0.8))
    train_runs = set(run_ids[:train_end])
    val_runs = set(run_ids[train_end:val_end])
    test_runs = set(run_ids[val_end:])

    def take(run_set: set[str]) -> list[dict[str, Any]]:
        return [row for row in rows if str(row.get("run_id", "unknown")) in run_set]

    return take(train_runs), take(val_runs), take(test_runs), train_runs, val_runs, test_runs


def _labels_for(rows: list[dict[str, Any]]) -> list[str]:
    return [canonical_label(str(row.get("label", ""))) for row in rows]


def _classes_for(*row_sets: list[dict[str, Any]]) -> list[str]:
    labels: set[str] = set()
    for rows in row_sets:
        labels.update(_labels_for(rows))
    labels.add("benign")
    return ["benign"] + sorted(label for label in labels if label != "benign")


def _metrics(
    true_labels: list[str],
    predicted_labels: list[str],
    raw_labels: list[str] | None = None,
) -> dict[str, Any]:
    attack_true = [is_attack_label(label) for label in true_labels]
    attack_pred = [is_attack_label(label) for label in predicted_labels]
    tp = sum(1 for truth, pred in zip(attack_true, attack_pred) if truth and pred)
    fp = sum(1 for truth, pred in zip(attack_true, attack_pred) if not truth and pred)
    fn = sum(1 for truth, pred in zip(attack_true, attack_pred) if truth and not pred)
    tn = sum(1 for truth, pred in zip(attack_true, attack_pred) if not truth and not pred)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    accuracy = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == pred) / len(true_labels) if true_labels else 0.0
    per_class: dict[str, dict[str, float]] = {}
    for label in sorted(set(true_labels) | set(predicted_labels)):
        class_tp = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == label and pred == label)
        class_fp = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth != label and pred == label)
        class_fn = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == label and pred != label)
        class_precision = class_tp / (class_tp + class_fp) if class_tp + class_fp else 0.0
        class_recall = class_tp / (class_tp + class_fn) if class_tp + class_fn else 0.0
        class_f1 = (
            2 * class_precision * class_recall / (class_precision + class_recall)
            if class_precision + class_recall
            else 0.0
        )
        per_class[label] = {
            "precision": class_precision,
            "recall": class_recall,
            "f1": class_f1,
            "support": float(class_tp + class_fn),
        }
    result: dict[str, Any] = {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positive_rate": fpr,
        "accuracy": accuracy,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "per_class": per_class,
    }
    if raw_labels is not None:
        unusual_indexes = [index for index, label in enumerate(raw_labels) if label == "benign_unusual"]
        if unusual_indexes:
            unusual_fp = sum(1 for index in unusual_indexes if is_attack_label(predicted_labels[index]))
            result["benign_unusual_false_positive_rate"] = unusual_fp / len(unusual_indexes)
            result["benign_unusual_rows"] = len(unusual_indexes)
    return result


def _predict_labels(
    probabilities: np.ndarray,
    classes: list[str],
    threshold: float,
) -> tuple[list[str], list[float]]:
    benign_index = classes.index("benign")
    attack_indexes = [index for index, label in enumerate(classes) if label != "benign"]
    attack_scores = 1.0 - probabilities[:, benign_index]
    predicted: list[str] = []
    for row_probabilities, score in zip(probabilities, attack_scores):
        if score < threshold:
            predicted.append("benign")
            continue
        if attack_indexes:
            best = max(attack_indexes, key=lambda index: row_probabilities[index])
            predicted.append(classes[best])
        else:
            predicted.append("benign")
    return predicted, [float(score) for score in attack_scores]


def train(
    dataset: str | Path | None,
    output_dir: str | Path,
    *,
    train_file: str | Path | None = None,
    validation_file: str | Path | None = None,
    test_file: str | Path | None = None,
    min_precision: float = 0.9,
    random_state: int = 42,
    n_estimators: int = 400,
) -> dict[str, Any]:
    import lightgbm as lgb
    from sklearn.ensemble import IsolationForest

    if train_file and validation_file and test_file:
        train_rows = _load_rows(train_file)
        val_rows = _load_rows(validation_file)
        test_rows = _load_rows(test_file)
        train_runs = {str(row.get("run_id", "unknown")) for row in train_rows}
        val_runs = {str(row.get("run_id", "unknown")) for row in val_rows}
        test_runs = {str(row.get("run_id", "unknown")) for row in test_rows}
        split_sources = {
            "train": _sha256(train_file),
            "validation": _sha256(validation_file),
            "test": _sha256(test_file),
        }
    else:
        if dataset is None:
            raise ValueError("dataset or explicit split files are required")
        rows = _load_rows(dataset)
        if not rows:
            raise ValueError("dataset is empty")
        train_rows, val_rows, test_rows, train_runs, val_runs, test_runs = _split_rows(
            rows, random_state
        )
        split_sources = {"dataset": _sha256(dataset)}
    if not train_rows or not val_rows or not test_rows:
        raise ValueError("all three splits must have rows")

    classes = _classes_for(train_rows, val_rows, test_rows)
    class_to_index = {label: index for index, label in enumerate(classes)}
    X_train = np.asarray([feature_vector(row) for row in train_rows], dtype=np.float32)
    X_val = np.asarray([feature_vector(row) for row in val_rows], dtype=np.float32)
    X_test = np.asarray([feature_vector(row) for row in test_rows], dtype=np.float32)
    y_train = np.asarray([class_to_index[canonical_label(str(row.get("label", "")))] for row in train_rows], dtype=np.int32)
    y_val = np.asarray([class_to_index[canonical_label(str(row.get("label", "")))] for row in val_rows], dtype=np.int32)

    classifier = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=len(classes),
        n_estimators=n_estimators,
        learning_rate=0.05,
        num_leaves=63,
        min_child_samples=20,
        subsample=0.9,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        class_weight="balanced",
        random_state=random_state,
        n_jobs=-1,
        verbosity=-1,
    )
    classifier.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        eval_metric="multi_logloss",
        callbacks=[lgb.early_stopping(40, verbose=False)],
    )
    val_proba = classifier.predict_proba(X_val)
    val_attack_scores = 1.0 - val_proba[:, classes.index("benign")]
    threshold, validation_gate = calibrate_threshold(
        [float(score) for score in val_attack_scores],
        [1 if is_attack_label(label) else 0 for label in _labels_for(val_rows)],
        min_precision=min_precision,
    )
    val_predicted, _ = _predict_labels(val_proba, classes, threshold)
    test_proba = classifier.predict_proba(X_test)
    test_predicted, test_scores = _predict_labels(test_proba, classes, threshold)
    val_metrics = _metrics(
        _labels_for(val_rows),
        val_predicted,
        [str(row.get("label", "")) for row in val_rows],
    )
    test_metrics = _metrics(
        _labels_for(test_rows),
        test_predicted,
        [str(row.get("label", "")) for row in test_rows],
    )
    test_metrics["threshold"] = threshold
    test_metrics["attack_score_stats"] = {
        "min": float(min(test_scores)),
        "max": float(max(test_scores)),
        "mean": float(np.mean(test_scores)),
    }

    normal_train = X_train[np.asarray([not is_attack_label(label) for label in _labels_for(train_rows)])]
    isolation = IsolationForest(
        n_estimators=200,
        contamination="auto",
        random_state=random_state,
        n_jobs=-1,
    )
    if len(normal_train) >= 2:
        isolation.fit(normal_train)
    else:
        isolation.fit(X_train)

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    classifier.booster_.save_model(str(output / "lightgbm.txt"))
    joblib.dump(isolation, output / "isolation_forest.joblib")
    artifact: dict[str, Any] = {
        "feature_version": FEATURE_VERSION,
        "feature_names": list(FEATURE_NAMES),
        "feature_count": len(FEATURE_NAMES),
        "ngram_bucket_count": NGRAM_BUCKET_COUNT,
        "model_type": "lightgbm_multiclass",
        "classes": classes,
        "threshold": threshold,
        "min_precision": min_precision,
        "best_iteration": int(getattr(classifier, "best_iteration_", 0) or n_estimators),
        "validation_metrics": {**validation_gate, "gate": val_metrics},
        "test_metrics": test_metrics,
        "split": {
            "train_runs": sorted(train_runs),
            "validation_runs": sorted(val_runs),
            "test_runs": sorted(test_runs),
        },
        "split_sources": split_sources,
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
    parser.add_argument("--dataset")
    parser.add_argument("--train-file")
    parser.add_argument("--validation-file")
    parser.add_argument("--test-file")
    parser.add_argument("--output-dir", default="/models/runtime")
    parser.add_argument("--min-precision", type=float, default=0.9)
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--n-estimators", type=int, default=400)
    args = parser.parse_args(argv)
    artifact = train(
        args.dataset,
        args.output_dir,
        train_file=args.train_file,
        validation_file=args.validation_file,
        test_file=args.test_file,
        min_precision=args.min_precision,
        random_state=args.random_state,
        n_estimators=args.n_estimators,
    )
    print(json.dumps(artifact, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
