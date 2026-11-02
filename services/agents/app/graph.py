from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class IncidentState(TypedDict, total=False):
    alert: dict[str, Any]
    evidence_events: list[dict[str, Any]]
    memory_items: list[dict[str, Any]]
    hypothesis: str
    severity: str
    severity_inputs: dict[str, Any]
    suggested_fix: str
    report: dict[str, Any]
    status: str
    trace: list[dict[str, Any]]


ALLOWED_TOOLS: dict[str, tuple[str, ...]] = {
    "triage": ("post_alert",),
    "investigator": ("get_events", "memory_lookup"),
    "suggest": (),
    "reporter": ("post_report",),
}

FORBIDDEN_TOOLS: frozenset[str] = frozenset(
    {
        "ban",
        "unban",
        "enforce",
        "enforcement",
        "shell",
        "exec",
        "subprocess",
        "write_file",
        "delete",
    }
)


def triage(state: IncidentState) -> dict[str, Any]:
    return {"status": state.get("status") or "alert_posted"}


def investigator(state: IncidentState) -> dict[str, Any]:
    return {"status": "investigating"}


def suggest(state: IncidentState) -> dict[str, Any]:
    return {"status": "investigating"}


def reporter(state: IncidentState) -> dict[str, Any]:
    return {"status": "reported"}


def build_graph():
    builder = StateGraph(IncidentState)
    builder.add_node("triage", triage)
    builder.add_node("investigator", investigator)
    builder.add_node("suggest", suggest)
    builder.add_node("reporter", reporter)
    builder.add_edge(START, "triage")
    builder.add_edge("triage", "investigator")
    builder.add_edge("investigator", "suggest")
    builder.add_edge("suggest", "reporter")
    builder.add_edge("reporter", END)
    return builder.compile()
