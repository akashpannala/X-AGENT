from app.github import (
    COMMENT_MARKER,
    GitHubClient,
    extract_findings,
    merge_outcome,
    render_review_comment,
)


def gate(failed: bool) -> dict:
    return {
        "reviewed_functions": 3,
        "failed": failed,
        "blocking": [
            {
                "file": "app.py",
                "line": 10,
                "function": "login",
                "cwe": "CWE-89",
                "confidence": 0.9,
                "explanation": "string built into SQL",
                "fix": None,
            }
        ]
        if failed
        else [],
        "advisory": [],
    }


def test_comment_round_trips_findings() -> None:
    original = gate(True)
    body = render_review_comment(original)
    assert COMMENT_MARKER in body
    assert "FAIL" in body
    assert extract_findings(body) == original


def test_comment_renders_pass() -> None:
    body = render_review_comment(gate(False))
    assert "PASS" in body
    assert extract_findings(body) == gate(False)


def test_extract_findings_ignores_plain_text() -> None:
    assert extract_findings("no marker here") is None
    assert extract_findings(None) is None


def test_merge_outcome_marks_failed_gate_as_override() -> None:
    assert merge_outcome(gate(True)) == ("failure", True)
    assert merge_outcome(gate(False)) == ("success", False)
    assert merge_outcome(None) == ("unknown", False)


def test_upsert_comment_updates_existing() -> None:
    client = GitHubClient(token="t", repo="o/r")
    calls: list[tuple[str, str, dict | None]] = []

    def fake_request(method: str, path: str, payload: dict | None = None):
        calls.append((method, path, payload))
        if method == "GET":
            return [{"id": 42, "body": f"{COMMENT_MARKER} old"}]
        return {"html_url": "https://example/42"}

    client._request = fake_request  # type: ignore[method-assign]
    url = client.upsert_comment(7, "new body")
    assert url == "https://example/42"
    assert calls[-1][0] == "PATCH"
    assert "/issues/comments/42" in calls[-1][1]


def test_upsert_comment_creates_when_missing() -> None:
    client = GitHubClient(token="t", repo="o/r")
    calls: list[tuple[str, str, dict | None]] = []

    def fake_request(method: str, path: str, payload: dict | None = None):
        calls.append((method, path, payload))
        if method == "GET":
            return []
        return {"html_url": "https://example/1"}

    client._request = fake_request  # type: ignore[method-assign]
    client.upsert_comment(7, "new body")
    assert calls[-1][0] == "POST"
    assert calls[-1][1].endswith("/issues/7/comments")


def test_set_status_posts_context() -> None:
    client = GitHubClient(token="t", repo="o/r")
    captured: dict = {}

    def fake_request(method: str, path: str, payload: dict | None = None):
        captured.update({"method": method, "path": path, "payload": payload})
        return {}

    client._request = fake_request  # type: ignore[method-assign]
    client.set_status("abc", "failure", "blocked")
    assert captured["path"] == "/repos/o/r/statuses/abc"
    assert captured["payload"]["state"] == "failure"
    assert captured["payload"]["context"] == "cyberguardian/gate"


def test_find_pull_for_commit_prefers_merged() -> None:
    client = GitHubClient(token="t", repo="o/r")

    def fake_request(method: str, path: str, payload: dict | None = None):
        return [
            {"number": 1, "merged_at": None},
            {"number": 2, "merged_at": "2026-01-01T00:00:00Z"},
        ]

    client._request = fake_request  # type: ignore[method-assign]
    pull = client.find_pull_for_commit("abc")
    assert pull is not None and pull["number"] == 2
