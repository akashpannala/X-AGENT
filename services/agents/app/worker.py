from __future__ import annotations

import logging
import sys
import time
from typing import Any

from .api import ApiClient, ModelGateway
from .graph import build_graph
from .settings import Settings

logger = logging.getLogger("cyberguardian.agents")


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
    """Investigate alerts that do not yet have a report."""

    handled: list[str] = []
    graph = build_graph()
    try:
        existing = {row.get("alert_id") for row in api.reports()}
    except Exception as exc:
        logger.warning("Failed to fetch existing reports: %s", exc)
        existing = set()

    try:
        alerts = api.alerts()
    except Exception as exc:
        logger.warning("Failed to fetch alerts: %s", exc)
        return handled

    for alert in alerts:
        alert_id = str(alert.get("id") or "")
        project_id = str(alert.get("project_id") or "")
        if not project_id or not alert_id or alert_id in existing:
            continue

        try:
            memory = api.memory_context(alert)
        except Exception as exc:
            logger.warning("Failed to fetch memory context for alert %s: %s", alert_id, exc)
            memory = []

        try:
            events = list((alert.get("window") or {}).get("events") or [])
        except Exception as exc:
            logger.warning("Failed to parse events for alert %s: %s", alert_id, exc)
            events = []

        try:
            response = gateway.report(alert, events, memory)
        except Exception as exc:
            logger.warning("Model gateway report failed for alert %s: %s", alert_id, exc)
            api.post_agent_run(
                {
                    "project_id": project_id,
                    "alert_id": alert_id,
                    "agent": "report_workflow",
                    "input": {"alert_id": alert_id},
                    "output": {
                        "status": "gateway_error",
                        "error": str(exc),
                    },
                    "model": None,
                }
            )
            continue

        report = response.get("report") if isinstance(response, dict) else None
        if isinstance(report, dict) and report:
            payload: dict[str, Any] = {
                "project_id": project_id,
                "alert_id": alert_id,
            }
            for field in REPORT_FIELDS:
                if field in report:
                    payload[field] = report[field]
            try:
                graph.invoke({"alert": alert, "report": payload, "status": "new"})
            except Exception as exc:
                logger.warning("Graph invoke failed for alert %s: %s", alert_id, exc)
            try:
                api.post_report(payload)
                existing.add(alert_id)
                handled.append(alert_id)
            except Exception as exc:
                logger.warning("Failed to post report for alert %s: %s", alert_id, exc)
        else:
            try:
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
            except Exception as exc:
                logger.warning("Failed to post agent run for alert %s: %s", alert_id, exc)
    return handled


def main(argv: list[str] | None = None) -> int:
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
        except Exception as exc:
            logger.warning("agents worker loop error: %s", exc)
            if "--once" in args:
                return 1
        if "--once" in args:
            return 0
        time.sleep(settings.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
