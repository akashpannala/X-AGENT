from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .features import FEATURE_NAMES
from .windows import WINDOW_SECONDS, build_training_windows, load_log_file


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_runs(raw_rows: list[dict[str, Any]], seed: int) -> dict[str, list[str]]:
    by_label: dict[str, set[str]] = defaultdict(set)
    for row in raw_rows:
        label = str(row.get("label") or "benign")
        by_label[label].add(str(row.get("run_id") or "unknown"))
    rng = random.Random(seed)
    split: dict[str, list[str]] = {"train": [], "validation": [], "test": []}
    for label in sorted(by_label):
        runs = sorted(by_label[label])
        rng.shuffle(runs)
        total = len(runs)
        if total >= 3:
            train_count = max(1, int(total * 0.6))
            validation_count = max(1, int(total * 0.2))
            if train_count + validation_count >= total:
                validation_count = 1
                train_count = total - 2
            test_count = total - train_count - validation_count
        elif total == 2:
            train_count, validation_count, test_count = 1, 1, 0
        else:
            train_count, validation_count, test_count = 1, 0, 0
        split["train"].extend(runs[:train_count])
        split["validation"].extend(runs[train_count : train_count + validation_count])
        split["test"].extend(runs[train_count + validation_count : train_count + validation_count + test_count])
        if test_count == 0 and total >= 3:
            move = runs[train_count + validation_count]
            split["test"].append(move)
    for key in split:
        split[key] = sorted(split[key])
    return split


def prepare(raw_path: str | Path, output_dir: str | Path, *, seed: int = 20270101) -> dict[str, Any]:
    raw_path = Path(raw_path)
    output_dir = Path(output_dir)
    raw_rows = load_log_file(raw_path)
    raw_rows = [row for row in raw_rows if row.get("src_ip") and row.get("ts")]
    windows = build_training_windows(raw_rows, windows=WINDOW_SECONDS)
    windows_path = output_dir / "windows" / "windows.jsonl"
    _write_jsonl(windows_path, windows)

    split_runs_map = split_runs(raw_rows, seed)
    run_to_split: dict[str, str] = {}
    for name, runs in split_runs_map.items():
        for run_id in runs:
            run_to_split[run_id] = name

    split_rows: dict[str, list[dict[str, Any]]] = {"train": [], "validation": [], "test": []}
    for row in windows:
        name = run_to_split.get(str(row.get("run_id") or ""))
        if name is not None:
            split_rows[name].append(row)
    split_dir = output_dir / "splits"
    split_dir.mkdir(parents=True, exist_ok=True)
    split_files: dict[str, str] = {}
    for name, rows in split_rows.items():
        path = split_dir / f"{name}.jsonl"
        _write_jsonl(path, rows)
        split_files[name] = str(path)
    (split_dir / "split_manifest.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "runs": split_runs_map,
                "rows": {name: len(rows) for name, rows in split_rows.items()},
                "row_labels": {
                    name: dict(Counter(str(row.get("label") or "benign") for row in rows))
                    for name, rows in split_rows.items()
                },
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    manifest_path = output_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest.update(
        {
            "windows": len(windows),
            "windows_sha256": _sha256(windows_path),
            "splits": {
                name: {
                    "rows": len(rows),
                    "sha256": _sha256(Path(split_files[name])),
                }
                for name, rows in split_rows.items()
            },
            "window_seconds": list(WINDOW_SECONDS),
            "window_row_fields": len(windows[0]) if windows else 0,
            "feature_count": len(FEATURE_NAMES),
        }
    )
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cyberguardian-runtime-prepare")
    parser.add_argument("--raw", default="data/runtime/raw/requests.jsonl")
    parser.add_argument("--output", default="data/runtime")
    parser.add_argument("--seed", type=int, default=20270101)
    args = parser.parse_args(argv)
    manifest = prepare(args.raw, args.output, seed=args.seed)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
