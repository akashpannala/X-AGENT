# Deploying CyberGuardian on AWS EC2

Target: a single Ubuntu EC2 instance running **one CyberGuardian application container** on Docker Compose, backed by external services:

- **Supabase PostgreSQL + pgvector** for the database and **Supabase Auth** for dashboard users.
- A **remote ML detector API** (separate persistent deployment) holding the trained detector artifact.
- Optional **Google AI Studio (Gemini)** through the model gateway for agent report calls.

The app container runs nginx plus the built dashboard, FastAPI API, model gateway, connector webhook server, Vercel collector, agents worker, and detector worker. It contains no local database, no local detector model, no lab service, and no tunnel.

## 1. Remote detector

Deploy `services/detector` separately on a persistent host such as Cloud Run or a small Compute Engine VM:

- Build from `services/detector/Dockerfile` and mount the validated runtime artifacts at `/models/runtime` (`metadata.json`, `lightgbm.txt`, optional `isolation_forest.joblib`).
- Set `DETECTOR_MODE=artifact`, `DETECTOR_MODEL_DIR=/models/runtime`, and a strong random `DETECTOR_SERVICE_TOKEN`.
- Expose HTTPS and confirm `GET /health` reports `{"status":"ok","mode":"artifact"}`. `POST /v1/score` requires the `X-Service-Token` header.
- Put the public URL and token in `deploy/.env` as `DETECTOR_REMOTE_URL` and `DETECTOR_REMOTE_TOKEN`. The app-side worker always runs in remote mode and never auto-bans from an unknown anomaly.

On the app instance, set `AUTO_BAN_THRESHOLD` to the threshold calibrated for the deployed detector artifact.

## 2. EC2 instance and network

- Ubuntu 24.04 LTS, `t3.medium` (2 vCPU, 4 GB) or larger for Docker image builds; runtime is lighter because model inference is remote.
- 20–30 GB gp3 disk. Attach an Elastic IP.
- Security group inbound: `22` from your IP, plus `80` (and `443` when TLS terminates on the instance). Never expose API, connector, or detector ports.
- Outbound `443`: Docker Hub, PyPI, GitHub API, Supabase, Vercel API, and Google AI Studio when enabled.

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
- `DETECTOR_REMOTE_URL` and `DETECTOR_REMOTE_TOKEN` from step 1.
- Required: `MODEL_API_MODE=ai_studio`, `MODEL_API_AI_STUDIO_API_KEY`, and `MODEL_API_AGENTS_MODEL`. No stub fallbacks exist; set explicit model IDs rather than guessing.
- Connector review runs the local Qwen soft-prompt model. Place the base model at `deploy/models/base/qwen2.5-coder-1.5b-instruct` and the adapter at `deploy/models/cyberguardian-s2-export`; Compose mounts `deploy/models` read-only at `/models`. Without these artifacts the PR gate fails closed.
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
- Default model modes require real backend configuration (AI Studio, remote detector, Qwen soft-prompt); no stub fallbacks exist. Confirm real model/detector backends before presenting runtime results.
