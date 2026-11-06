# CyberGuardian — Progress Tracker

Update this file after every meaningful implementation or specification change. Progress is sprint/exit-check based; do not invent calendar dates or mark a sprint complete before its exit check passes.

## Current Phase

- **S0 (Foundations) is implemented and its exit check is observed.** The repository has a working skeleton for later sprints.
- **S1 (Code Data and Baselines) data, training, and a first evaluation are complete.** Code data was collected, preprocessed, normalized, audited, split, and used to train and evaluate a LoRA SFT baseline with Unsloth on Qwen2.5-Coder-1.5B.
- Owner decision: the LoRA SFT adapter is the S1 baseline; S2 will add soft-prompt tuning on top. The S1 Semgrep baseline is now run and recorded; the zero-shot Qwen baseline still needs a GPU run.
- The training notebook is owner-held outside the repository at `/home/zoro/References/data/left-shift/training.ipynb`; its evaluation outputs are the source of the S1 numbers recorded below.

## Current Goal

- Accept the S1 baseline with the owner, then start S2: soft-prompt tuning (10, 20, and 50 virtual tokens) on top of the Qwen2.5-Coder-1.5B baseline with a validation-calibrated threshold.

## Completed

- S0 foundations, verified in this session:
  - Services layout created: `services/api`, `services/dashboard`, `services/agents`, `deploy`, and `tests`.
  - Dependencies pinned for the API (`pyproject.toml`) and dashboard (`package.json` plus lockfile), with Python 3.12 in the API image and `deploy/.env.example` holding placeholders only.
  - `deploy/docker-compose.yml` defines the pgvector database, API, and dashboard on localhost only.
  - Alembic migration `0001_initial` enables the pgvector extension and creates snapshots, snapshot_diffs, journal_entries, kb_chunks, alerts, reports, agent_runs, bans, and allowlist.
  - FastAPI skeleton with health route, environment based admin login, signed admin session, service token checks, and the alerts store and list routes.
  - Swappable LLM backend interface plus an empty LangGraph with Triage, Investigator, Suggest, and Reporter nodes and no enforcement tools.
  - Astryx React 19 TypeScript dashboard with the neutral placeholder theme, admin sign in, and an alerts list.
- Consolidated the requirements from the earlier root level documents into the six `context/` files.
- Added `README.md`, `AGENTS.md`, and the six context documents.
- S1 code data and baseline, completed before this commit:
  - Data collected from OWASP Benchmark Python, CVEfixes-718 Python, OSV PyPI, PyResBugs, BugsInPy, and the PSF advisory database.
  - Preprocessing and normalization produced normalized candidate JSONL and a deduplicated code-pair candidate set.
  - Dataset governance and provenance audit recorded, covering license and attribution.
  - Instruction dataset v1: 1,610 records (1,420 detection plus 190 fixing).
  - Grouped 80/10/10 split by SHA-256 of the Python code, seed 42: train 1,288 / validation 159 / test 163, with no code-hash overlap between splits.
  - LoRA SFT trained on `unsloth/Qwen2.5-Coder-1.5B-Instruct` (4-bit) with Unsloth 2026.12.8, Transformers 5.18.0, TRL 1.19.0, and PEFT 0.21.2 on a Tesla T4. LoRA r=16, alpha=32, dropout=0.05, seven target modules, 18,464,768 trainable parameters (1.18%). Three epochs, 243 steps, effective batch 16, lr 2e-4 cosine, seed 3407, fp16; train loss 0.0947; validation loss per epoch 0.0455 / 0.0429 / 0.0445.
  - Held-out test evaluation over 143 detection records: accuracy 0.7343, precision 0.9565, recall 0.3729, F1 0.5366; confusion matrix TP 22 / TN 83 / FP 1 / FN 37; all 143 outputs were valid JSON.
  - Detection label balance: train 515 vulnerable / 621 safe, validation 68 / 73, test 59 / 84. The fixing task is train 152 / validation 18 / test 20.
  - Adapter exported to `models/cyberguardian-lora-adapter-v1.zip`.
  - S1 baseline results table recorded in `experiments/s1/RESULTS.md` with split details, using the harness `experiments/s1/s1_eval.py`. Semgrep 1.189.0 over the 143 detection test records: accuracy 0.4895, precision 0.3333, recall 0.2373, F1 0.2772, false-positive rate 0.3333; TP 14 / TN 56 / FP 28 / FN 45.

## In Progress

- S1 baseline results table is recorded. Remaining S1 items: the zero-shot Qwen row needs a GPU run (`experiments/s1/run_zero_shot_qwen.py`), and the LoRA baseline's low recall (0.37) and negative bias should be diagnosed before S2.

## Next Up

1. Run the zero-shot Qwen baseline on a GPU to fill the remaining results-table row.
2. Diagnose the low-recall and negative-bias behaviour; the templated "benchmark labels this example" evidence text may be a shortcut.
3. Start S2: soft-prompt tuning on top of the Qwen2.5-Coder-1.5B baseline.

## Open Questions

### Resolved in this session

- **Active repository:** `X-AGENT` is the source repository. It began with documentation only.
- **Frontend language:** TypeScript.
- **UI component library:** Astryx (Meta design system, MIT, beta), with React 19. The neutral theme is a placeholder and the final visual theme is still open.
- **Database access and migrations:** SQLAlchemy 2 with Alembic.
- **Repository layout:** services layout (`services/api`, `services/dashboard`, `services/agents`, `deploy`, `tests`).
- **Python base:** 3.12.

### Still open

- **Final visual design:** palette, typography, radius, spacing, icon set, and responsive targets. Astryx neutral is only a placeholder.
- **Local LLM runtime and models:** which local inference backend and exact model identifiers implement the swappable interface. Decide at the start of S6.
- **Enforcement implementation:** Flask middleware or reverse proxy. Decide before S5 enforcement work.
- **Auto-ban threshold:** default target is at least 90% precision on validation data; a lower target such as 80% is a fallback only if recall is too low, with the change recorded.
- **Tier 2 PR auto close:** optional stretch; must never delete branches, commits, or files.
- **E4 scenario count:** start around 30 scenarios and add more if variance is high; preregister metrics, cases, and scoring before results are inspected.
- **Raw log path and retention policy:** agree after checking storage constraints; raw and normalised files remain partitioned by run ID.
- **SSE reconnection behaviour:** `GET /stream` is specified for live updates; exact reconnect and replay semantics may need a decision during implementation.

## Architecture Decisions

Only decisions explicitly supported by the consolidated project specification or confirmed by the owner are recorded here:

- The system has three major parts: Shift left and GitHub, Platform, and Runtime and agentic SOC.
- Shift left uses a private GitHub repository, a self hosted Docker runner, Qwen2.5-Coder 1.5B with soft prompt tuning, and a validation calibrated threshold gate.
- Owner decision (S1): the trained LoRA SFT adapter on Qwen2.5-Coder-1.5B is the S1 baseline; S2 soft-prompt tuning builds on top; the Semgrep and zero-shot baselines are deferred.
- Findings remain in GitHub. Merged snapshots include open findings for that commit and are sent to the API with a journal entry.
- Platform uses FastAPI, PostgreSQL plus pgvector, and a React plus Vite static dashboard.
- The dashboard uses React 19, Vite, and TypeScript, with the Astryx design system pinned at 0.7.23 and the neutral theme as a placeholder.
- The API uses SQLAlchemy 2 for database access and Alembic for migrations, on Python 3.12.
- The repository uses a services layout with `services/api`, `services/dashboard`, `services/agents`, and `deploy`.
- FastAPI is the only database writer.
- Dashboard access is one administrator login; the password comes from environment configuration; network binding is localhost or the isolated lab only.
- Runtime demo app is Flask; Python baseline is 3.10 or newer.
- Runtime detector order is LightGBM first, Isolation Forest trained on normal traffic only, optional GRU later.
- Agent workflow is LangGraph with Triage, Investigator, Suggest, and Reporter; agents are report only.
- Auto ban is detector score only, allowlist aware, logged, revocable, and 15 minutes by default. Unknown anomalies never auto ban.
- Memory has snapshots, operational records, journal, and knowledge base and notes; exact joins are used for code and operational facts; vector top five is only for free text and knowledge.
- Neon is a development option; the final demo uses local PostgreSQL plus pgvector.
- Raw and normalised logs are Parquet or JSONL files partitioned by `run_id`.
- All lab attacks run only in the isolated project Docker network.
- Final demonstration target is offline; runtime LLMs are local.

No additional technical choices are approved by this tracker. Confirm new choices with the owner and update the affected context file before implementation.

## Session Notes

S0 verification commands and observed outcomes:

- `docker compose config` in `deploy/`: valid.
- `docker compose build`: the api and dashboard images built.
- `docker compose up -d`: the database reported healthy, and the api and dashboard started. The api host port is 18000 because host port 8000 was already used by an unrelated Portainer container.
- `alembic upgrade head` ran at api startup: upgrade `0001_initial` applied. `\dt` showed the nine domain tables plus `alembic_version`.
- `python -m pytest -q` in `services/api`: 7 passed.
- `python -m pytest -q` in `services/agents`: 3 passed.
- `npm run build` in `services/dashboard`: TypeScript check and Vite production build passed.
- `GET /health`: `{"status":"ok"}`.
- `POST /alerts` with the service token and `GET /alerts` with the admin token returned the test alert `s0-test-alert`. The dashboard proxy at `/api/alerts` returned the same alert.
- Headless Chrome loaded the dashboard, signed in, and confirmed the alert and source IP rendered with no console errors.

S1 verification (owner-held training notebook, `/home/zoro/References/data/left-shift/training.ipynb`):

- Environment: Unsloth 2026.12.8, Transformers 5.18.0, TRL 1.19.0, PEFT 0.21.2, Tesla T4 (two GPUs visible, one used).
- Dataset loaded from the owner Kaggle input `cyberguardian-training-v1/processed/training/splits`: train 1,288, validation 159, test 163.
- Training: 3 epochs, 243 steps, effective batch 16, about 1,165 s; train loss 0.0947; response-only masking verified.
- Held-out evaluation over the 143 detection test records: accuracy 0.7343, precision 0.9565, recall 0.3729, F1 0.5366; TP 22 / TN 83 / FP 1 / FN 37; valid JSON 143/143.
- The adapter was exported to `models/cyberguardian-lora-adapter-v1.zip`.
- Semgrep baseline command: `python experiments/s1/s1_eval.py semgrep` using the `lang/security` and `flask/security` rule sets. Observed: accuracy 0.4895, precision 0.3333, recall 0.2373, F1 0.2772, false-positive rate 0.3333; TP 14 / TN 56 / FP 28 / FN 45. Recorded in `experiments/s1/results/semgrep_metrics.json` and summarized in `experiments/s1/RESULTS.md`.

Notes:

- The context pack lives at repository root as `AGENTS.md`, `README.md`, and `context/` with the six context files.
- `References/` and `data/` are owner-held and no longer tracked in the repository; `assets/` holds repository images and stays outside the implementation workflow.
- `deploy/.env` is local and gitignored. Only `deploy/.env.example` is committed.
