import os

os.environ["DATABASE_URL"] = "postgresql+psycopg://user:pass@localhost:5432/db"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["SERVICE_TOKEN"] = "test-service-token"
os.environ["SESSION_SECRET"] = "test-session-secret"
os.environ["AUTH_MODE"] = "local"

os.environ["GITHUB_APP_ID"] = "12345"
os.environ["GITHUB_APP_PRIVATE_KEY_PATH"] = "/tmp/test-github-app.pem"
os.environ["GITHUB_APP_SLUG"] = "cyberguardian-test"
os.environ["DASHBOARD_URL"] = "https://dashboard.example"
