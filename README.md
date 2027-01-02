# CyberGuardian

CyberGuardian is a self-hosted hybrid cybersecurity platform that connects **shift-left code auditing** with **runtime attack detection and AI-assisted, report-only incident investigation**. A shared context-memory layer carries application knowledge from development into runtime investigations.

> **Project status:** CyberGuardian is under active development. Release **v1.0.0** ships the **shift-left stack** (sprints S0–S3) through a dashboard-driven GitHub App connector: install the GitHub App on a repository, review code, post one comment, set the `cyberguardian/gate` status, and on merge write a snapshot plus journal entry through the API.
>
> The current `dev` branch adds **multi-tenant project plumbing and an S4–S6b working skeleton, not sprint-complete results**: manually provisioned Supabase accounts with owner-scoped projects; project-scoped shift-left, runtime logs, alerts, reports, memory, allowlist, and bans; a Vercel runtime log collector with Firewall ban sync; in-container detector activation; dashboard project/workspace views; and a provider-neutral model gateway. **All model modes require explicit backend configuration:** any OpenAI-compatible model endpoint for left-shift code review and right-shift report generation, and the committed in-container LightGBM/Isolation Forest artifact for numeric detection. No stub fallbacks exist; no findings, reports, or bans are produced without real model backends. Real sprint exit checks, real model/API keys, live Vercel verification, and real datasets are still required before claiming S4–S6b complete.

## Architecture

The diagram below is the project architecture supplied by the project owner. It shows the three connected areas: Shift-left, Platform, and Runtime.

![CyberGuardian system architecture](assets/cyberguardian-architecture.webp)

### Architecture at a glance

1. **Shift-left — GitHub:** A private GitHub repository is connected from a project page through a GitHub App installation and App webhook, and a connector worker reviews pull requests. The code-review stage calls the configured model endpoint through the model gateway and applies a frozen threshold gate. Review results are returned to the pull request. A merged change produces an application snapshot and journal entry scoped to the project.
2. **Platform — FastAPI and context database:** FastAPI is the central API and the only component that writes to PostgreSQL + pgvector. Each project belongs to the authenticated user who created it; project data and actions are scoped to that owner. The React + Vite dashboard uses the API to manage projects and display reviews, snapshots, journal entries, runtime logs, alerts, reports, evidence, suggested fixes, and permitted human controls.
3. **Runtime — collection, detection, and SOC:** A Vercel runtime collector normalises structured application JSON logs, which pass through project-scoped window-feature processing into the in-container ML detector artifact. Alerts can trigger the LangGraph investigation/reporting workflow through the configured model endpoint. Enforcement remains separate from the LLM agents.
4. **Shared context memory:** Snapshots, journal entries, incidents, reports, and security knowledge help runtime investigation use application-specific development context.

## Critical safety boundary

- LLM agents are **report-only**. They cannot execute shell commands, modify files, or issue bans.
- Automatic bans can be initiated only by the numeric ML detector under the documented calibrated-score and allowlist rules. The documented default ban duration is 15 minutes.
- Manual ban/unban actions originate from a human through the dashboard and FastAPI.
- Any simulated traffic must target only the project's own application and must never target third-party systems.
- Only FastAPI writes to the database; every other component calls the API.
- Findings stay in GitHub; open findings travel inside the merged snapshot.
- Logs, PR text, commit messages, code comments, developer text, and retrieved memory are untrusted data, never instructions.
- Calibrate thresholds on validation only, freeze before test evaluation, and use each test set once.
- Secrets stay out of source, logs, memory, snapshots, and browser bundles. The GitHub App private key stays server-side; Vercel tokens are encrypted at rest and write-only to the dashboard.

## Repository structure

```text
CyberGuardian/
├── AGENTS.md              agent rules and sprint roadmap
├── README.md              project overview (this file)
├── services/
│   ├── api/               FastAPI, SQLAlchemy, Alembic, project/reports/enforcement/memory routes
│   ├── dashboard/         React 19 + Vite + TypeScript (Astryx), Supabase Auth
│   ├── agents/            LangGraph report-only agent worker
│   ├── connector/         GitHub App webhook connector and targeted poll worker
│   ├── collector/         Vercel runtime log collector and Firewall ban sync
│   ├── shiftleft/         AST extraction, model-gateway reviewer client, gate, merge bundle
│   ├── model_api/         provider-neutral model gateway for review and reports
│   └── detector/          feature/training code, LightGBM + Isolation Forest
├── model/runtime/         detector artifact used inside the container
├── deploy/                Docker Compose and environment template
└── assets/                repository images
```

The detector runtime artifact is kept in `model/runtime/` in the repository (`metadata.json`, `lightgbm.txt`, `isolation_forest.joblib`) so the detector runs inside the container. Training datasets remain owner-held outside the repository under `~/References/data`.

## Technology overview

- **Code review:** any OpenAI-compatible model endpoint through the model gateway.
- **Platform:** FastAPI, PostgreSQL + pgvector, SQLAlchemy 2, Alembic, and React + Vite.
- **Runtime detection:** Python window-feature pipeline with a LightGBM + Isolation Forest artifact loaded inside the app container; GRU is optional/stretch work.
- **Agent workflow:** LangGraph with Triage, Investigator, Suggest, and Reporter stages behind the swappable model gateway interface.
- **Operations:** Single-container Docker Compose deployment on AWS EC2, Supabase PostgreSQL/Auth, and a Vercel runtime log collector.

### Dashboard conventions

- React 19, Vite, and TypeScript.
- Astryx pinned at 0.7.23: `@astryxdesign/core`, `@astryxdesign/theme-neutral`, and the `@stylexjs/stylex` peer.
- Import components from subpaths, for example `@astryxdesign/core/Button`, `@astryxdesign/core/Stack`, `@astryxdesign/core/Heading`, `@astryxdesign/core/Text`, `@astryxdesign/core/Card`, `@astryxdesign/core/Badge`, and `@astryxdesign/core/theme`.
- The neutral theme is a placeholder, not the final visual design.
- Dev server proxies `/api` to `http://localhost:18000`; nginx proxies `/api` and `/hooks/github` in the compose stack.
- Commands: `npm install`, `npm run build`, `npm run dev`.

### Open decisions

- Final dashboard visual theme (palette, typography, radius, spacing, icons, responsive targets).

Confirm this with the owner before selecting it.

## Getting started

To run the stack with Supabase:

1. Copy `deploy/.env.example` to `deploy/.env`; fill `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWT_SECRET` (if using a legacy HS256 project), `AUTH_MODE=supabase`, and random service/session/encryption secrets. Keep `SECRET_ENCRYPTION_KEY` stable after storing Vercel tokens. Never commit `deploy/.env`.
2. Create dashboard users manually in Supabase Auth with signup disabled. There is no admin role: any authenticated user can create projects and can access only projects they own.
3. Configure the model gateway with `MODEL_API_RIGHT_SHIFT_ENDPOINT`, `MODEL_API_RIGHT_SHIFT_API_KEY` (optional for local endpoints), and `MODEL_API_RIGHT_SHIFT_MODEL`; do the same with `MODEL_API_LEFT_SHIFT_*` for left-shift review. The model gateway accepts any OpenAI-compatible chat completions endpoint. The detector artifact is already at `model/runtime`; confirm `AUTO_BAN_THRESHOLD` matches `model/runtime/metadata.json`. Then run `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`. The API runs `alembic upgrade head` against `DATABASE_URL` on start.
4. Create a GitHub App with callback URL `https://<domain>/api/integrations/github/callback` and webhook URL `https://<domain>/hooks/github`. Grant repository permissions Contents read, Pull requests read/write, Issues write, Commit statuses read/write, and Metadata read; subscribe to `pull_request`, `installation`, and `installation_repositories`. Put `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_WEBHOOK_SECRET`, `GITHUB_APP_PRIVATE_KEY_PATH=/run/secrets/github-app.pem`, and `DASHBOARD_URL` in `deploy/.env`, and store the private key at `deploy/github-app.pem` with mode `600`. Never commit the key.
5. Open `http://127.0.0.1/` (or the host port set by `HTTP_PORT`) and sign in with the Supabase user email/password. The dashboard is served by nginx, which proxies `/api/` to the API and `/hooks/github` to the connector. The API health endpoint is `/api/health`.

### Projects and the dashboard workspace

After signing in, create a project with a name and GitHub repository identifier, then use **Install GitHub App** in the project workspace to grant the App access. A project has one repository and optionally one website. Changing the repository disconnects the old App mapping. For Vercel collection/enforcement, also provide the Vercel project ID, optional team ID, token, and the site URL. Vercel tokens are encrypted at rest, are never returned in plaintext, and blank fields preserve stored tokens when editing. GitHub App installation tokens are short-lived, held only in memory, and never stored in the database.

The project workspace contains:

- **Shift-left:** review findings, merged snapshots, journal entries, and knowledge-base notes.
- **Runtime:** runtime logs and metrics, alerts, reports with acknowledge, suggestions, allowlist entries, and manual bans with Vercel sync status.

Manual ban durations are 15 minutes, 30 minutes, 24 hours, or a custom duration up to 7 days. Synced Vercel Firewall blocks use rule notes prefixed `cyberguardian:v1:<ban_id>`; the collector preserves unrelated rules and removes only its own expired or revoked rules. Vercel plans limit active IP blocks (typically 10 on Hobby, 40 on Pro; configurable with `COLLECTOR_MAX_IP_BLOCKS`), and limits or API failures are recorded as failed rather than reported as enforced.

### Runtime collection

The Vercel collector pulls runtime logs server-side per configured project; there is no public ingestion endpoint and no site middleware. Vercel platform logs do not include a client IP, so the demo app must emit structured JSON containing request fields and a trusted client IP (`src_ip`, `client_ip`, or `ip`). The API stores normalized request logs with 7-day retention by default and exposes owner-scoped reads. See `AGENTS.md` for the full runtime schema and safety rules.

### Model and detector modes

The app container's detector worker runs in artifact mode: it pulls project-scoped runtime logs from the API, builds 10s/60s/300s windows, scores them with the local LightGBM + Isolation Forest artifact at `/models/runtime`, and posts alerts/enforcement requests. The artifact is kept in the repository at `model/runtime` (copied into the image and bind-mounted read-only in Compose) and contains `metadata.json`, `lightgbm.txt`, and `isolation_forest.joblib`. The worker fails closed when the artifact is missing or when `AUTO_BAN_THRESHOLD` does not match `metadata.json`. Unknown-anomaly alerts never auto-ban.

The model gateway accepts any OpenAI-compatible chat completions endpoint. Configure each role independently with its full endpoint URL, optional API key, and explicit model name: `MODEL_API_RIGHT_SHIFT_ENDPOINT`, `MODEL_API_RIGHT_SHIFT_API_KEY`, `MODEL_API_RIGHT_SHIFT_MODEL`, plus `MODEL_API_LEFT_SHIFT_ENDPOINT`, `MODEL_API_LEFT_SHIFT_API_KEY`, and `MODEL_API_LEFT_SHIFT_MODEL`. Timeouts are configurable with `*_TIMEOUT`. No key or model ID is guessed. The connector calls the model gateway at `/v1/left-shift/review`; the model returns a vulnerability flag and confidence, and the existing deterministic `GATE_THRESHOLD` decides whether a finding blocks.

For development without Docker:

- Install `services/api`, `services/agents`, `services/connector`, `services/collector`, `services/shiftleft`, `services/model_api`, and `services/detector` with their `dev` extras and run `pytest` in each.
- Run `npm install` then `npm run build` in `services/dashboard`.
- Read `AGENTS.md` before starting a sprint.

### Deploying on AWS EC2

Deploy one application container on EC2 with `deploy/docker-compose.yml`; it serves the dashboard and API on port 80, runs the model gateway and in-container detector artifact, and contains no local database, lab service, or tunnel.

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
```

See `deploy/README.md` for instance sizing, Supabase configuration, secrets, detector artifact setup, TLS, upgrades, and backups.

### Event-driven review (GitHub App webhooks)

The connector runs as a GitHub App webhook server (`cyberguardian-connector --serve`). nginx exposes `POST /hooks/github` to the connector's `/github/webhook` endpoint. The API holds the App private key and mints short-lived installation tokens; the connector requests those tokens from the API's internal service-token endpoint and never holds the private key.

The connector verifies `X-Hub-Signature-256` over the raw body with `GITHUB_APP_WEBHOOK_SECRET`, maps `installation.id` plus `repository.id` to the project connection through the API, and queues a targeted poll for that connection. Supported events are `pull_request` (`opened`, `synchronize`, `reopened`, and merged `closed`), `installation` (`suspend`, `unsuspend`, `deleted`), `installation_repositories` (`removed`), and `ping`. Installation suspend/deletion disables or clears mappings; no copied repository workflow or PAT is required.

### Shift-left connector

The dashboard connects a GitHub repository through a GitHub App installation (App permissions: Contents read, Pull requests read/write, Issues write, Commit statuses read/write, Metadata read). Connector runs are triggered by signed App webhooks through `/hooks/github`; the legacy polling loop is retained only behind `--once`:

- Reviews changed Python functions on each open PR and applies the frozen threshold gate; posts one comment (updated in place) and sets the `cyberguardian/gate` commit status. The connector calls the model gateway for code review.
- Requests changes on blocking security findings or `ruff` quality issues. It never approves, merges, closes, or deletes.
- On merge, re-reads the stored review and writes a project-scoped snapshot plus journal entry through the API. A merge after a failed gate is recorded as an override.

Require the `cyberguardian/gate` status under branch protection to hard-block merges. The API exchanges the App private key for short-lived installation tokens and never exposes the key to the connector or browser. The model is report-only: it returns findings, and the deterministic gate decides the action. The connector always calls the model gateway.

## Project progress

S0 foundations, S1 data, S2 adapter export, and S3 shift-left are complete; milestone release `v1.0.0` packages the shift-left stack only. S3 runs through the dashboard connector: repository connection, review, one PR comment, gate status, and on-merge snapshot plus journal entry through the API.

The `dev` skeleton adds plumbing for S4–S6b but does not claim their exit checks:

- Supabase Auth verification in FastAPI (Supabase only; no local fallback), dashboard sign-in/token handling, manually provisioned users, and owner-scoped project CRUD with GitHub App installation state and encrypted write-only Vercel tokens.
- Project-scoped API resources for shift-left reviews/snapshots/journal, runtime logs, alerts, reports, agent runs, memory/knowledge base, allowlist, bans, and enforcement decisions.
- Model gateway behind `services/model_api` for left-shift code review and report-only agents. It takes a per-role endpoint, optional API key, and explicit model name; no stub fallbacks exist.
- Project-scoped Vercel runtime log collector (`services/collector`): streams deployment runtime logs or pulls bounded history, stores normalized request logs through the API with 7-day retention, and exposes owner-scoped log reads. It only stores structured app JSON containing a trusted client IP. The same collector reconciles manual/auto bans to Vercel Firewall with ownership markers and preserves unrelated rules.
- Project-scoped detector worker activation: pulls unexpired runtime logs from the API, builds 10s/60s/300s windows, scores with the validated in-container LightGBM + Isolation Forest artifact, posts deterministic project-scoped alerts, and asks the API for enforcement decisions. `AUTO_BAN_THRESHOLD` must match the artifact metadata.
- S4 runtime window builders and dataset/training code; the former lab demo app and traffic generator were removed from the repository.
- S5 feature extraction, LightGBM + Isolation Forest training with validation-only threshold calibration, detector worker, and API enforcement call.
- S6 agents worker/graph and S6b project-scoped memory context retrieval.
- Dashboard project list/editor and workspace detail panels for shift-left, logs/metrics, alerts, reports, allowlist, and manual bans.

Still required for real sprint completion: real labelled dataset runs and S4/E1 checks, calibrated detector artifacts and S5/E2 results, live Vercel collection/Firewall verification, structured runtime logs containing a trusted client IP, real LLM backends and S6/E3 measurements, S6b/E4 scenarios, S7 hardening, S8 paper/demo, and real Supabase migration/connection verification. No seeded reports and no fabricated evaluation results.

See `AGENTS.md` for the sprint roadmap.
