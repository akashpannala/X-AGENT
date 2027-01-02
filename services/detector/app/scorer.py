from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
from typing import Any

from .features import FEATURE_NAMES, FEATURE_VERSION, feature_vector

logger = logging.getLogger("cyberguardian.detector")


class ArtifactScorer:
    mode = "artifact"

    def __init__(self, model_dir: str | Path) -> None:
        import joblib
        import lightgbm as lgb
        import numpy as np

        self.np = np
        base = Path(model_dir)
        metadata = json.loads((base / "metadata.json").read_text(encoding="utf-8"))
        if metadata.get("feature_version") != FEATURE_VERSION:
            raise ValueError(
                f"model feature version {metadata.get('feature_version')} does not match {FEATURE_VERSION}"
            )
        self.metadata = metadata
        self.feature_names = metadata.get("feature_names", list(FEATURE_NAMES))
        self.classes = list(metadata.get("classes", ["benign", "attack"]))
        self.benign_index = self.classes.index("benign") if "benign" in self.classes else 0
        self.attack_indexes = [
            index for index, label in enumerate(self.classes) if label != "benign"
        ]
        self.threshold = float(metadata["threshold"])
        configured = os.environ.get("AUTO_BAN_THRESHOLD", "").strip()
        if configured:
            try:
                configured_threshold = float(configured)
            except ValueError as exc:
                raise ValueError("AUTO_BAN_THRESHOLD must be numeric") from exc
            if not math.isfinite(configured_threshold) or abs(
                configured_threshold - self.threshold
            ) > 1e-12:
                raise ValueError(
                    f"AUTO_BAN_THRESHOLD {configured_threshold} does not match "
                    f"detector metadata threshold {self.threshold}"
                )
        self.model = lgb.Booster(model_file=str(base / "lightgbm.txt"))
        self.isolation = None
        isolation_path = base / "isolation_forest.joblib"
        if isolation_path.exists():
            self.isolation = joblib.load(isolation_path)
        self.model_name = "lightgbm-multiclass"

    def score(self, row: dict[str, Any]) -> dict[str, Any]:
        values = feature_vector(row)
        matrix = self.np.asarray([values], dtype=self.np.float32)
        probabilities = self.np.asarray(self.model.predict(matrix), dtype=float)
        if probabilities.ndim == 1:
            probabilities = probabilities.reshape(1, -1)
        row_probabilities = probabilities[0]
        attack_score = 1.0 - float(row_probabilities[self.benign_index])
        attack = attack_score >= self.threshold and bool(self.attack_indexes)
        predicted_class = "benign"
        auto_ban = False
        if attack:
            best_index = max(self.attack_indexes, key=lambda index: float(row_probabilities[index]))
            predicted_class = self.classes[best_index]
            auto_ban = True
        anomaly = False
        if not attack and self.isolation is not None:
            try:
                anomaly = bool(self.isolation.predict(matrix)[0] == -1)
            except Exception:
                anomaly = False
        if anomaly:
            predicted_class = "unknown_anomaly"
            auto_ban = False
        return {
            "score": attack_score,
            "predicted_class": predicted_class,
            "auto_ban": auto_ban,
            "model": self.model_name,
            "mode": "artifact",
            "threshold": self.threshold,
            "anomaly": anomaly,
            "probabilities": {
                label: float(row_probabilities[index])
                for index, label in enumerate(self.classes)
            },
            "features": values,
        }


def load_scorer(model_dir: str | None = None) -> Any:
    directory = model_dir or os.environ.get("DETECTOR_MODEL_DIR", "/models/runtime")
    if directory and (Path(directory) / "metadata.json").exists():
        return ArtifactScorer(directory)
    logger.warning("No detector model directory found at %s", directory)
    raise RuntimeError(
        "DETECTOR_MODEL_DIR must point to an artifact directory containing metadata.json"
    )
