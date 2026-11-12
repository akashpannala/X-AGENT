import os

os.environ["DATABASE_URL"] = "postgresql+psycopg://user:pass@localhost:5432/db"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["SERVICE_TOKEN"] = "test-service-token"
os.environ["SESSION_SECRET"] = "test-session-secret"
os.environ["AUTH_MODE"] = "local"
