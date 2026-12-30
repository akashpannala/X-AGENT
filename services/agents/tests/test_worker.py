from __future__ import annotations

from typing import Any

from app.worker import run_once


class FakeApi:
    def __init__(self, alerts: list[dict[str, Any]], reports: list[dict[str, Any]] | None = None) -> None:
        self._alerts = alerts
        self._reports = reports or []
        self.reports_posted: list[dict[str, Any]] = []
        self.agent_runs: list[dict[str, Any]] = []

    def alerts(self) -> list[dict[str, Any]]:
        return self._alerts

    def unreported_alerts(self, limit: int = 500) -> list[dict[str, Any]]:
        reported = {row.get("alert_id") for row in self._reports}
        return [alert for alert in self._alerts if alert.get("id") not in reported]

    def reports(self) -> list[dict[str, Any]]:
        return self._reports

    def memory_context(self, _alert: dict[str, Any]) -> dict[str, Any]:
        return {"notes": [], "journal": [], "snapshot": None}

    def post_report(self, payload: dict[str, Any]) -> None:
        self.reports_posted.append(payload)
        self._reports.append(payload)

    def post_agent_run(self, payload: dict[str, Any]) -> None:
        self.agent_runs.append(payload)


class FakeGateway:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def report(self, alert: dict[str, Any], events: list[dict[str, Any]], memory: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"alert": alert, "events": events, "memory": memory})
        return self.response


def test_gateway_no_report_creates_no_report() -> None:
    api = FakeApi([{"id": "a1", "project_id": "p1", "src_ip": "10.0.0.1"}])
    gateway = FakeGateway({"report": None, "status": "no_report", "model": "test"})
    handled = run_once(api, gateway)  # type: ignore[arg-type]
    assert handled == []
    assert api.reports_posted == []
    assert len(api.agent_runs) == 1
    assert api.agent_runs[0]["project_id"] == "p1"
    assert api.agent_runs[0]["output"]["status"] == "no_report"
    assert api.agent_runs[0]["run_id"]
    run_once(api, gateway)  # type: ignore[arg-type]
    assert api.agent_runs[1]["run_id"] == api.agent_runs[0]["run_id"]


def test_alert_without_project_is_skipped() -> None:
    api = FakeApi([{"id": "a1", "src_ip": "10.0.0.1"}])
    gateway = FakeGateway({"report": None, "status": "should_not_run"})
    handled = run_once(api, gateway)  # type: ignore[arg-type]
    assert handled == []
    assert gateway.calls == []
    assert api.agent_runs == []


def test_real_style_report_is_created_and_duplicate_alert_skipped() -> None:
    alert = {"id": "a1", "project_id": "p1", "src_ip": "10.0.0.1"}
    api = FakeApi([alert])
    gateway = FakeGateway(
        {
            "report": {
                "hypothesis": "Controlled test hypothesis",
                "severity": "high",
                "suggested_fix": "Fix it",
                "complete": True,
            },
            "status": "reported",
            "model": "test",
        }
    )
    handled = run_once(api, gateway)  # type: ignore[arg-type]
    assert handled == ["a1"]
    assert api.reports_posted[0]["project_id"] == "p1"
    assert api.reports_posted[0]["alert_id"] == "a1"
    assert api.reports_posted[0]["hypothesis"] == "Controlled test hypothesis"
    assert "report_id" not in api.reports_posted[0]
    run_once(api, gateway)  # type: ignore[arg-type]
    assert len(api.reports_posted) == 1
