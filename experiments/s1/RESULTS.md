# S1 — Code Data and Baseline Results

This records the reproducible baseline results for the held-out detection test
split. The split files are owner-held and are not tracked in this repository;
the commands below point at their location.

## Split details

- Source dataset: CyberGuardian left-shift instruction-tuning v1 (1,610 records).
- Grouping: SHA-256 of the Python code in the user prompt; groups never cross
  splits. Seed `42`, ratios train/validation/test = `0.8 / 0.1 / 0.1`.
- Records: train `1,288` / validation `159` / test `163`.
- Detection / fixing task split: train `1,136 / 152`, validation `141 / 18`,
  test `143 / 20`.
- Test detection label balance: `59` vulnerable / `84` safe (41.26% positive).
- No code-hash overlap between splits (from `split_manifest.json`).

Only the `143` detection records are scored. The `20` fixing records are not
classification examples and are excluded from these metrics.

## Baselines (test split, 143 detection records)

| Baseline | Accuracy | Precision | Recall | F1 | FPR | TP / TN / FP / FN |
|---|---|---|---|---|---|---|
| Semgrep 1.189.0 (`lang/security` + `flask/security`) | 0.4895 | 0.3333 | 0.2373 | 0.2772 | 0.3333 | 14 / 56 / 28 / 45 |
| Qwen2.5-Coder-1.5B zero-shot | pending | pending | pending | pending | pending | pending |
| CyberGuardian LoRA SFT v1 (Unsloth, Qwen2.5-Coder-1.5B) | 0.7343 | 0.9565 | 0.3729 | 0.5366 | 0.0119 | 22 / 83 / 1 / 37 |

Notes:

- The Semgrep row is produced by this repository (`experiments/s1/s1_eval.py`).
  The rule set includes low-confidence `audit` rules, which raises the false
  positive rate.
- The LoRA SFT row is taken from the owner's Kaggle training notebook
  (`/home/zoro/References/data/left-shift/training.ipynb`); the adapter is
  `models/cyberguardian-lora-adapter-v1.zip`. The model shows a strong negative
  bias: it predicts "not vulnerable" for almost everything, so recall is low
  even though precision is high.
- The zero-shot Qwen row requires a GPU. The runner is
  `experiments/s1/run_zero_shot_qwen.py`; run it on Kaggle/GPU to fill the row.

## Commands

Semgrep baseline (default machine, using the owner-held Semgrep install):

```bash
python experiments/s1/s1_eval.py semgrep \
  --test /home/zoro/References/data/left-shift/processed/training/splits/test.jsonl \
  --rules \
    /home/zoro/References/data/left-shift/tools/semgrep/rules/python/lang/security \
    /home/zoro/References/data/left-shift/tools/semgrep/rules/python/flask/security
```

This writes `experiments/s1/results/semgrep_metrics.json` and
`experiments/s1/results/semgrep_predictions.json`.

Zero-shot Qwen (GPU required):

```bash
python experiments/s1/run_zero_shot_qwen.py \
  --test /home/zoro/References/data/left-shift/processed/training/splits/test.jsonl \
  --model Qwen/Qwen2.5-Coder-1.5B-Instruct
```

## Environment observed

- Semgrep: 1.189.0 (pysemgrep), run through
  `/home/zoro/References/data/left-shift/tools/.venv-tools/bin/python`.
- Semgrep rules: the downloaded `semgrep-rules` Python set (owner-held under
  `.../data/left-shift/tools/semgrep/rules`).
- The default machine has no GPU and no `torch`, so the zero-shot row is not
  produced locally.
