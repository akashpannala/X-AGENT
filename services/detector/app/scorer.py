from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .features import FEATURE_NAMES, FEATURE_VERSION, feature_vector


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


class RemoteScorer:
    mode = "remote"

    def __init__(self, base_url: str, token: str = "", timeout: float = 30.0) -> None:
        if not base_url.strip():
            raise ValueError("DETECTOR_REMOTE_URL is required in remote mode")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def score(self, row: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "src_ip": str(row.get("src_ip") or ""),
            "app_version": str(row.get("app_version") or ""),
            "features": row,
            "window": {},
        }
        request = urllib.request.Request(
            f"{self.base_url}/v1/score",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Service-Token": self.token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"detector API request failed ({exc.code}): {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"detector API request failed: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("detector API returned non-JSON") from exc
        if not isinstance(result, dict):
            raise RuntimeError("detector API returned a malformed response")
        return result


def load_scorer(model_dir: str | None = None) -> Any:
    mode = os.environ.get("DETECTOR_MODE", "stub").strip().lower()
    if mode == "remote":
        url = os.environ.get("DETECTOR_REMOTE_URL", "").strip()
        token = os.environ.get("DETECTOR_REMOTE_TOKEN") or os.environ.get(
            "SERVICE_TOKEN", ""
        )
        timeout = float(os.environ.get("DETECTOR_REMOTE_TIMEOUT", "30"))
        return RemoteScorer(url, token=token, timeout=timeout)
    if mode == "stub":
        return StubScorer()
    directory = model_dir or os.environ.get("DETECTOR_MODEL_DIR", "/models/runtime")
    if directory and (Path(directory) / "metadata.json").exists():
        return ArtifactScorer(directory)
    return StubScorer()
