import os

os.environ["DATABASE_URL"] = "postgresql+psycopg://user:pass@localhost:5432/db"
os.environ["SERVICE_TOKEN"] = "test-service-token"
os.environ["SESSION_SECRET"] = "test-session-secret"
os.environ["SECRET_ENCRYPTION_KEY"] = "test-encryption-key"
os.environ["AUTH_MODE"] = "supabase"
os.environ["SUPABASE_URL"] = "https://test.supabase.co"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test"
os.environ["SUPABASE_SECRET_KEY"] = "sb_secret_test"

os.environ["GITHUB_APP_ID"] = "12345"
os.environ["GITHUB_APP_PRIVATE_KEY_PATH"] = "/tmp/test-github-app.pem"
os.environ["GITHUB_APP_SLUG"] = "cyberguardian-test"
os.environ["DASHBOARD_URL"] = "https://dashboard.example"
