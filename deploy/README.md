# Deploying CyberGuardian on AWS EC2

Target: a single Ubuntu EC2 instance running the Docker Compose stack against **Supabase PostgreSQL + pgvector and Supabase Auth** (FastAPI, dashboard nginx, connector, model gateway, agents, lab, detector). The same compose file also includes an optional local PostgreSQL profile for development.

## 1. Instance and network

- Ubuntu 24.04 LTS, `t3.large` (2 vCPU, 8 GB) minimum. The connector loads Qwen2.5-Coder-1.5B on CPU; allow ~3 GB RAM for a review.
- 30 GB gp3 disk is enough for images, model weights, and the database. Attach an Elastic IP.
- Security group inbound: `22` from your IP, plus `80` (and `443` for TLS). Never open `5432` or `18000`.
- Outbound: `443` for GitHub API, Vercel API, Docker Hub, PyPI, and Hugging Face.

## 2. Install Docker

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git unzip
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
# log out and back in, then:
docker compose version
```

## 3. Code and model weights

```bash
git clone https://github.com/akashpannala/X-AGENT.git
cd X-AGENT
```

The default model gateway runs in honest **stub mode**: no model weights, API keys, or reports are required. The connector uses `CONNECTOR_REVIEWER=http` against `model-api`; the agents and detector also default to stubs. Real weights/backends are added later behind the same env slots and are not committed.

## 4. Secrets and Supabase

```bash
cp deploy/.env.example deploy/.env
chmod 600 deploy/.env
```

Fill locally (never commit or paste into logs):

- `DATABASE_URL` — Supabase Postgres session-pooler URL if the direct host is IPv6-only; URL-encode special characters.
- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (dashboard-safe), `SUPABASE_SECRET_KEY` (API/server only), optional `SUPABASE_JWT_SECRET` for legacy HS256 projects.
- `AUTH_MODE=supabase`. Create dashboard users manually in Supabase Auth with signup disabled; there is no admin role, and each authenticated user can access only projects they own.
- `COLLECTOR_MAX_IP_BLOCKS` — Vercel Firewall IP block capacity (10 on Hobby, 40 on Pro by default).
- Random `SERVICE_TOKEN`, `SESSION_SECRET`, `SECRET_ENCRYPTION_KEY`. Keep `SECRET_ENCRYPTION_KEY` stable: changing it makes stored repository tokens undecryptable.

For local development without Supabase, use `AUTH_MODE=local`, omit `DATABASE_URL`, and add `--profile local-db` to the compose command; the dashboard falls back to password login when Supabase URL/key are blank.

## 5. Start the stack

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml ps
```

Open `http://<elastic-ip>/` and sign in with a Supabase user email/password. Create a project from the dashboard with its GitHub repository/token and, for runtime features, its Vercel project/team/token and site URL. The API starts by running `alembic upgrade head` against `DATABASE_URL`. Outbound access to `api.vercel.com` is required for the collector.

The production override:

- publishes only the dashboard on port 80 (`HTTP_PORT` overrides the host port);
- removes host port binds for the API, model gateway, lab, and detector so they stay on the internal Docker network (nginx proxies `/api` to `api:8000`);
- adds restart policies and an API healthcheck;
- uses Supabase Postgres by default; the optional `db` service is only under the `local-db` profile.

## 6. TLS (recommended)

Use HTTPS before connecting real GitHub tokens. Two options:

- **AWS ALB with an ACM certificate** terminating 443 and forwarding to the instance on port 80. Restrict the instance security group to the ALB security group.
- **Caddy on the host.** Set `HTTP_PORT=127.0.0.1:8080` in `deploy/.env`, restart the stack, and point Caddy at it:

  ```caddyfile
  cg.example.com {
      reverse_proxy 127.0.0.1:8080
  }
  ```

## 7. Operations

- Logs: `docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml logs -f api connector`
- Upgrade: `git fetch --tags && git checkout vX.Y.Z`, then re-run the `up -d --build` command. The API runs `alembic upgrade head` on start.
- Backup: use Supabase database backups or `pg_dump` against `DATABASE_URL` from a host that can reach it. For the local-db profile, use the compose `db` service with `--profile local-db`.
- Keep `deploy/.env` out of git and out of images; Compose injects it at runtime.
- The connector is a single worker per connection; run one connector replica on this host.
- Skeleton-mode warning: reports remain empty until a real agents backend returns one; the detector stub never auto-bans. Vercel collection and Firewall sync require a configured project, valid tokens, a site URL, and structured app JSON containing a trusted client IP. Do not present the scaffold as passing S4–S6b exit checks.
