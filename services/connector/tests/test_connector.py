from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.gate import Finding
from app.reviewer import ModelAPIReviewer

from connector.main import build_reviewer
from connector.merge import build_merge_bundle
from connector.poller import Poller
from connector.quality import run_ruff
from connector.repo import workspace_path
from connector.settings import Settings


class FakeReviewer:
    def review(self, unit):
        if "eval(" in unit.source:
            return Finding(
                file=unit.path,
                line=unit.lineno,
                function=unit.qualname,
                cwe="CWE-95",
                confidence=0.99,
                explanation="eval of untrusted input",
            )
        return None


class FakeGithub:
    def __init__(self, open_pulls=None, closed_pulls=None, pull_detail=None, files=None):
        self._open = open_pulls or []
        self._closed = closed_pulls or []
        self._detail = pull_detail or {}
        self._files = files or []
        self.comments: list[tuple[int, str]] = []
        self.statuses: list[tuple[str, str, str, str | None]] = []
        self.reviews: list[tuple[int, str, str]] = []

    def list_pulls(self, state="all", per_page=100, **_kwargs):
        return self._open if state == "open" else self._closed

    def get_pull_files(self, _number):
        return self._files

    def get_pull(self, _number):
        return self._detail

    def upsert_comment(self, number, body):
        self.comments.append((number, body))
        return f"https://example/comment/{number}"

    def set_status(self, sha, state, description, context, target_url=None):
        self.statuses.append((sha, state, context, target_url))

    def create_review(self, number, body, event):
        self.reviews.append((number, body, event))
        return "https://example/review"


class FakeApi:
    def __init__(self, connection, existing_review=None, latest=None):
        self._connection = connection
        self._existing = existing_review
        self._latest = latest
        self.reviews: list[dict] = []
        self.snapshots: list[dict] = []
        self.journal: list[dict] = []
        self.polled: list[tuple[str, str | None]] = []
        self.token_requests: list[tuple[str, str]] = []

    def connections(self):
        return [self._connection]

    def due_connections(self):
        return [self._connection]

    def mark_polled(self, project_id, connection_id, error):
        self.polled.append((project_id, connection_id, error))

    def installation_token(self, project_id, connection_id):
        self.token_requests.append((project_id, connection_id))
        return "token"

    def get_review(self, _project_id, _connection_id, _pr_number):
        return self._existing

    def post_review(self, payload):
        self.reviews.append(payload)

    def snapshot_exists(self, _project_id, _commit_sha):
        return False

    def latest_snapshot(self, _project_id):
        return self._latest

    def post_snapshot(self, payload):
        self.snapshots.append(payload)

    def post_journal(self, payload):
        self.journal.append(payload)


def _write_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(
        "def handler(value):\n    return eval(value)\n", encoding="utf-8"
    )
    return repo


def _connection(repo: str = "owner/name") -> dict:
    return {
        "id": "c1",
        "project_id": "proj-1",
        "repo": repo,
        "installation_id": 9001,
        "github_repo_id": 555,
        "enabled": True,
        "poll_interval_seconds": 1800,
        "last_polled_at": None,
        "created_at": "2020-01-01T00:00:00+00:00",
    }


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        work_dir=str(tmp_path),
        quality=False,
        threshold=0.5,
    )


def test_workspace_path_slug() -> None:
    assert workspace_path("/tmp/work", "owner/name") == Path("/tmp/work/owner__name")
    assert workspace_path("/tmp/work", "owner/name", "proj-1") == Path(
        "/tmp/work/proj-1/owner__name"
    )


def test_build_reviewer_uses_model_api() -> None:
    settings = Settings(
        service_token="service-token",
        model_api_url="http://model-api:8100",
        model_api_timeout=12,
    )
    reviewer = build_reviewer(settings)
    assert isinstance(reviewer, ModelAPIReviewer)
    assert reviewer.base_url == "http://model-api:8100"
    assert reviewer.service_token == "service-token"
    assert reviewer.timeout == 12


def test_build_reviewer_requires_service_token() -> None:
    settings = Settings(service_token="")
    try:
        build_reviewer(settings)
    except ValueError as exc:
        assert "token" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_run_ruff_reports_unused_import(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "bad.py").write_text("import os\n", encoding="utf-8")
    findings = run_ruff(repo, ["bad.py"])
    assert any(item["code"] == "F401" for item in findings)


def test_due_treats_zero_interval_as_always_due(tmp_path: Path) -> None:
    poller = Poller(FakeApi(_connection()), _settings(tmp_path), FakeReviewer())
    connection = {
        "last_polled_at": "2020-01-01T00:00:00+00:00",
        "poll_interval_seconds": 0,
    }
    assert poller._due(connection) is True


def test_force_run_once_bypasses_poll_interval(tmp_path: Path, monkeypatch) -> None:
    connection = _connection()
    connection["last_polled_at"] = datetime.now(timezone.utc).isoformat()
    api = FakeApi(connection)
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: tmp_path
    )
    poller = Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: FakeGithub(),
    )

    assert poller.run_once() == []
    assert api.polled == []

    assert poller.run_once(force=True) == []
    assert api.polled == [("proj-1", "c1", None)]
    assert api.token_requests == [("proj-1", "c1")]


def test_poller_reviews_open_pull(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    connection = _connection()
    api = FakeApi(connection)
    github = FakeGithub(
        open_pulls=[{"number": 5, "head": {"sha": "headsha"}}],
        files=[
            {
                "filename": "app.py",
                "patch": "@@ -0,0 +1,2 @@\n+def handler(value):\n+    return eval(value)",
            }
        ],
    )
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)

    poller = Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: github,
    )
    assert poller.run_once() == []

    assert github.comments and "cyberguardian-review" in github.comments[0][1]
    assert github.statuses[0][1] == "failure"
    assert github.reviews[0][2] == "REQUEST_CHANGES"
    assert api.reviews[0]["project_id"] == "proj-1"
    assert api.reviews[0]["state"] == "failure"
    assert api.reviews[0]["severity"] == "high"
    assert api.polled == [("proj-1", "c1", None)]


def test_poller_skips_already_reviewed_head(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(_connection(), existing_review={"head_sha": "headsha"})
    github = FakeGithub(open_pulls=[{"number": 5, "head": {"sha": "headsha"}}])
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)

    Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: github,
    ).run_once()

    assert github.comments == []
    assert api.reviews == []


def test_poller_records_merge(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(
        _connection(),
        existing_review={"head_sha": "headsha", "findings": {"failed": True, "blocking": [{"file": "app.py"}]}},
        latest={"data": {"files": [], "functions": [], "routes": [], "imports": []}},
    )
    merged_at = datetime.now(timezone.utc).isoformat()
    github = FakeGithub(
        closed_pulls=[{"number": 5, "merged_at": merged_at}],
        pull_detail={
            "merge_commit_sha": "deadbeef",
            "head": {"sha": "headsha"},
            "base": {"sha": "basesha"},
            "user": {"login": "dev"},
        },
    )
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)

    Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: github,
    ).run_once()

    snapshot = api.snapshots[0]
    assert snapshot["project_id"] == "proj-1"
    assert snapshot["repo"] == "owner/name"
    assert snapshot["override"] is True
    assert snapshot["check_result"] == "failure"
    assert api.journal[0]["project_id"] == "proj-1"
    assert api.journal[0]["journal_id"] == "deadbeef:pr_merge"
    assert api.journal[1]["kind"] == "override"


def test_poller_skips_old_merges(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(_connection())
    github = FakeGithub(
        closed_pulls=[{"number": 5, "merged_at": "2000-01-01T00:00:00+00:00"}]
    )
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )

    Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: github,
    ).run_once()

    assert api.snapshots == []


def test_merge_bundle_without_review(tmp_path: Path) -> None:
    repo = _write_repo(tmp_path)
    snapshot, journal, _diff = build_merge_bundle(
        repo,
        project_id="proj-1",
        repo="owner/name",
        commit="abc",
        pr_number=1,
        author="dev",
        base_sha="base",
        gate=None,
        previous=None,
    )
    assert snapshot["project_id"] == "proj-1"
    assert snapshot["check_result"] == "unknown"
    assert snapshot["override"] is False
    assert journal[0]["project_id"] == "proj-1"
    assert journal[0]["kind"] == "pr_merge"
    assert "diff" in snapshot


def test_poller_fails_closed_when_reviewer_missing(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(_connection())
    github = FakeGithub(
        open_pulls=[{"number": 5, "head": {"sha": "headsha"}}],
        files=[{"filename": "app.py", "patch": "@@ -0,0 +1 @@\n+eval(x)"}],
    )
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)
    poller = Poller(
        api,
        _settings(tmp_path),
        None,  # type: ignore[arg-type]
        github_factory=lambda _token, _repo: github,
    )
    assert poller.run_once() == []
    assert github.statuses[0][1] == "failure"
    assert api.reviews[0]["state"] == "failure"
    assert "error" in api.reviews[0]["findings"]


def test_poller_fails_closed_when_review_raises(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(_connection())
    github = FakeGithub(
        open_pulls=[{"number": 5, "head": {"sha": "headsha"}}],
        files=[{"filename": "app.py", "patch": "@@ -0,0 +1 @@\n+eval(x)"}],
    )
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)

    class BrokenReviewer:
        def review(self, unit):
            raise RuntimeError("model crashed")

    poller = Poller(
        api,
        _settings(tmp_path),
        BrokenReviewer(),
        github_factory=lambda _token, _repo: github,
    )
    assert poller.run_once() == []
    assert github.statuses[0][1] == "failure"
    assert "model crashed" in api.reviews[0]["findings"]["error"]


def test_poller_paginates_closed_pulls(tmp_path: Path, monkeypatch) -> None:
    repo = _write_repo(tmp_path)
    api = FakeApi(_connection())
    seen_pages: list[int] = []

    class PagedGithub(FakeGithub):
        def list_pulls(self, state="all", per_page=100, page=1, **_kwargs):
            if state != "closed":
                return []
            seen_pages.append(page)
            if page == 1:
                return [{"number": index} for index in range(100)]
            if page == 2:
                return [{"number": 100}]
            return []

    github = PagedGithub()
    monkeypatch.setattr(
        "connector.poller.workspace.ensure_repo", lambda *a, **k: repo
    )
    monkeypatch.setattr("connector.poller.workspace.checkout", lambda *a, **k: None)
    Poller(
        api,
        _settings(tmp_path),
        FakeReviewer(),
        github_factory=lambda _token, _repo: github,
    ).run_once()
    assert seen_pages == [1, 2]
