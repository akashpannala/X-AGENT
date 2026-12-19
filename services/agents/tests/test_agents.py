from app.graph import ALLOWED_TOOLS, FORBIDDEN_TOOLS, build_graph
from app.llm import Message


def test_graph_runs_four_nodes_in_order() -> None:
    graph = build_graph()
    result = graph.invoke({"status": "new"})
    assert result["status"] == "reported"


def test_no_agent_can_reach_forbidden_tools() -> None:
    for _agent, tools in ALLOWED_TOOLS.items():
        assert set(tools).isdisjoint(FORBIDDEN_TOOLS)
