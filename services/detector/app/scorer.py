from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .features import FEATURE_NAMES, feature_vector


class StubScorer:
    mode = "stub"

    def score(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            "score": 0.0,
            "predicted_class": "benign",
            "auto_ban": False,
            "model": "stub-detector",
            "mode": "stub",
            "features": feature_vector(row),
        }


class ArtifactScorer:
    mode = "artifact"

    def __init__(self, model_dir: str | Path) -> None:
        import lightgbm as lgb

        base = Path(model_dir)
        metadata = json.loads((base / "metadata.json").read_text(encoding="utf-8"))
        self.feature_names = metadata.get("feature_names", list(FEATURE_NAMES))
        self.threshold = float(metadata["threshold"])
        self.model = lgb.Booster(model_file=str(base / "lightgbm.txt"))
        self.model_name = "lightgbm"

    def score(self, row: dict[str, Any]) -> dict[str, Any]:
        values = [feature_vector(row)[list(FEATURE_NAMES).index(name)] for name in self.feature_names]
        probability = float(self.model.predict([values])[0])
        attack = probability >= self.threshold
        return {
            "score": probability,
            "predicted_class": "attack" if attack else "benign",
            "auto_ban": attack,
            "model": self.model_name,
            "mode": "artifact",
            "threshold": self.threshold,
            "features": values,
        }


def load_scorer(model_dir: str | None = None) -> Any:
    directory = model_dir or os.environ.get("DETECTOR_MODEL_DIR", "/models/runtime")
    if directory and (Path(directory) / "metadata.json").exists():
        if os.environ.get("DETECTOR_MODE", "stub") == "stub":
            return StubScorer()
        return ArtifactScorer(directory)
    return StubScorer()
