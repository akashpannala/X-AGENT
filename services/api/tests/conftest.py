import os

import jwt
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "postgresql+psycopg://user:pass@localhost:5432/db"
os.environ["SERVICE_TOKEN"] = "test-service-token"
os.environ["SESSION_SECRET"] = "test-session-secret"
os.environ["SECRET_ENCRYPTION_KEY"] = "VECNVSyNkz2Rj87P--qOoNHZwZUTNdBW_bFmWxJp8cw="
os.environ["AUTH_MODE"] = "supabase"
os.environ["SUPABASE_URL"] = "https://test.supabase.co"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test"
os.environ["SUPABASE_SECRET_KEY"] = "sb_secret_test"

os.environ["GITHUB_APP_ID"] = "12345"
os.environ["GITHUB_APP_PRIVATE_KEY_PATH"] = "/tmp/test-github-app.pem"
os.environ["GITHUB_APP_SLUG"] = "cyberguardian-test"
os.environ["DASHBOARD_URL"] = "https://dashboard.example"

import app.auth as auth_module
from app.auth import decode_supabase_token, require_user
from app.db import get_session
from app.main import app

USER_HEADERS = {"Authorization": "Bearer fake-test-token"}


def _fake_decode_supabase_token(token: str, settings: object) -> dict:
    return {"sub": "test-user-123"}


class FakeMappings:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def first(self) -> dict | None:
        return self._rows[0] if self._rows else None

    def all(self) -> list[dict]:
        return list(self._rows)


class FakeResult:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.rowcount = len(rows)

    def mappings(self) -> FakeMappings:
        return FakeMappings(self._rows)


class FakeSession:
    def __init__(self) -> None:
        self.statements: list[object] = []
        self.committed = False
        self._queued: list[list[dict]] = []

    def queue(self, *rows: dict) -> None:
        self._queued.append(list(rows))

    def execute(self, statement: object, *args, **kwargs) -> FakeResult:
        self.statements.append(statement)
        rows = self._queued.pop(0) if self._queued else []
        return FakeResult(rows)

    def commit(self) -> None:
        self.committed = True


@pytest.fixture
def fake_session() -> FakeSession:
    return FakeSession()


@pytest.fixture
def client(fake_session: FakeSession):
    def override_session():
        yield fake_session

    app.dependency_overrides[get_session] = override_session
    auth_module.decode_supabase_token = _fake_decode_supabase_token
    with TestClient(app) as test_client:
        yield test_client
    auth_module.decode_supabase_token = decode_supabase_token
    app.dependency_overrides.clear()
