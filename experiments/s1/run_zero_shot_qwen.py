"""Zero-shot Qwen2.5-Coder baseline for the S1 test split.

Requires a GPU and ``torch`` + ``transformers`` (run it on Kaggle or another
GPU host). It is provided so the zero-shot row of the S1 results table can be
reproduced; it is not executed by the repository test suite because the default
development machine has no GPU.

Usage:
    python experiments/s1/run_zero_shot_qwen.py \
        --test /path/to/processed/training/splits/test.jsonl \
        --model Qwen/Qwen2.5-Coder-1.5B-Instruct
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from s1_eval import DEFAULT_RESULTS, DEFAULT_TEST, compute_metrics, load_detection_records

SYSTEM_PROMPT = (
    "You are CyberGuardian, a Python application security reviewer. Analyze "
    'the supplied Python code. Return only a JSON object with keys '
    '"security_vulnerability" (boolean), "category" (string or null), '
    '"cwe" (string or null), and "evidence" (short explanation grounded in '
    "the supplied code). Do not invent vulnerabilities or claim certainty "
    "when the code does not support it."
)
JSON_RE = re.compile(r"\{.*?\}", re.S)


def parse_prediction(text: str):
    match = JSON_RE.search(text)
    if not match:
        return False, False
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return False, False
    label = payload.get("security_vulnerability")
    if isinstance(label, bool):
        return label, True
    return False, False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", default=DEFAULT_TEST)
    parser.add_argument("--model", default="Qwen/Qwen2.5-Coder-1.5B-Instruct")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS))
    args = parser.parse_args(argv)

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    records = load_detection_records(args.test)
    if args.limit:
        records = records[: args.limit]

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, torch_dtype="auto", device_map="auto"
    )
    model.eval()
    device = next(model.parameters()).device

    predictions: list[bool] = []
    details: list[dict] = []
    valid_json = 0
    for position, record in enumerate(records, 1):
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Classify this Python code for security vulnerabilities.\n\n"
                    f"```python\n{record['code']}\n```"
                ),
            },
        ]
        inputs = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
        ).to(device)
        with torch.inference_mode():
            output = model.generate(
                input_ids=inputs,
                max_new_tokens=args.max_new_tokens,
                do_sample=False,
            )
        text = tokenizer.decode(
            output[0][inputs.shape[1]:], skip_special_tokens=True
        )
        prediction, parsed = parse_prediction(text)
        predictions.append(prediction)
        valid_json += int(parsed)
        details.append(
            {
                "index": record["index"],
                "label": record["label"],
                "prediction": prediction,
                "valid_json": parsed,
                "category": record["category"],
                "cwe": record["cwe"],
                "raw": text,
            }
        )
        if position % 10 == 0 or position == len(records):
            print(f"Evaluated: {position}/{len(records)}")

    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "zero_shot_qwen_predictions.json").write_text(
        json.dumps(details, indent=2), encoding="utf-8"
    )
    metrics = compute_metrics(
        [record["label"] for record in records], predictions
    )
    metrics["baseline"] = "zero_shot_qwen"
    metrics["model"] = args.model
    metrics["valid_json"] = valid_json
    (results_dir / "zero_shot_qwen_metrics.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
