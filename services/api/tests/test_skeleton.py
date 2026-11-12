from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import _is_admin_claims, decode_supabase_token
from app.config import Settings
from app.memory import hash_embedding
from app.routes.enforcement import should_auto_ban
from test_api import SERVICE_HEADERS, FakeSession, client, fake_session, login


def admin_headers(test_client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(test_client)}"}


def test_reports_start_empty_and_require_admin(client: TestClient) -> None:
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


def test_acknowledge_report_requires_admin(client: TestClient) -> None:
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
    payload = {
        "ip": "198.51.100.8",
        "score": 0.99,
        "predicted_class": "unknown",
    }
    response = client.post(
        "/internal/enforcement/decision", json=payload, headers=SERVICE_HEADERS
    )
    # Two reads (allowlist, active ban); no insert and no auto ban.
    assert response.status_code == 200
    body = response.json()
    assert body["auto_banned"] is False
    assert body["banned"] is False
    assert len(fake_session.statements) == 2


def test_manual_ban_requires_admin(client: TestClient) -> None:
    payload = {"ip": "198.51.100.9", "reason": "confirmed"}
    assert client.post("/enforcement/bans", json=payload).status_code == 401


def test_enforcement_endpoints_require_admin(client: TestClient) -> None:
    for path in ("/enforcement/bans", "/enforcement/allowlist"):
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


def test_supabase_admin_claims() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://x/y",
        service_token="x",
        admin_email="admin@example.com",
    )
    assert _is_admin_claims({"email": "ADMIN@example.com"}, settings)
    assert _is_admin_claims({"email": "other@example.com", "app_metadata": {"role": "admin"}}, settings)
    assert not _is_admin_claims({"email": "other@example.com"}, settings)


def test_decode_supabase_token_hs256() -> None:
    secret = "test-supabase-jwt-secret-with-enough-length"
    settings = Settings(
        database_url="postgresql+psycopg://x/y",
        service_token="x",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret=secret,
        admin_email="admin@example.com",
    )
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-1",
            "email": "admin@example.com",
            "aud": "authenticated",
            "iss": "https://example.supabase.co/auth/v1",
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )
    claims = decode_supabase_token(token, settings)
    assert claims["email"] == "admin@example.com"
    assert _is_admin_claims(claims, settings)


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
