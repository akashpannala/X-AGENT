from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import decode_supabase_token, require_user
from app.config import Settings
from app.routes.enforcement import should_auto_ban
from test_api import SERVICE_HEADERS, USER_HEADERS, FakeSession, client, fake_session


def admin_headers(test_client: TestClient) -> dict[str, str]:
    return USER_HEADERS


def test_reports_start_empty_and_require_user(
    client: TestClient, fake_session: FakeSession
) -> None:
    assert client.get("/reports?project_id=p1").status_code == 401
    fake_session.queue({"id": "p1", "owner_id": "test-user-123"})
    response = client.get("/reports?project_id=p1", headers=admin_headers(client))
    assert response.status_code == 200
    assert response.json() == []
    sql = str(fake_session.statements[1].compile())
    assert "reports.project_id" in sql


def test_internal_report_requires_service_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {"project_id": "p1", "alert_id": "a1", "hypothesis": "test"}
    assert client.post("/internal/reports", json=payload).status_code == 401
    fake_session.queue({"id": "a1"})
    response = client.post("/internal/reports", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    assert response.json()["id"]
    assert fake_session.committed is True
    insert_params = fake_session.statements[1].compile().params
    assert insert_params["project_id"] == "p1"
    assert insert_params["alert_id"] == "a1"


def test_internal_report_rejects_cross_project_alert(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {"project_id": "p1", "alert_id": "a1", "hypothesis": "test"}
    response = client.post("/internal/reports", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 404
    assert fake_session.committed is False


def test_internal_agent_run_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {
        "project_id": "p1",
        "alert_id": "a1",
        "agent": "report_workflow",
        "input": {},
        "output": {"status": "no_report"},
    }
    fake_session.queue({"id": "a1"})
    response = client.post("/internal/agent-runs", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    params = fake_session.statements[1].compile().params
    assert params["project_id"] == "p1"
    assert params["alert_id"] == "a1"


def test_acknowledge_report_requires_user(client: TestClient) -> None:
    assert (
        client.post("/reports/r1/acknowledge?project_id=p1").status_code == 401
    )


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
    # Project existence, advisory lock, allowlist read, active ban read; no insert.
    assert response.status_code == 200
    body = response.json()
    assert body["project_id"] == "project-1"
    assert body["auto_banned"] is False
    assert body["banned"] is False
    assert len(fake_session.statements) == 4


def test_manual_ban_requires_user(client: TestClient) -> None:
    payload = {"project_id": "project-1", "ip": "198.51.100.9", "reason": "confirmed"}
    assert client.post("/enforcement/bans", json=payload).status_code == 401


def test_enforcement_endpoints_require_user(client: TestClient) -> None:
    for path in (
        "/enforcement/bans?project_id=project-1",
        "/enforcement/allowlist?project_id=project-1",
    ):
        assert client.get(path).status_code == 401


def test_memory_kb_requires_auth(client: TestClient) -> None:
    response = client.post(
        "/memory/kb", json={"project_id": "p1", "text": "note"}
    )
    assert response.status_code == 401


def test_memory_search_requires_auth(client: TestClient) -> None:
    response = client.post(
        "/memory/search", json={"project_id": "p1", "query": "hello"}
    )
    assert response.status_code == 401


def test_memory_kb_with_service_token(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/memory/kb",
        json={
            "project_id": "p1",
            "source": "note",
            "title": "note",
            "text": "expected traffic",
        },
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["id"]
    assert fake_session.statements[0].compile().params["project_id"] == "p1"


def test_memory_search_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "k1", "project_id": "p1"})
    response = client.post(
        "/memory/search",
        json={"project_id": "p1", "query": "login"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["project_id"] == "p1"
    sql = str(fake_session.statements[0].compile())
    assert "kb_chunks.project_id" in sql


def test_memory_context_requires_project_scope(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.get("/memory/context", headers=SERVICE_HEADERS)
    assert response.status_code == 422
    fake_session.queue()
    fake_session.queue([])
    response = client.get(
        "/memory/context?project_id=p1&method=POST&path=/login",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["project_id"] == "p1"
    for statement in fake_session.statements:
        sql = str(statement.compile())
        if "kb_chunks" in sql or "journal_entries" in sql:
            assert "project_id" in sql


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


def test_internal_bans_requires_service(client: TestClient) -> None:
    assert client.get("/internal/enforcement/bans?project_id=p1").status_code == 401


def test_internal_bans_is_project_scoped(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1"})
    fake_session.queue({"id": "b1", "project_id": "p1"})
    response = client.get(
        "/internal/enforcement/bans?project_id=p1", headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    assert response.json()[0]["project_id"] == "p1"
    sql = str(fake_session.statements[1].compile())
    assert "bans.project_id" in sql


def test_internal_ban_sync_updates_only_target_project(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1"})
    fake_session.queue({"id": "b1"})
    fake_session.queue({"id": "b2"})
    response = client.post(
        "/internal/enforcement/bans/sync",
        json={
            "project_id": "p1",
            "updates": [
                {
                    "ban_id": "b1",
                    "sync_state": "applied",
                    "vercel_rule_id": "ip_1",
                },
                {
                    "ban_id": "b2",
                    "sync_state": "failed",
                    "sync_error": "Vercel 403",
                },
            ],
        },
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json() == {"updated": 2}
    applied_sql = str(fake_session.statements[1].compile())
    assert "bans.project_id" in applied_sql
    assert "bans.id" in applied_sql
    assert "sync_state" in applied_sql
    assert "synced_at" in applied_sql


def test_internal_report_uses_project_alert_conflict_target(
    client: TestClient, fake_session: FakeSession
) -> None:
    payload = {"project_id": "p1", "alert_id": "a1", "hypothesis": "test"}
    fake_session.queue({"id": "a1"})
    response = client.post("/internal/reports", json=payload, headers=SERVICE_HEADERS)
    assert response.status_code == 200
    sql = str(fake_session.statements[1].compile())
    assert "ON CONFLICT (project_id, alert_id) DO NOTHING" in sql


def test_manual_ban_expires_stale_bans_before_insert(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1", "owner_id": "test-user-123"})
    response = client.post(
        "/enforcement/bans",
        json={"project_id": "p1", "ip": "198.51.100.9", "reason": "confirmed"},
        headers=USER_HEADERS,
    )
    assert response.status_code == 200
    assert fake_session.committed is True
    cleanup = str(fake_session.statements[3].compile())
    assert cleanup.startswith("UPDATE bans SET")
    assert "bans.revoked_at IS NULL" in cleanup
    assert "bans.expires_at <=" in cleanup
    assert "sync_state=:sync_state" in cleanup
    insert = str(fake_session.statements[4].compile())
    assert insert.startswith("INSERT INTO bans")


def test_memory_search_escapes_like_wildcards(
    client: TestClient, fake_session: FakeSession
) -> None:
    from app.memory import normalize_query

    assert normalize_query("50%_off\\") == "%50\\%\\_off\\\\%"
    fake_session.queue({"id": "k1", "project_id": "p1"})
    response = client.post(
        "/memory/search",
        json={"project_id": "p1", "query": "50%_off"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[0].compile())
    assert "ESCAPE" in sql
    assert any("\\%" in str(value) for value in fake_session.statements[0].compile().params.values())


def test_internal_bans_excludes_removed_and_paginates(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1"})
    fake_session.queue(
        {
            "id": "b1",
            "project_id": "p1",
            "ip": "198.51.100.9",
            "sync_state": "applied",
        }
    )
    response = client.get(
        "/internal/enforcement/bans?project_id=p1&limit=10&offset=5",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[1].compile())
    assert "bans.sync_state !=" in sql
    assert "LIMIT" in sql
    assert "OFFSET" in sql


def test_user_bans_paginate_and_exclude_removed(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "p1", "owner_id": "test-user-123"})
    fake_session.queue(
        {
            "id": "b1",
            "project_id": "p1",
            "ip": "198.51.100.9",
            "sync_state": "applied",
        }
    )
    response = client.get(
        "/enforcement/bans?project_id=p1&limit=10&offset=20",
        headers=USER_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[1].compile())
    assert "bans.project_id" in sql
    assert "bans.sync_state !=" in sql
    assert "LIMIT" in sql
    assert "OFFSET" in sql


def test_expire_stale_bans_updates_all_expired(
    fake_session: FakeSession,
) -> None:
    from app.routes.enforcement import expire_stale_bans

    fake_session.queue({"id": "b1"}, {"id": "b2"})
    now = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    assert expire_stale_bans(fake_session, now=now) == 2
    assert fake_session.committed is True
    sql = str(fake_session.statements[0].compile())
    assert sql.startswith("UPDATE bans SET")
    assert "bans.revoked_at IS NULL" in sql
    assert "bans.expires_at <=" in sql
    assert "sync_state=:sync_state" in sql


def test_internal_webhook_events_cursor_paginates(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "evt-1",
            "kind": "poll",
            "created_at": "2026-12-30T10:00:00Z",
        }
    )
    response = client.get(
        "/internal/webhook-events?processed=false&limit=50"
        "&cursor_created_at=2026-12-30T09:00:00Z&cursor_id=evt-0",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[0].compile())
    assert "webhook_events.processed_at IS NULL" in sql
    assert "webhook_events.created_at >" in sql
    assert "webhook_events.id >" in sql
    assert "LIMIT" in sql
