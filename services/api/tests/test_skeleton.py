from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import decode_supabase_token, require_user
from app.config import Settings
from app.memory import hash_embedding
from app.routes.enforcement import should_auto_ban
from test_api import SERVICE_HEADERS, FakeSession, client, fake_session, login


def admin_headers(test_client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(test_client)}"}


def test_reports_start_empty_and_require_user(client: TestClient) -> None:
    assert client.get("/reports").status_code == 401
    response = client.get("/reports", headers=admin_headers(client))
    assert response.status_code == 200
    assert response.json() == []


def test_internal_report_requires_service_token(client: TestClient) -> None:
    payload = {"alert_id": "a1", "hypothesis": "test"}
    assert client.post("/internal/reports", json=payload).status_code == 401
    response = client.post("/internal/reports", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()["id"]


def test_acknowledge_report_requires_user(client: TestClient) -> None:
    assert client.post("/reports/r1/acknowledge").status_code == 401


def test_auto_ban_guard_rules() -> None:
    from app.config import get_settings

    settings = get_settings()
    settings.auto_ban_threshold = 0.9
    assert should_auto_ban(0.95, "brute_force", allowlisted=False, settings=settings)
    assert not should_auto_ban(0.95, "brute_force", allowlisted=True, settings=settings)
    assert not should_auto_ban(0.95, "unknown", allowlisted=False, settings=settings)
    assert not should_auto_ban(0.5, "brute_force", allowlisted=False, settings=settings)


def test_enforcement_decision_never_auto_bans_unknown(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1"})
    payload = {
        "project_id": "project-1",
        "ip": "198.51.100.8",
        "score": 0.99,
        "predicted_class": "unknown",
    }
    response = client.post(
        "/internal/enforcement/decision", json=payload, headers=SERVICE_HEADERS
    )
    # Project existence plus two reads (allowlist, active ban); no insert.
    assert response.status_code == 200
    body = response.json()
    assert body["project_id"] == "project-1"
    assert body["auto_banned"] is False
    assert body["banned"] is False
    assert len(fake_session.statements) == 3


def test_manual_ban_requires_user(client: TestClient) -> None:
    payload = {"project_id": "project-1", "ip": "198.51.100.9", "reason": "confirmed"}
    assert client.post("/enforcement/bans", json=payload).status_code == 401


def test_enforcement_endpoints_require_user(client: TestClient) -> None:
    for path in (
        "/enforcement/bans?project_id=project-1",
        "/enforcement/allowlist?project_id=project-1",
    ):
        assert client.get(path).status_code == 401


def test_hash_embedding_is_deterministic_and_normalized() -> None:
    first = hash_embedding("hello")
    second = hash_embedding("hello")
    assert first == second
    assert len(first) == 384
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9
    assert hash_embedding("hello") != hash_embedding("world")


def test_memory_kb_requires_auth(client: TestClient) -> None:
    response = client.post("/memory/kb", json={"text": "note"})
    assert response.status_code == 401


def test_memory_search_requires_auth(client: TestClient) -> None:
    response = client.post("/memory/search", json={"query": "hello"})
    assert response.status_code == 401


def test_memory_kb_with_service_token(client: TestClient) -> None:
    response = client.post(
        "/memory/kb",
        json={"source": "note", "title": "note", "text": "expected traffic"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["id"]


def test_supabase_user_claims_are_accepted_without_admin_role() -> None:
    secret = "test-supabase-jwt-secret-with-enough-length"
    settings = Settings(
        database_url="postgresql+psycopg://x/y",
        service_token="x",
        auth_mode="supabase",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret=secret,
    )
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-1",
            "email": "member@example.com",
            "aud": "authenticated",
            "iss": "https://example.supabase.co/auth/v1",
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )
    claims = decode_supabase_token(token, settings)
    assert claims["sub"] == "user-1"
    assert require_user(authorization=f"Bearer {token}", settings=settings) == "user-1"


def test_decode_supabase_token_hs256() -> None:
    secret = "test-supabase-jwt-secret-with-enough-length"
    settings = Settings(
        database_url="postgresql+psycopg://x/y",
        service_token="x",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret=secret,
    )
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-1",
            "email": "member@example.com",
            "aud": "authenticated",
            "iss": "https://example.supabase.co/auth/v1",
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )
    claims = decode_supabase_token(token, settings)
    assert claims["email"] == "member@example.com"


def test_decode_supabase_token_rejects_wrong_secret() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://x/y",
        service_token="x",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret="expected-secret-with-enough-length",
    )
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-1",
            "aud": "authenticated",
            "iss": "https://example.supabase.co/auth/v1",
            "exp": now + timedelta(hours=1),
        },
        "wrong-secret-with-enough-length",
        algorithm="HS256",
    )
    with pytest.raises(Exception):
        decode_supabase_token(token, settings)
