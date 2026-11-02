# CyberGuardian — Progress Tracker

Update this file after every meaningful implementation or specification change. Progress is sprint/exit-check based; do not invent calendar dates or mark a sprint complete before its exit check passes.

## Current Phase

- **S0 (Foundations) is implemented and its exit check is observed.** The repository now has a working skeleton for later sprints.
- The S0 exit check passed in this session: `docker compose up` started the database, API, and dashboard, and a test alert posted through the API rendered in the dashboard.
- S1 (Code Data and Baselines) has not started.

## Current Goal

- Confirm the S0 result with the owner, then begin S1: obtain and clean the CVEfixes Python subset and run the Semgrep and zero-shot baselines.
- Do not claim S1 work until the S0 result is accepted.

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

## In Progress

- None. S0 is complete and S1 has not started.

## Next Up

1. Obtain the CVEfixes dataset and select the Python subset.
2. Deduplicate near identical functions and split train, validation, and test by repository.
3. Build the metric harness and run Semgrep and zero-shot Qwen2.5-Coder baselines.
4. Record the S1 results table with split details and exact commands.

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

Notes:

- The context pack lives at repository root as `AGENTS.md`, `README.md`, and `context/` with the six context files.
- `References/` is the owner managed reference folder and `assets/` holds repository images. Both stay outside the implementation workflow.
- `deploy/.env` is local and gitignored. Only `deploy/.env.example` is committed.
