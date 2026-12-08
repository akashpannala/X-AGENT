from __future__ import annotations

from typing import Any

from .api import ApiClient, ModelGateway
from .graph import build_graph
from .settings import Settings


REPORT_FIELDS = (
    "hypothesis",
    "severity",
    "severity_inputs",
    "suggested_fix",
    "evidence",
    "memory_citations",
    "complete",
)


def run_once(api: ApiClient, gateway: ModelGateway) -> list[str]:
    """Investigate alerts that do not yet have a report.

    Stub gateways return no report, so no report row is created.
    """

    existing = {row.get("alert_id") for row in api.reports()}
    handled: list[str] = []
    graph = build_graph()
    for alert in api.alerts():
        alert_id = str(alert.get("id") or "")
        project_id = str(alert.get("project_id") or "")
        if not project_id or not alert_id or alert_id in existing:
            continue
        memory = api.memory_context(alert)
        events = list((alert.get("window") or {}).get("events") or [])
        response = gateway.report(alert, events, memory)
        report = response.get("report") if isinstance(response, dict) else None
        if isinstance(report, dict) and report:
            payload: dict[str, Any] = {
                "project_id": project_id,
                "alert_id": alert_id,
            }
            for field in REPORT_FIELDS:
                if field in report:
                    payload[field] = report[field]
            graph.invoke({"alert": alert, "report": payload, "status": "new"})
            api.post_report(payload)
            existing.add(alert_id)
            handled.append(alert_id)
        else:
            api.post_agent_run(
                {
                    "project_id": project_id,
                    "alert_id": alert_id,
                    "agent": "report_workflow",
                    "input": {"alert_id": alert_id},
                    "output": {
                        "status": response.get("status")
                        if isinstance(response, dict)
                        else "no_report"
                    },
                    "model": response.get("model")
                    if isinstance(response, dict)
                    else None,
                }
            )
    return handled


def main(argv: list[str] | None = None) -> int:
    import sys
    import time

    args = list(sys.argv[1:] if argv is None else argv)
    settings = Settings()
    api = ApiClient(
        settings.api_url, settings.service_token, settings.request_timeout
    )
    gateway = ModelGateway(
        settings.model_api_url,
        settings.service_token,
        settings.request_timeout,
    )
    while True:
        try:
            run_once(api, gateway)
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"agents: {exc}", file=sys.stderr, flush=True)
            if "--once" in args:
                return 1
        if "--once" in args:
            return 0
        time.sleep(settings.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
