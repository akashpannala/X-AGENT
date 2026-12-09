# Copy to deploy/.env and fill locally. Never commit deploy/.env.
POSTGRES_USER=cyberguardian
POSTGRES_PASSWORD=change-me-postgres-password
POSTGRES_DB=cyberguardian

# Preferred: Supabase Postgres connection string (session pooler if direct host is IPv6-only).
# URL-encode special characters in the password.
DATABASE_URL=postgresql+psycopg://postgres:change-me@db.example.supabase.co:5432/postgres

# Local-dev fallback: set AUTH_MODE=local and omit DATABASE_URL, then run:
# docker compose --profile local-db up
AUTH_MODE=supabase
ADMIN_PASSWORD=change-me-admin-password
ADMIN_EMAIL=admin@example.com
SERVICE_TOKEN=change-me-service-token
SESSION_SECRET=change-me-session-secret
SECRET_ENCRYPTION_KEY=change-me-token-encryption-key

# Supabase Auth: publishable key is safe for the dashboard bundle; secret key is API-only.
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_replace-me
SUPABASE_SECRET_KEY=sb_secret_replace-me
SUPABASE_JWT_SECRET=
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
AUTO_BAN_THRESHOLD=0.9

# Model gateway (stub mode returns no finding/report and never auto-bans).
MODEL_API_MODE=stub
# Optional AI Studio provider for reviewer/report slots. Set mode to ai_studio
# and provide the local key plus explicit model IDs; no model IDs are guessed.
MODEL_API_AI_STUDIO_API_KEY=
MODEL_API_AI_STUDIO_BASE_URL=https://generativelanguage.googleapis.com/v1beta
MODEL_API_LEFT_SHIFT_MODEL=
MODEL_API_AGENTS_MODEL=
AGENTS_MODE=stub
DETECTOR_MODE=stub
# Detector worker reads project-scoped runtime logs from the API by default.
# For lab feature files set DETECTOR_SOURCE=file and DETECTOR_PROJECT_ID=project-1.
DETECTOR_SOURCE=api
DETECTOR_PROJECT_ID=
DETECTOR_LOOKBACK_SECONDS=300
CONNECTOR_REVIEWER=http
GATE_THRESHOLD=0.6382153459988354
LAB_APP_VERSION=lab-demo-0.1.0

# Vercel runtime log collector (configured projects are pulled by project id).
COLLECTOR_VERCEL_MODE=stream
COLLECTOR_STREAM_SECONDS=30
COLLECTOR_HISTORY_LOOKBACK_SECONDS=300
# Vercel IP block capacity: use 10 on Hobby and 40 on Pro.
COLLECTOR_MAX_IP_BLOCKS=40
COLLECTOR_TICK_SECONDS=60
