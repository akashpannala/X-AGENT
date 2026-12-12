# CyberGuardian

CyberGuardian is a self-hosted hybrid cybersecurity platform that connects **shift-left code auditing** with **runtime attack detection and AI-assisted, report-only incident investigation**. A shared context-memory layer carries application knowledge from development into runtime investigations.

> **Project status:** CyberGuardian is under active development. Release **v1.0.0** ships the **shift-left stack** (sprints S0–S3) through a dashboard-driven GitHub connector: connect a repository with a bot token, review with the Qwen2.5-Coder soft-prompt gate, post one comment, set the `cyberguardian/gate` status, and on merge write a snapshot plus journal entry through the API.
>
> The current `dev` branch adds **multi-tenant project plumbing and an S4–S6b working skeleton, not sprint-complete results**: manually provisioned Supabase accounts with owner-scoped projects; project-scoped shift-left, runtime logs, alerts, reports, memory, allowlist, and bans; a Vercel runtime log collector with Firewall ban sync; detector activation; dashboard project/workspace views; and a three-slot model gateway. **Default model modes are honest stubs:** the reviewer and agent stubs return no finding and no report, the detector stub returns score 0 and never auto-bans, and **no reports are seeded**. Real sprint exit checks, real model/API keys, live Vercel verification, and real datasets are still required before claiming S4–S6b complete.

## Architecture

The diagram below is the project architecture supplied by the project owner. It shows the three connected areas: Shift-left, Platform, and Runtime.

![CyberGuardian system architecture](assets/cyberguardian-architecture.webp)

### Architecture at a glance

1. **Shift-left — GitHub:** A private GitHub repository is connected from a project page with a bot-account token, and a connector worker reviews pull requests. The code-review stage uses Qwen2.5-Coder with a soft prompt and a frozen threshold gate. Review results are returned to the pull request. A merged change produces an application snapshot and journal entry scoped to the project.
2. **Platform — FastAPI and context database:** FastAPI is the central API and the only component that writes to PostgreSQL + pgvector. Each project belongs to the authenticated user who created it; project data and actions are scoped to that owner. The React + Vite dashboard uses the API to manage projects and display reviews, snapshots, journal entries, runtime logs, alerts, reports, evidence, suggested fixes, and permitted human controls.
3. **Runtime — isolated lab and SOC:** Lab traffic reaches the Flask demo application. Structured JSON logs pass through normalisation and window-feature processing into the ML detector. Alerts can trigger the LangGraph investigation/reporting workflow. Enforcement remains separate from the LLM agents.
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
- Secrets stay out of source, logs, memory, snapshots, and browser bundles. Repository and Vercel tokens are encrypted at rest and write-only to the dashboard.

## Repository structure

```text
CyberGuardian/
├── AGENTS.md              agent rules and sprint roadmap
├── README.md              project overview (this file)
├── services/
│   ├── api/               FastAPI, SQLAlchemy, Alembic, project/reports/enforcement/memory routes
│   ├── dashboard/         React 19 + Vite + TypeScript (Astryx), Supabase Auth
│   ├── agents/            LangGraph report-only agent worker
│   ├── connector/         pull-request connector and trigger server
│   ├── collector/         Vercel runtime log collector and Firewall ban sync
│   ├── shiftleft/         AST extraction, reviewer gate, snapshot writer
│   ├── model_api/         pluggable 3-slot model gateway (stub by default)
│   ├── lab/               Flask demo app, traffic generator, window pipeline
│   └── detector/          feature/training code, LightGBM + Isolation Forest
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
- **Operations:** Docker Compose, an isolated lab network, and a Vercel runtime log collector.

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

Confirm these with the owner before selecting them.

## Getting started

To run the stack with Supabase:

1. Copy `deploy/.env.example` to `deploy/.env`; fill `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWT_SECRET` (if using a legacy HS256 project), `AUTH_MODE=supabase`, and random service/session/encryption secrets. Keep `SECRET_ENCRYPTION_KEY` stable after storing project tokens. Never commit `deploy/.env`.
2. Create dashboard users manually in Supabase Auth with signup disabled. There is no admin role: any authenticated user can create projects and can access only projects they own.
3. Run `docker compose -f deploy/docker-compose.yml up -d --build`. The API runs `alembic upgrade head` against `DATABASE_URL` on start.
4. The API answers at `http://127.0.0.1:18000/health`, model gateway at `:18100`, lab app at `:18200`, detector at `:18300`, and the dashboard at `http://127.0.0.1:5173`. Sign in with the Supabase user email/password.

Local-dev fallback without Supabase: set `AUTH_MODE=local`, omit `DATABASE_URL`, and run `docker compose --profile local-db -f deploy/docker-compose.yml up -d --build`; the dashboard falls back to password login when `SUPABASE_URL` is blank.

### Projects and the dashboard workspace

After signing in, create a project with a name, GitHub repository identifier, and bot-account PAT. A project has one repository and optionally one website. For Vercel collection/enforcement, also provide the Vercel project ID, optional team ID, token, and the site URL. Repository and Vercel tokens are encrypted at rest, are never returned in plaintext, and blank fields preserve stored tokens when editing.

The project workspace contains:

- **Shift-left:** review findings, merged snapshots, journal entries, and knowledge-base notes.
- **Runtime:** runtime logs and metrics, alerts, reports with acknowledge, suggestions, allowlist entries, and manual bans with Vercel sync status.

Manual ban durations are 15 minutes, 30 minutes, 24 hours, or a custom duration up to 7 days. Synced Vercel Firewall blocks use rule notes prefixed `cyberguardian:v1:<ban_id>`; the collector preserves unrelated rules and removes only its own expired or revoked rules. Vercel plans limit active IP blocks (typically 10 on Hobby, 40 on Pro; configurable with `COLLECTOR_MAX_IP_BLOCKS`), and limits or API failures are recorded as failed rather than reported as enforced.

### Runtime collection

The Vercel collector pulls runtime logs server-side per configured project; there is no public ingestion endpoint and no site middleware. Vercel platform logs do not include a client IP, so the demo app must emit structured JSON containing request fields and a trusted client IP (`src_ip`, `client_ip`, or `ip`). The API stores normalized request logs with 7-day retention by default and exposes owner-scoped reads. See `AGENTS.md` for the full runtime schema and safety rules.

### Model and detector modes

Skeleton mode is the default: `MODEL_API_MODE=stub`, `AGENTS_MODE=stub`, `DETECTOR_MODE=stub`. Reports stay empty until a real agents backend returns a report. For the optional AI Studio provider, set `MODEL_API_MODE=ai_studio`, `MODEL_API_AI_STUDIO_API_KEY`, `MODEL_API_LEFT_SHIFT_MODEL`, and `MODEL_API_AGENTS_MODEL` locally; no key or model ID is guessed, and detector scoring remains a stub. To train a local detector on lab features:

```bash
docker compose -f deploy/docker-compose.yml exec lab cyberguardian-lab --suite all
docker compose -f deploy/docker-compose.yml exec lab cyberguardian-lab-pipeline
docker compose -f deploy/docker-compose.yml exec detector cyberguardian-detector-train --dataset /data/windows.jsonl --output-dir /models/runtime
```

That training command is only valid once a labelled dataset exists and is split by run; calibration uses validation, and test metrics are descriptive until the sprint exit check is run. Training output under `models/runtime/` is gitignored. After a validated artifact exists, set `DETECTOR_MODE=artifact` to activate scoring. The detector worker defaults to `DETECTOR_SOURCE=api` and the API requires project-scoped runtime logs, builds project-scoped 10s/60s/300s windows, and posts project-scoped alerts; it remains inert with the stub scorer. To score a lab window file instead, set `DETECTOR_SOURCE=file` and `DETECTOR_PROJECT_ID` to the owning project.

For development without Docker:

- Install `services/api`, `services/agents`, `services/connector`, `services/collector`, `services/shiftleft`, `services/model_api`, `services/lab`, and `services/detector` with their `dev` extras and run `pytest` in each.
- Run `npm install` then `npm run build` in `services/dashboard`.
- Read `AGENTS.md` before starting a sprint.

### Deploying on AWS EC2

For a single-host EC2 deployment, use the production override. Only the dashboard is published, and nginx proxies `/api` to the API container; Postgres and the API stay on the internal Docker network.

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
```

See `deploy/README.md` for instance sizing, Supabase configuration, secrets, TLS, upgrades, and backups.

### Event-driven review (GitHub Action + tunnel)

The connector runs as a trigger server (`cyberguardian-connector --serve`) instead of polling GitHub. The dashboard nginx exposes the internal endpoint at `/hooks/trigger`, and the target repository's `.github/workflows/cyberguardian-review.yml` posts to it on PR events (`opened`, `synchronize`, `reopened`, `closed`) with the `X-Service-Token` header. The endpoint queues a forced connector poll and returns `202` immediately; the connector then reviews open project repositories and records merged PRs as project-scoped snapshots/journals.

For a zero-cost demo without a cloud VM, expose the local dashboard with a Cloudflare quick tunnel:

```bash
cloudflared tunnel --url http://localhost:5173
```

Set the target repository's `CYBERGUARDIAN_TRIGGER_URL` variable to `https://<tunnel-host>/hooks/trigger` and `CYBERGUARDIAN_SERVICE_TOKEN` secret to the API service token. Quick-tunnel URLs change when the tunnel restarts, and the machine with the containers must stay on.

### Shift-left connector

The dashboard connects a GitHub repository with a bot-account token (fine-grained PAT: Contents read, Pull requests read/write, Issues write, Commit statuses read/write, Metadata read). Connector runs are triggered by the GitHub Action through `/hooks/trigger` (the legacy polling loop is still available with `--once`):

- Reviews changed Python functions on each open PR and applies the frozen threshold gate; posts one comment (updated in place) and sets the `cyberguardian/gate` commit status. In the skeleton, `CONNECTOR_REVIEWER=http` calls the stub model gateway and returns no findings. Set `CONNECTOR_REVIEWER=qwen` with local Qwen base + S2 adapter weights for the real reviewer.
- Requests changes on blocking security findings or `ruff` quality issues. It never approves, merges, closes, or deletes.
- On merge, re-reads the stored review and writes a project-scoped snapshot plus journal entry through the API. A merge after a failed gate is recorded as an override.

Require the `cyberguardian/gate` status under branch protection to hard-block merges. The repository token is encrypted at rest by the API and returned only as ciphertext to the connector. The model is pure: it returns findings, and the deterministic gate decides the action. The connector mounts `models/` read-only; place the base Qwen weights at `models/base/qwen2.5-coder-1.5b-instruct` and keep the S2 adapter at `models/cyberguardian-s2-export`.

Local commands (from a checkout, after `pip install -e services/shiftleft`):

- `python -m app.cli review --repo . --diff pr.diff --threshold <value> --reviewer qwen --output findings.json`
- `python -m app.cli report --findings findings.json --pr <number> --sha <head-sha>`
- `python -m app.cli record --project-id <project-id> --repo . --commit <sha> --from-sha <prev-sha> --author <name> --post`

## Project progress

S0 foundations, S1 data, S2 adapter export, and S3 shift-left are complete; milestone release `v1.0.0` packages the shift-left stack only. S3 runs through the dashboard connector: repository connection, review, one PR comment, gate status, and on-merge snapshot plus journal entry through the API.

The `dev` skeleton adds plumbing for S4–S6b but does not claim their exit checks:

- Supabase Auth verification in FastAPI (with local test fallback), dashboard sign-in/token handling, manually provisioned users, and owner-scoped project CRUD with encrypted write-only repository/Vercel tokens.
- Project-scoped API resources for shift-left reviews/snapshots/journal, runtime logs, alerts, reports, agent runs, memory/knowledge base, allowlist, bans, and enforcement decisions.
- Three model API slots behind `services/model_api`: left-shift review, runtime detector score, and agents report. Stub mode returns no finding/report and never auto-bans. Optional AI Studio provider for reviewer/agents with explicit local key/model settings.
- Project-scoped Vercel runtime log collector (`services/collector`): streams deployment runtime logs or pulls bounded history, stores normalized request logs through the API with 7-day retention, and exposes owner-scoped log reads. It only stores structured app JSON containing a trusted client IP. The same collector reconciles manual/auto bans to Vercel Firewall with ownership markers and preserves unrelated rules.
- Project-scoped detector worker activation: pulls unexpired runtime logs from the API, builds 10s/60s/300s windows, posts deterministic project-scoped alerts, and asks the API for enforcement decisions. It remains inert with the stub scorer; artifact mode requires a validated local model file.
- S4 lab demo app, four lab attack generators, run IDs, normalization/reorder/window builders, and run-based split with held-out class.
- S5 feature extraction, LightGBM + Isolation Forest training with validation-only threshold calibration, detector worker, and API enforcement call.
- S6 agents worker/graph and S6b project-scoped memory context retrieval.
- Dashboard project list/editor and workspace detail panels for shift-left, logs/metrics, alerts, reports, allowlist, and manual bans.

Still required for real sprint completion: real labelled dataset runs and S4/E1 checks, calibrated detector artifacts and S5/E2 results, live Vercel collection/Firewall verification, demo app structured logs containing trusted client IP, real LLM backends and S6/E3 measurements, S6b/E4 scenarios, S7 hardening, S8 paper/demo, and real Supabase migration/connection verification. No seeded reports and no fabricated evaluation results.

See `AGENTS.md` for the sprint roadmap.
