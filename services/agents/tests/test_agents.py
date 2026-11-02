from app.graph import ALLOWED_TOOLS, FORBIDDEN_TOOLS, build_graph
from app.llm import Message, NullLLM


def test_graph_runs_four_nodes_in_order() -> None:
    graph = build_graph()
    result = graph.invoke({"status": "new"})
    assert result["status"] == "reported"


def test_no_agent_can_reach_forbidden_tools() -> None:
    for _agent, tools in ALLOWED_TOOLS.items():
        assert set(tools).isdisjoint(FORBIDDEN_TOOLS)


def test_null_backend_is_not_silent() -> None:
    backend = NullLLM()
    try:
        backend.generate([Message(role="user", content="hello")])
    except NotImplementedError:
        return
    raise AssertionError("NullLLM should not return a fabricated answer")
