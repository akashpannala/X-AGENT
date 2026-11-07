# S2 — Soft-Prompt Tuning Results

## Artifacts

- Base model: `models/base/qwen2.5-coder-1.5b-instruct` (tracked? no — gitignored, provisioned locally).
- Adapter: `models/cyberguardian-s2-export/` plus `models/cyberguardian-s2-export.zip` (tracked).
- Run metadata: `models/cyberguardian-s2-export/run_metadata.json`.
- Calibration: `models/cyberguardian-s2-export/s2_2_calibration.json`.
- CPU verification: `experiments/s2/reports/s2_3_cpu_validation_report.json` and `..._scores.csv`.

## Training (owner Kaggle)

- Method: PEFT prompt tuning, 10 virtual tokens, base model frozen.
- Trainable parameters: 15,360.
- Max sequence length: 1,024.
- Global steps: 426; training loss 0.0984; validation loss 0.0598.
- Environment: Transformers 5.20.2, PEFT 0.21.2, Torch 2.11.0+cu130, Tesla T4.

## Validation calibration (S2.2)

- Validation-only, 141 detection records; test data not used.
- Target precision 0.90.
- Frozen threshold: `0.6382153459988354`.
- Metrics at threshold: precision 0.900, recall 0.397, F1 0.551, FPR 0.0411;
  TP 27 / FP 3 / TN 70 / FN 41.

## CPU verification (S2.3)

- Scoring: full-sequence candidate suffix log-likelihood, CPU bfloat16, max length 1,024.
- At the frozen Kaggle threshold: precision 0.455, recall 0.897, F1 0.604, FPR 1.000;
  TP 61 / FP 73 / TN 0 / FN 7.
- Score range 0.5597–0.8193 (mean 0.7204).
- Elapsed: 13,150 s for 141 records (about 93 s per record).
- Kaggle score parity was not checked; the Kaggle validation scores were not supplied locally.

## Interpretation (honest reporting, R19)

- The S2.2 threshold is tied to the Kaggle scoring formulation. The S2.3 CPU
  scorer differs, so the same numeric threshold does not transfer and flags every
  validation record.
- Owner decision: proceed with the base model plus the S2 adapter and do not
  block S3 on parity. The shift-left gate therefore uses the frozen value
  `0.6382153459988354` and this caveat is carried forward.
- Do not claim a precision target for the CPU gate until it is re-calibrated on
  the exact deployment scorer using validation data only (R14).

## S3 reviewer path

- `services/shiftleft/app/reviewer.py` loads the frozen base plus the S2 adapter
  and scores a single boolean candidate. A smoke run on one function took about
  33 s on CPU and produced confidence 0.6291 at the 0.6382 threshold.
