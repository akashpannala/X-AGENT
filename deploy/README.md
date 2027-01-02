# Deploying CyberGuardian on AWS EC2

Target: a single Ubuntu EC2 instance running **one CyberGuardian application container** on Docker Compose, backed by external services:

- **Supabase PostgreSQL + pgvector** for the database and **Supabase Auth** for dashboard users.
- **Any OpenAI-compatible model endpoint** through the model gateway, configured independently for left-shift code review and right-shift report calls (API key optional for local endpoints).
- A validated **in-container detector artifact** committed at `model/runtime` for numeric LightGBM + Isolation Forest scoring.

The app container runs nginx plus the built dashboard, FastAPI API, model gateway, connector webhook server, Vercel collector, agents worker, and detector worker. It contains no local database, no lab service, and no tunnel.

## 1. Detector artifact

The validated runtime artifact is kept in the repository at `model/runtime`:

- `metadata.json`, `lightgbm.txt`, and `isolation_forest.joblib`.
- `deploy/Dockerfile` copies `model/runtime` into the image at `/models/runtime`; Compose also bind-mounts `../model` read-only at `/models`, so updating the repo folder updates the container.
- Set `DETECTOR_MODEL_DIR=/models/runtime` and `AUTO_BAN_THRESHOLD` equal to the `threshold` recorded in `metadata.json` (`0.713976012649947` for the current artifact).
- The container fails closed at detector startup if the artifact is missing or if `AUTO_BAN_THRESHOLD` does not match the artifact metadata. Unknown-anomaly alerts never auto-ban.

The container never uses a remote detector API or Hugging Face/checkpoint model. Keep training datasets outside the repository.

## 2. EC2 instance and network

- Ubuntu 24.04 LTS, `t3.medium` (2 vCPU, 4 GB) or larger for Docker image builds; runtime is lighter because model inference is remote.
- 20–30 GB gp3 disk. Attach an Elastic IP.
- Security group inbound: `22` from your IP, plus `80` (and `443` when TLS terminates on the instance). Never expose API, connector, or detector ports.
- Outbound `443`: Docker Hub, PyPI, GitHub API, Supabase, Vercel API, and your configured model endpoint(s).

## 3. Install Docker

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git unzip
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
# log out and back in, then:
docker compose version
```

## 4. Code and secrets

```bash
git clone https://github.com/akashpannala/X-AGENT.git
cd X-AGENT
cp deploy/.env.example deploy/.env
chmod 600 deploy/.env
```

Fill locally and never commit or paste into logs:

- `DATABASE_URL` — Supabase Postgres pooled URL (session pooler when the direct host is IPv6-only); URL-encode special characters.
- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (safe for the dashboard bundle), `SUPABASE_SECRET_KEY` (server only), and optional `SUPABASE_JWT_SECRET` for legacy HS256 projects.
- `AUTH_MODE=supabase`. Create users manually in Supabase Auth with signup disabled; there is no admin role, and users only access projects they own.
- Random `SERVICE_TOKEN`, `SESSION_SECRET`, and `SECRET_ENCRYPTION_KEY`. Keep `SECRET_ENCRYPTION_KEY` stable after storing Vercel tokens.
- GitHub App credentials: `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_WEBHOOK_SECRET`, `GITHUB_APP_PRIVATE_KEY_PATH=/run/secrets/github-app.pem`, and `DASHBOARD_URL=https://<your-domain>`. In GitHub App settings use callback URL `https://<your-domain>/api/integrations/github/callback` and webhook URL `https://<your-domain>/hooks/github`. Grant Contents read, Pull requests read/write, Issues write, Commit statuses read/write, and Metadata read, and subscribe to `pull_request`, `installation`, and `installation_repositories`. Place the downloaded private key at `deploy/github-app.pem` with mode `600`; it is mounted read-only at `/run/secrets/github-app.pem` and excluded from git and images.
- Detector configuration from step 1: `DETECTOR_MODEL_DIR=/models/runtime` and `AUTO_BAN_THRESHOLD` matching `metadata.json`.
- Model gateway: set `MODEL_API_RIGHT_SHIFT_ENDPOINT` (full chat completions URL), optional `MODEL_API_RIGHT_SHIFT_API_KEY`, and `MODEL_API_RIGHT_SHIFT_MODEL`; set `MODEL_API_LEFT_SHIFT_ENDPOINT`, optional `MODEL_API_LEFT_SHIFT_API_KEY`, and `MODEL_API_LEFT_SHIFT_MODEL` for left-shift review. Optional `*_TIMEOUT` values control request timeouts. The same configuration works with OpenAI, Gemini-compatible, OpenRouter, Ollama, vLLM, Qwen, and any other OpenAI-compatible endpoint. No key or model name is guessed.
- The connector always calls the configured left-shift model through the model gateway.
- `COLLECTOR_MAX_IP_BLOCKS` — Vercel Firewall IP block capacity (10 Hobby, 40 Pro by default).

Use `--env-file deploy/.env` on every Compose command so derived service tokens and build arguments are populated.

## 5. Start the container

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
docker compose --env-file deploy/.env -f deploy/docker-compose.yml ps
docker compose --env-file deploy/.env -f deploy/docker-compose.yml logs -f app
```

Open `http://<elastic-ip>/` and sign in with a Supabase user. Create a project with its GitHub repository, click **Install GitHub App** to authorize that repository, and, for runtime collection, add its Vercel project/team/token and site URL. The API runs `alembic upgrade head` against Supabase before starting.

The container publishes only nginx on port 80 (`HTTP_PORT` overrides the host port). nginx serves the dashboard and proxies `/api/` to FastAPI and `/hooks/` to the connector webhook server.

## 6. TLS (recommended)

Use HTTPS before installing the GitHub App:

- **AWS ALB with an ACM certificate** terminating 443 and forwarding to the instance on port 80; restrict the instance security group to the ALB security group.
- **Caddy on the host.** Set `HTTP_PORT=127.0.0.1:8080`, restart, and reverse proxy from Caddy:

  ```caddyfile
  cg.example.com {
      reverse_proxy 127.0.0.1:8080
  }
  ```

## 7. Operations

- Logs: `docker compose --env-file deploy/.env -f deploy/docker-compose.yml logs -f app`
- Upgrade: `git fetch --tags && git checkout vX.Y.Z`, then re-run the `up -d --build` command. Migrations run on API start.
- Backup: use Supabase backups or `pg_dump` against `DATABASE_URL` from a host that can reach Supabase.
- Keep `deploy/.env` out of git and out of images; `.dockerignore` excludes it.
- Run one connector worker (one app container) per deployment.
- Model backends require real configuration (per-role OpenAI-compatible endpoints for review and reports, local detector artifact for numeric scoring); no stub fallbacks exist. Confirm real model/detector backends before presenting runtime results.
