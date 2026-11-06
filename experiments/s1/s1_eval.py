"""S1 baseline evaluation harness for CyberGuardian.

Scores classification baselines on the held-out detection test split and
records accuracy, precision, recall, F1, and false-positive rate.

The training data and split files are owner-held and are not tracked in this
repository; point ``--test`` at the split file to use.

Usage:
    python experiments/s1/s1_eval.py semgrep \
        --test /path/to/processed/training/splits/test.jsonl \
        --rules /path/to/semgrep-rules/python/lang/security

    python experiments/s1/s1_eval.py score \
        --test /path/to/processed/training/splits/test.jsonl \
        --predictions /path/to/predictions.json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_TEST = (
    "/home/zoro/References/data/left-shift/processed/training/splits/test.jsonl"
)
DEFAULT_RULES = [
    "/home/zoro/References/data/left-shift/tools/semgrep/rules/python/lang/security",
    "/home/zoro/References/data/left-shift/tools/semgrep/rules/python/flask/security",
]
DEFAULT_RESULTS = Path(__file__).resolve().parent / "results"

CODE_RE = re.compile(r"```python\n(.*?)```", re.S)


def extract_code(user_content: str) -> str:
    match = CODE_RE.search(user_content)
    return match.group(1) if match else ""


def load_detection_records(path: str) -> list[dict]:
    """Return detection records (assistant target is a security_vulnerability JSON)."""
    records: list[dict] = []
    with open(path, encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            messages = row.get("messages", [])
            if len(messages) < 2:
                continue
            try:
                target = json.loads(messages[-1]["content"])
            except Exception:
                continue
            if not isinstance(target, dict):
                continue
            label = target.get("security_vulnerability")
            if not isinstance(label, bool):
                continue
            records.append(
                {
                    "index": index,
                    "label": label,
                    "code": extract_code(messages[-2]["content"]),
                    "category": target.get("category"),
                    "cwe": target.get("cwe"),
                }
            )
    return records


def compute_metrics(labels: list[bool], predictions: list[bool]) -> dict:
    tp = tn = fp = fn = 0
    for label, prediction in zip(labels, predictions):
        if label and prediction:
            tp += 1
        elif not label and not prediction:
            tn += 1
        elif not label and prediction:
            fp += 1
        else:
            fn += 1
    total = len(labels)
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "records": total,
        "positives": tp + fn,
        "negatives": tn + fp,
        "confusion": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_positive_rate": round(fpr, 4),
    }


def _semgrep_base_command() -> list[str]:
    executable = shutil.which("semgrep")
    if executable:
        return [executable]
    candidates = [
        "/home/zoro/References/data/left-shift/tools/.venv-tools/bin/python",
        "/home/zoro/X-AGENT/data/left-shift/.venv-tools/bin/python",
    ]
    entry = (
        "import sys; from semgrep.console_scripts.pysemgrep import main; "
        "sys.exit(main())"
    )
    for python in candidates:
        if Path(python).exists():
            return [python, "-c", entry]
    raise SystemExit(
        "semgrep not found. Install it or set SEMGREP_PYTHON to an interpreter "
        "that can import semgrep."
    )


def run_semgrep(records: list[dict], rules: list[str]) -> list[bool]:
    with tempfile.TemporaryDirectory(prefix="cg_s1_semgrep_") as tmp:
        workdir = Path(tmp)
        for record in records:
            (workdir / f"rec_{record['index']:04d}.py").write_text(
                record["code"], encoding="utf-8"
            )
        command = _semgrep_base_command() + ["--json", "--quiet"]
        for rule in rules:
            command += ["--config", rule]
        command.append(str(workdir))
        proc = subprocess.run(command, capture_output=True, text=True)
        stdout = proc.stdout.strip()
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            start = stdout.find("{")
            if start == -1:
                raise SystemExit(
                    "Semgrep did not return JSON.\n"
                    f"stdout:\n{stdout[:2000]}\nstderr:\n{proc.stderr[:2000]}"
                )
            payload = json.loads(stdout[start:])
        flagged = {Path(item["path"]).name for item in payload.get("results", [])}
        return [
            f"rec_{record['index']:04d}.py" in flagged for record in records
        ]


def write_report(name: str, records: list[dict], predictions: list[bool],
                 results_dir: Path) -> dict:
    results_dir.mkdir(parents=True, exist_ok=True)
    labels = [record["label"] for record in records]
    metrics = compute_metrics(labels, predictions)
    metrics["baseline"] = name
    detail = [
        {
            "index": record["index"],
            "label": record["label"],
            "prediction": prediction,
            "category": record["category"],
            "cwe": record["cwe"],
        }
        for record, prediction in zip(records, predictions)
    ]
    (results_dir / f"{name}_predictions.json").write_text(
        json.dumps(detail, indent=2), encoding="utf-8"
    )
    (results_dir / f"{name}_metrics.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    print(json.dumps(metrics, indent=2))
    return metrics


def command_semgrep(args: argparse.Namespace) -> None:
    records = load_detection_records(args.test)
    rules = args.rules or DEFAULT_RULES
    print(f"Detection records: {len(records)}")
    print(f"Rules: {', '.join(rules)}")
    predictions = run_semgrep(records, rules)
    write_report("semgrep", records, predictions, Path(args.results_dir))


def command_score(args: argparse.Namespace) -> None:
    records = load_detection_records(args.test)
    payload = json.loads(Path(args.predictions).read_text(encoding="utf-8"))
    mapping = {item["index"]: bool(item["prediction"]) for item in payload}
    predictions = [mapping.get(record["index"], False) for record in records]
    write_report(args.name, records, predictions, Path(args.results_dir))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    semgrep_parser = sub.add_parser("semgrep", help="Run the Semgrep baseline")
    semgrep_parser.add_argument("--test", default=DEFAULT_TEST)
    semgrep_parser.add_argument("--rules", nargs="+", default=None)
    semgrep_parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS))
    semgrep_parser.set_defaults(func=command_semgrep)

    score_parser = sub.add_parser("score", help="Score a predictions file")
    score_parser.add_argument("--test", default=DEFAULT_TEST)
    score_parser.add_argument("--predictions", required=True)
    score_parser.add_argument("--name", required=True)
    score_parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS))
    score_parser.set_defaults(func=command_score)

    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
