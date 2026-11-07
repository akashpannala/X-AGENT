import csv
import json
import re
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel


# ============================================================
# CYBERGUARDIAN S2.3 — CPU VALIDATION INFERENCE
# Uses the trained 10-token soft-prompt adapter and the
# already-frozen S2.2 threshold. Does not train or recalibrate.
# ============================================================

ROOT = Path(__file__).resolve().parents[2]

BASE_DIR = ROOT / "models/base/qwen2.5-coder-1.5b-instruct"
ADAPTER_DIR = ROOT / "models/cyberguardian-s2-export"

DATA_FILE = Path(
    "/home/zoro/References/data/left-shift/"
    "experiments/s2/prepared/validation_detection.jsonl"
)

CALIBRATION_FILE = ADAPTER_DIR / "s2_2_calibration.json"

REPORT_DIR = ROOT / "experiments/s2/reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_CSV = REPORT_DIR / "s2_3_cpu_validation_scores.csv"
OUTPUT_JSON = REPORT_DIR / "s2_3_cpu_validation_report.json"

MAX_SCORE_LENGTH = 1024
NUM_THREADS = 4

TARGET_PATTERN = re.compile(
    r'("security_vulnerability"\s*:\s*)(true|false)',
    re.IGNORECASE,
)


def read_jsonl(path):
    records = []
    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at line {line_number} in {path}"
                ) from exc
    return records


def extract_target(record):
    return record["messages"][-1]["content"]


def get_boolean_target(record):
    target = json.loads(extract_target(record))
    value = target.get("security_vulnerability")
    if not isinstance(value, bool):
        raise ValueError(
            f"Expected boolean security_vulnerability, got {value!r}"
        )
    return value


def build_candidate(record, boolean_value):
    messages = record["messages"]
    target = messages[-1]["content"]

    match = TARGET_PATTERN.search(target)
    if match is None:
        raise ValueError(f"Missing boolean target: {target[:200]}")

    candidate_target = (
        target[:match.start(2)]
        + boolean_value
        + target[match.end(2):]
    )

    candidate_messages = messages[:-1] + [
        {"role": "assistant", "content": candidate_target}
    ]

    full_text = tokenizer.apply_chat_template(
        candidate_messages,
        tokenize=False,
        add_generation_prompt=False,
    )

    value_char = full_text.rfind(candidate_target) + match.start(2)

    encoded = tokenizer(
        full_text,
        add_special_tokens=False,
        return_offsets_mapping=True,
    )

    split_index = None
    for i, (start, end) in enumerate(encoded["offset_mapping"]):
        if start <= value_char < end:
            split_index = i
            break

    if split_index is None:
        raise ValueError("Could not locate boolean token in candidate.")

    return (
        encoded["input_ids"][:split_index],
        encoded["input_ids"][split_index:],
    )


# ------------------------------------------------------------
# Load model locally on CPU
# ------------------------------------------------------------

print("=" * 64)
print("CYBERGUARDIAN S2.3 — OPTIMIZED CPU INFERENCE")
print("=" * 64)

torch.set_num_threads(NUM_THREADS)

print("PyTorch:", torch.__version__)
print("CUDA available:", torch.cuda.is_available())
print("CPU threads:", torch.get_num_threads())

if torch.cuda.is_available():
    raise RuntimeError(
        "This script is intended to run on CPU, but CUDA is available."
    )

for required_path in (BASE_DIR, ADAPTER_DIR, DATA_FILE, CALIBRATION_FILE):
    if not required_path.exists():
        raise FileNotFoundError(f"Required path not found: {required_path}")

print("\nLoading tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(
    BASE_DIR,
    local_files_only=True,
    use_fast=True,
)

if not tokenizer.is_fast:
    raise RuntimeError("A fast tokenizer is required for offset mapping.")
if not tokenizer.chat_template:
    raise RuntimeError("Tokenizer chat template is missing.")

print("Tokenizer loaded.")
print("\nLoading base model on CPU...")
base_model = AutoModelForCausalLM.from_pretrained(
    BASE_DIR,
    dtype=torch.bfloat16,
    low_cpu_mem_usage=True,
    local_files_only=True,
)

print("Loading trained S2 prompt adapter...")
model = PeftModel.from_pretrained(
    base_model,
    ADAPTER_DIR,
    is_trainable=False,
    local_files_only=True,
)

model.eval()
model.gradient_checkpointing_disable()
model.config.use_cache = False

DEVICE = next(model.parameters()).device

if DEVICE.type != "cpu":
    raise RuntimeError(f"Expected CPU model, got {DEVICE}.")

trainable_parameters = sum(
    parameter.numel()
    for parameter in model.parameters()
    if parameter.requires_grad
)
if trainable_parameters != 0:
    raise RuntimeError(
        f"Expected zero trainable parameters, got {trainable_parameters}."
    )

print("S2 model loaded successfully.")
print("Device:", DEVICE)
print("Dtype:", next(model.parameters()).dtype)
print("Trainable parameters:", trainable_parameters)


# ------------------------------------------------------------
# Optimized full-sequence candidate likelihood scoring
# ------------------------------------------------------------

@torch.inference_mode()
def score_candidate(prefix_ids, suffix_ids):
    """
    Compute the sum of next-token log probabilities for the
    complete candidate suffix, conditioned on the prefix.

    This is mathematically equivalent to sequential cached
    scoring, but processes the sequence in one forward pass.
    """
    if not prefix_ids or not suffix_ids:
        raise ValueError("Empty prefix or candidate suffix.")

    prefix_len = len(prefix_ids)
    total_length = prefix_len + len(suffix_ids)

    if total_length > MAX_SCORE_LENGTH:
        raise ValueError(
            f"Scoring sequence length {total_length} exceeds "
            f"{MAX_SCORE_LENGTH} tokens."
        )

    input_ids = torch.tensor(
        [prefix_ids + suffix_ids],
        dtype=torch.long,
        device=DEVICE,
    )
    attention_mask = torch.ones_like(input_ids)

    outputs = model(
        input_ids=input_ids,
        attention_mask=attention_mask,
        use_cache=False,
    )

    # Logits at position t predict the token at position t+1.
    suffix_logits = outputs.logits[
        0,
        prefix_len - 1 : total_length - 1,
        :,
    ].float()

    targets = torch.tensor(
        suffix_ids,
        dtype=torch.long,
        device=DEVICE,
    )

    log_probs = torch.log_softmax(suffix_logits, dim=-1)
    token_logprobs = log_probs.gather(
        dim=-1,
        index=targets.unsqueeze(-1),
    ).squeeze(-1)

    return token_logprobs.sum().item()


# ------------------------------------------------------------
# Load validation records and frozen calibration
# ------------------------------------------------------------

records = read_jsonl(DATA_FILE)
calibration = json.loads(
    CALIBRATION_FILE.read_text(encoding="utf-8")
)

if len(records) != 141:
    raise ValueError(
        f"Expected 141 validation records, found {len(records)}."
    )

if calibration.get("validation_records") != 141:
    raise ValueError("Calibration record count is not 141.")
if calibration.get("threshold_found") is not True:
    raise ValueError("Calibration does not contain a valid threshold.")
if calibration.get("test_data_used") is not False:
    raise ValueError("Unexpected calibration test_data_used value.")

FROZEN_THRESHOLD = float(calibration["frozen_threshold"])

print("\nValidation records:", len(records))
print("Frozen threshold:", FROZEN_THRESHOLD)
print("\nStarting optimized scoring...")


# ------------------------------------------------------------
# Score validation records
# ------------------------------------------------------------

validation_scores = []
validation_labels = []

start_time = time.time()

for index, record in enumerate(records):
    true_prefix, true_suffix = build_candidate(record, "true")
    false_prefix, false_suffix = build_candidate(record, "false")

    if true_prefix != false_prefix:
        raise AssertionError(
            f"Candidate prefixes differ at validation record {index}."
        )

    longest_suffix = max(len(true_suffix), len(false_suffix))
    allowed_prefix = MAX_SCORE_LENGTH - longest_suffix

    if allowed_prefix <= 0:
        raise ValueError(
            f"Candidate suffix too long at validation record {index}."
        )

    # Preserve the S2.2 prefix truncation rule.
    prefix_ids = true_prefix[-allowed_prefix:]

    true_logprob = score_candidate(prefix_ids, true_suffix)
    false_logprob = score_candidate(prefix_ids, false_suffix)

    # Preserve the original [false, true] softmax ordering.
    probabilities = torch.softmax(
        torch.tensor(
            [false_logprob, true_logprob],
            dtype=torch.float64,
        ),
        dim=0,
    )

    p_vulnerable = float(probabilities[1].item())

    validation_scores.append(p_vulnerable)
    validation_labels.append(get_boolean_target(record))

    elapsed = time.time() - start_time
    print(
        f"Scored {index + 1}/{len(records)} "
        f"| record time: {elapsed / (index + 1):.2f}s avg "
        f"| elapsed: {elapsed:.1f}s",
        flush=True,
    )

validation_scores = np.asarray(validation_scores, dtype=float)
validation_labels = np.asarray(validation_labels, dtype=bool)

if len(validation_scores) != 141:
    raise AssertionError("Did not score all 141 validation records.")
if not np.isfinite(validation_scores).all():
    raise AssertionError("Non-finite validation score detected.")


# ------------------------------------------------------------
# Apply the existing frozen threshold (no recalibration)
# ------------------------------------------------------------

predictions = validation_scores >= FROZEN_THRESHOLD

tp = int(np.sum(predictions & validation_labels))
fp = int(np.sum(predictions & ~validation_labels))
fn = int(np.sum(~predictions & validation_labels))
tn = int(np.sum(~predictions & ~validation_labels))

precision = tp / (tp + fp) if tp + fp else 0.0
recall = tp / (tp + fn) if tp + fn else 0.0
f1 = (
    2 * precision * recall / (precision + recall)
    if precision + recall
    else 0.0
)
fpr = fp / (fp + tn) if fp + tn else 0.0


# ------------------------------------------------------------
# Save scores and report
# ------------------------------------------------------------

with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow([
        "record_index",
        "actual_vulnerable",
        "vulnerability_probability",
        "predicted_vulnerable",
    ])

    for i, (label, score, prediction) in enumerate(
        zip(validation_labels, validation_scores, predictions)
    ):
        writer.writerow([
            i,
            bool(label),
            float(score),
            bool(prediction),
        ])

elapsed_total = time.time() - start_time

report = {
    "experiment": "S2.3 CPU inference verification",
    "scoring_method": "Full-sequence candidate suffix log-likelihood",
    "base_model": str(BASE_DIR),
    "adapter": str(ADAPTER_DIR),
    "device": "cpu",
    "dtype": str(next(model.parameters()).dtype),
    "trainable_parameters": trainable_parameters,
    "validation_records": len(records),
    "max_score_length": MAX_SCORE_LENGTH,
    "frozen_threshold": FROZEN_THRESHOLD,
    "threshold_recalibrated": False,
    "metrics_at_frozen_threshold": {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positive_rate": fpr,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
    },
    "score_statistics": {
        "minimum": float(validation_scores.min()),
        "maximum": float(validation_scores.max()),
        "mean": float(validation_scores.mean()),
    },
    "elapsed_seconds": elapsed_total,
    "kaggle_score_parity": (
        "Not checked; original Kaggle s2_2_validation_scores.csv "
        "has not yet been supplied locally."
    ),
}

OUTPUT_JSON.write_text(
    json.dumps(report, indent=2),
    encoding="utf-8",
)

print("\n" + "=" * 64)
print("S2.3 CPU VALIDATION COMPLETE")
print("=" * 64)
print("Records:", len(records))
print("Frozen threshold:", FROZEN_THRESHOLD)
print("Precision:", round(precision, 4))
print("Recall:", round(recall, 4))
print("F1:", round(f1, 4))
print("False positive rate:", round(fpr, 4))
print("TP / FP:", tp, "/", fp)
print("TN / FN:", tn, "/", fn)
print("Elapsed seconds:", round(elapsed_total, 2))
print("\nSaved:")
print(OUTPUT_CSV)
print(OUTPUT_JSON)
