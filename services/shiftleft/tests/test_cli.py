from pathlib import Path

from app.cli import _assemble


def test_assemble_records_override_and_open_findings(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        'from flask import Flask\napp = Flask(__name__)\n\n'
        '@app.route("/login", methods=["POST"])\ndef login():\n    return "ok"\n',
        encoding="utf-8",
    )
    gate = {
        "failed": True,
        "blocking": [
            {
                "file": "app.py",
                "line": 5,
                "function": "login",
                "cwe": "CWE-89",
                "confidence": 0.91,
                "explanation": "unsafe query",
                "fix": None,
            }
        ],
        "advisory": [],
    }
    snapshot, journal, diff = _assemble(
        tmp_path,
        project_id="project-1",
        commit="abc123",
        pr=9,
        author="dev",
        check_result="failure",
        override=True,
        gate=gate,
        from_sha=None,
        previous=None,
    )
    assert snapshot["project_id"] == "project-1"
    assert snapshot["override"] is True
    assert snapshot["check_result"] == "failure"
    assert snapshot["data"]["open_findings"] == gate["blocking"]
    assert snapshot["data"]["routes"][0]["key"] == "POST /login"
    kinds = [entry["kind"] for entry in journal]
    assert kinds == ["pr_merge", "override"]
    assert all(entry["project_id"] == "project-1" for entry in journal)
    assert "with override" in journal[0]["body"]
    assert "diff" not in snapshot
    assert diff["routes_added"] == ["POST /login"]


def test_assemble_clean_merge_has_no_override_entry(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    snapshot, journal, _ = _assemble(
        tmp_path,
        project_id="project-1",
        commit="def456",
        pr=10,
        author="dev",
        check_result="success",
        override=False,
        gate={"failed": False, "blocking": [], "advisory": []},
        from_sha=None,
        previous=None,
    )
    assert snapshot["project_id"] == "project-1"
    assert snapshot["override"] is False
    assert snapshot["data"]["open_findings"] == []
    assert [entry["kind"] for entry in journal] == ["pr_merge"]
    assert journal[0]["project_id"] == "project-1"


def test_assemble_requires_project_id(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    try:
        _assemble(
            tmp_path,
            project_id="",
            commit="def456",
            pr=10,
            author="dev",
            check_result="success",
            override=False,
            gate={"failed": False, "blocking": [], "advisory": []},
            from_sha=None,
            previous=None,
        )
    except ValueError:
        return
    raise AssertionError("expected ValueError")
