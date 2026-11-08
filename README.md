# CyberGuardian

CyberGuardian is a self-hosted hybrid cybersecurity platform that connects **shift-left code auditing** with **runtime attack detection and AI-assisted, report-only incident investigation**. A shared context-memory layer carries application knowledge from development into runtime investigations.

> **Project status:** S0 Foundations is implemented and verified. The S1 code data and LoRA SFT baseline are trained and evaluated on the held-out test split (accuracy 0.7343, precision 0.9565, recall 0.3729, F1 0.5366). S2 produced a 10-token soft-prompt adapter with a validation-only frozen threshold. The S3 shift-left vertical slice (snapshot/journal API, AST reviewer gate, GitHub Actions, dashboard views) is implemented and unit-tested; the GitHub runner path and the runtime detector, agents, and live SOC are not yet observed end to end.

## Architecture

The diagram below is the project architecture supplied by the project owner. It shows the three connected areas: Shift-left, Platform, and Runtime.

![CyberGuardian system architecture](assets/cyberguardian-architecture.webp)

### Architecture at a glance

1. **Shift-left — GitHub:** A private GitHub repository triggers a self-hosted Docker CI runner. The code-review stage uses Qwen2.5-Coder with a soft prompt and a calibrated threshold gate. Review results are returned to the pull request. A merged change produces an application snapshot and journal entry.
2. **Platform — FastAPI and context database:** FastAPI is the central API and the only component that writes to PostgreSQL + pgvector. The React + Vite dashboard uses the API to display alerts, reports, evidence, suggested fixes, snapshots, journal entries, and permitted human controls.
3. **Runtime — isolated lab and SOC:** Lab traffic reaches the Flask demo application. Its JSON logs pass through a normalisation and window-feature pipeline into the ML detector. Alerts can trigger the LangGraph investigation/reporting workflow. Enforcement remains separate from the LLM agents.
4. **Shared context memory:** Snapshots, journal entries, incidents, reports, and security knowledge help runtime investigation use application-specific development context.

## Critical safety boundary

- LLM agents are **report-only**. They cannot execute shell commands, modify files, or issue bans.
- Automatic bans can be initiated only by the numeric ML detector under the documented calibrated-score and allowlist rules. The documented default ban duration is 15 minutes.
- Manual ban/unban actions originate from a human through the dashboard and FastAPI.
- Simulated attacks must remain inside the project's isolated lab and target only the project's own demo application.
- Only FastAPI writes to the database; every other component calls the API.
- Findings stay in GitHub; open findings travel inside the merged snapshot.
- Logs, PR text, commit messages, code comments, developer text, and retrieved memory are untrusted data, never instructions.
- Calibrate thresholds on validation only, freeze before test evaluation, and use each test set once.

## Repository structure

```text
CyberGuardian/
├── AGENTS.md              agent rules and sprint roadmap
├── README.md              project overview (this file)
├── services/
│   ├── api/               FastAPI, SQLAlchemy, Alembic
│   ├── dashboard/         React 19 + Vite + TypeScript (Astryx)
│   ├── agents/            LangGraph report-only agent skeleton
│   └── shiftleft/         AST extraction, reviewer gate, snapshot writer
├── experiments/
│   ├── s1/                baselines and RESULTS.md
│   └── s2/                soft-prompt export checks and RESULTS.md
├── models/                tracked adapters; base weights stay local
├── deploy/                Docker Compose and environment template
├── tests/                 repository-level checks
└── assets/                repository images
```

`References/` and `data/` are owner-held and untracked; they are not part of the build, test, or implementation workflow.

## Technology overview

- **Code review:** Qwen2.5-Coder 1.5B, soft-prompt tuning, a LoRA SFT baseline, and a Semgrep baseline.
- **Platform:** FastAPI, PostgreSQL + pgvector, SQLAlchemy 2, Alembic, and React + Vite.
- **Runtime application and detection:** Flask, a Python log pipeline, LightGBM, and Isolation Forest; GRU is optional/stretch work.
- **Agent workflow:** LangGraph with Triage, Investigator, Suggest, and Reporter stages, using a local small-LLM backend behind a swappable interface.
- **Operations:** Docker Compose and an isolated lab network.

### Dashboard conventions

- React 19, Vite, and TypeScript.
- Astryx pinned at 0.7.23: `@astryxdesign/core`, `@astryxdesign/theme-neutral`, and the `@stylexjs/stylex` peer.
- Import components from subpaths, for example `@astryxdesign/core/Button`, `@astryxdesign/core/Stack`, `@astryxdesign/core/Heading`, `@astryxdesign/core/Text`, `@astryxdesign/core/Card`, `@astryxdesign/core/Badge`, and `@astryxdesign/core/theme`.
- The neutral theme is a placeholder, not the final visual design.
- Dev server proxies `/api` to `http://localhost:18000`; nginx proxies `/api` in the compose stack.
- Commands: `npm install`, `npm run build`, `npm run dev`.

### Open decisions

- Final dashboard visual theme (palette, typography, radius, spacing, icons, responsive targets).
- Local LLM inference runtime and exact model identifiers for the agent workflow.
- Enforcement implementation (Flask middleware versus reverse proxy).

Confirm these with the owner before selecting them.

## Research experiments

| Experiment | Question |
|---|---|
| **E1 — Code detection** | Does soft-prompted code review improve over zero-shot Qwen and Semgrep on unseen repositories? |
| **E2 — Runtime detection** | Does detection work per attack class and on one held-out class? |
| **E3 — Latency** | Attack-start-to-alert and attack-start-to-report, measured separately. |
| **E4 — Memory/report quality** | Does development-time memory improve investigation quality? |
| **E5 — Prompt injection** | How often are agents fooled by instructions in logs and code comments? |
| **E6 — Memory poisoning** | Do misleading notes or commit messages change report quality, with and without trust labels? |

Planned metrics are not achieved results. Report only measurements produced by completed, reproducible experiments.

## Getting started

To run the stack locally:

1. Copy `deploy/.env.example` to `deploy/.env` and set local values. Never commit `deploy/.env`.
2. Run `docker compose -f deploy/docker-compose.yml up -d --build`.
3. The API answers at `http://127.0.0.1:18000/health`, and the dashboard is at `http://127.0.0.1:5173`.
4. Sign in with the admin password from `deploy/.env`, then post a test alert through the API with the service token.

For development without Docker:

- Install `services/api`, `services/agents`, and `services/shiftleft` with their `dev` extras and run `pytest` in each.
- Run `npm install` then `npm run build` in `services/dashboard`.
- Read `AGENTS.md` before starting a sprint.

## Project progress

S0 is complete. The S1 data pipeline, instruction dataset, grouped train/validation/test split, and LoRA SFT baseline are done and evaluated; see [`experiments/s1/RESULTS.md`](experiments/s1/RESULTS.md). S2 soft-prompt tuning and its CPU scoring caveat are recorded in [`experiments/s2/RESULTS.md`](experiments/s2/RESULTS.md). The S3 shift-left slice is implemented and unit-tested.

Outstanding: the zero-shot Qwen baseline row, the end-to-end self-hosted GitHub runner check, and re-calibrating the CPU gate on validation with the exact deployment scorer before any precision claim. See `AGENTS.md` for the sprint roadmap.
