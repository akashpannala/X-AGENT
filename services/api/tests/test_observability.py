from __future__ import annotations

from fastapi.testclient import TestClient

from test_api import (  # noqa: F401 - pytest fixtures imported for collection
    SERVICE_HEADERS,
    USER_HEADERS,
    FakeSession,
    client,
    fake_session,
)


def user_headers(test_client: TestClient) -> dict[str, str]:
    return USER_HEADERS


def event_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "ts": "2026-12-05T10:00:00Z",
        "src_ip": "203.0.113.7",
        "method": "POST",
        "path": "/login",
        "query": "",
        "status": 401,
        "size": 120,
        "duration_ms": 12.5,
        "user_agent": "curl/8.0",
        "session_id": "sess-1",
        "app_version": "demo-0.2.0",
        "source": "vercel",
        "raw": {"message": "structured request", "level": "info"},
    }
    payload.update(overrides)
    return payload


def test_runtime_logs_require_user(client: TestClient) -> None:
    assert client.get("/projects/project-1/runtime-logs").status_code == 401


def test_runtime_logs_hide_other_users_projects(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.get(
        "/projects/other-project/runtime-logs", headers=user_headers(client)
    )
    assert response.status_code == 404
    params = fake_session.statements[0].compile().params
    assert "test-user-123" in params.values()


def test_runtime_logs_are_owner_scoped_and_filter_unexpired(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1", "owner_id": "test-user-123"})
    fake_session.queue(
        {
            "id": "log-1",
            "project_id": "project-1",
            "src_ip": "203.0.113.7",
            "method": "POST",
            "path": "/login",
            "status": 401,
        }
    )
    response = client.get(
        "/projects/project-1/runtime-logs?limit=10",
        headers=user_headers(client),
    )
    assert response.status_code == 200
    assert response.json()[0]["id"] == "log-1"
    log_sql = str(fake_session.statements[1].compile())
    assert "runtime_logs.project_id" in log_sql
    assert "runtime_logs.expires_at" in log_sql


def test_telemetry_projects_require_service(client: TestClient) -> None:
    assert client.get("/internal/telemetry/projects").status_code == 401


def test_telemetry_projects_returns_configured_rows(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "project-1",
            "vercel_project_id": "prj_1",
            "vercel_team_id": "team_1",
            "vercel_token_ciphertext": "cipher",
            "log_retention_days": 7,
            "telemetry_last_pulled_at": None,
        }
    )
    response = client.get(
        "/internal/telemetry/projects", headers=SERVICE_HEADERS
    )
    assert response.status_code == 200
    assert response.json()[0]["vercel_token_ciphertext"] == "cipher"
    sql = str(fake_session.statements[0].compile())
    assert "projects.vercel_token_ciphertext IS NOT NULL" in sql


def test_ingest_events_requires_service(client: TestClient) -> None:
    response = client.post(
        "/internal/telemetry/projects/project-1/events",
        json={"events": [event_payload()]},
    )
    assert response.status_code == 401


def test_ingest_events_normalizes_and_dedupes(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1", "log_retention_days": 7})
    fake_session.queue({"id": "inserted"})
    response = client.post(
        "/internal/telemetry/projects/project-1/events",
        json={"events": [event_payload()]},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json() == {"accepted": 1}
    assert fake_session.committed is True
    insert_sql = str(fake_session.statements[1].compile())
    assert "ON CONFLICT (project_id, source_id) DO NOTHING" in insert_sql
    assert "expires_at" in insert_sql
    params = fake_session.statements[1].compile().params
    assert "project-1" in params.values()


def test_ingest_events_rejects_unknown_project(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/telemetry/projects/missing/events",
        json={"events": [event_payload()]},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 404
    assert fake_session.committed is False
    assert len(fake_session.statements) == 1


def test_ingest_events_with_no_events_does_not_write(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "project-1", "log_retention_days": 7})
    response = client.post(
        "/internal/telemetry/projects/project-1/events",
        json={"events": []},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json() == {"accepted": 0}
    assert fake_session.committed is False
    assert len(fake_session.statements) == 1


def test_update_telemetry_status_requires_service(client: TestClient) -> None:
    response = client.post(
        "/internal/telemetry/projects/project-1/status",
        json={"error": None},
    )
    assert response.status_code == 401


def test_update_telemetry_status_records_error(
    client: TestClient, fake_session: FakeSession
) -> None:
    response = client.post(
        "/internal/telemetry/projects/project-1/status",
        json={"error": "Vercel returned 403"},
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert fake_session.committed is True
    params = fake_session.statements[0].compile().params
    assert "project-1" in params.values()
    assert "Vercel returned 403" in params.values()


def test_public_purge_endpoint_is_not_exposed(client: TestClient) -> None:
    assert client.post("/internal/telemetry/purge").status_code == 404


def test_purge_expired_logs_deletes_only_expired(fake_session: FakeSession) -> None:
    from app.routes.observability import purge_expired_logs

    fake_session.queue({"id": "expired"})
    assert purge_expired_logs(fake_session) == {"deleted": 1}
    sql = str(fake_session.statements[0].compile())
    assert "DELETE FROM runtime_logs" in sql
    assert "runtime_logs.expires_at" in sql
    assert fake_session.committed is True


def test_internal_runtime_logs_requires_service(client: TestClient) -> None:
    assert client.get("/internal/telemetry/runtime-logs").status_code == 401


def test_internal_runtime_logs_returns_unexpired_project_rows(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "log-1",
            "project_id": "project-1",
            "src_ip": "203.0.113.7",
            "ts": "2026-12-05T10:00:00Z",
            "path": "/login",
            "status": 401,
        }
    )
    response = client.get(
        "/internal/telemetry/runtime-logs?since=2026-12-05T09:55:00Z",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()[0]["project_id"] == "project-1"
    sql = str(fake_session.statements[0].compile())
    assert "runtime_logs.expires_at" in sql
    assert "runtime_logs.ts" in sql


def test_internal_runtime_logs_cursor_paginates_ascending(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue({"id": "log-2", "project_id": "project-1"})
    response = client.get(
        "/internal/telemetry/runtime-logs?since=2026-12-05T09:55:00Z"
        "&cursor_ts=2026-12-05T10:00:00Z&cursor_id=log-1&limit=1",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[0].compile())
    assert "runtime_logs.ts >" in sql
    assert "runtime_logs.id >" in sql
    assert "ORDER BY runtime_logs.ts ASC, runtime_logs.id ASC" in sql


def test_internal_alerts_filters_unreported_with_pagination(
    client: TestClient, fake_session: FakeSession
) -> None:
    fake_session.queue(
        {
            "id": "a1",
            "project_id": "project-1",
            "ts": "2026-12-05T10:00:00Z",
            "src_ip": "203.0.113.7",
        }
    )
    response = client.get(
        "/internal/alerts?unreported=true&project_id=project-1&limit=50&offset=100",
        headers=SERVICE_HEADERS,
    )
    assert response.status_code == 200
    sql = str(fake_session.statements[0].compile())
    assert "LEFT OUTER JOIN reports" in sql
    assert "reports.id IS NULL" in sql
    assert "alerts.project_id =" in sql
    assert "LIMIT" in sql
    assert "OFFSET" in sql
