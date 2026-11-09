# Deploying CyberGuardian on AWS EC2

Target: a single Ubuntu EC2 instance running the Docker Compose stack (PostgreSQL + pgvector, FastAPI, dashboard nginx, connector worker). This matches the current `v1.0.0` shift-left milestone.

## 1. Instance and network

- Ubuntu 24.04 LTS, `t3.large` (2 vCPU, 8 GB) minimum. The connector loads Qwen2.5-Coder-1.5B on CPU; allow ~3 GB RAM for a review.
- 30 GB gp3 disk is enough for images, model weights, and the database. Attach an Elastic IP.
- Security group inbound: `22` from your IP, plus `80` (and `443` for TLS). Never open `5432` or `18000`.
- Outbound: `443` for GitHub API, Docker Hub, PyPI, and Hugging Face.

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

mkdir -p models/base
python3 -m venv /tmp/hf
/tmp/hf/bin/pip install -q -U "huggingface_hub[cli]"
/tmp/hf/bin/hf download Qwen/Qwen2.5-Coder-1.5B-Instruct \
  --local-dir models/base/qwen2.5-coder-1.5b-instruct
```

Deploy from `main` (or a tag that includes this deployment guide; the `v1.0.0` tag predates the EC2 files). The S2 adapter is already tracked under `models/cyberguardian-s2-export/`. Base model weights are gitignored and must stay on the instance (or an EBS volume).

## 4. Secrets

```bash
cp deploy/.env.example deploy/.env
chmod 600 deploy/.env
```

Fill every value in `deploy/.env`. Generate strong random values with `openssl rand -hex 32` for:

- `POSTGRES_PASSWORD`
- `ADMIN_PASSWORD`
- `SERVICE_TOKEN`
- `SESSION_SECRET`
- `SECRET_ENCRYPTION_KEY`

Keep `SECRET_ENCRYPTION_KEY` stable: changing it makes stored repository tokens undecryptable.

## 5. Start the stack

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml ps
```

Open `http://<elastic-ip>/` and sign in with `ADMIN_PASSWORD`.

The production override:

- publishes only the dashboard on port 80 (`HTTP_PORT` overrides the host port);
- removes the localhost `5432` and `18000` port binds so Postgres and the API stay on the internal Docker network (nginx proxies `/api` to `api:8000`);
- adds restart policies and an API healthcheck.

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
- Backup:

  ```bash
  set -a; . deploy/.env; set +a
  docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml \
    exec -T db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "cyberguardian-$(date +%F).sql.gz"
  ```

- Keep `deploy/.env` out of git and out of images; Compose injects it at runtime.
- The connector is a single worker per connection; run one connector replica on this host.
