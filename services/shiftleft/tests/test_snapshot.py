from pathlib import Path

from app.snapshot import build_diff, build_snapshot


def write(repo: Path, relative: str, source: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def test_build_snapshot_extracts_routes_and_functions(tmp_path: Path) -> None:
    write(
        tmp_path,
        "app.py",
        'from flask import Flask\n'
        "app = Flask(__name__)\n\n"
        '@app.route("/login", methods=["POST"])\n'
        "def login():\n"
        "    return 'ok'\n",
    )
    snapshot = build_snapshot(tmp_path)
    assert snapshot["files"] == ["app.py"]
    assert {"file": "app.py", "qualname": "login", "lineno": 5, "end_lineno": 6} == (
        snapshot["functions"][0]
    )
    assert snapshot["routes"][0]["key"] == "POST /login"
    assert "flask" in snapshot["imports"]


def test_build_diff_reports_added_and_removed_routes() -> None:
    previous = {
        "files": [],
        "functions": [],
        "imports": [],
        "routes": [{"key": "GET /old"}, {"key": "GET /keep"}],
    }
    current = {
        "files": [],
        "functions": [],
        "imports": [],
        "routes": [{"key": "GET /keep"}, {"key": "POST /new"}],
    }
    diff = build_diff(previous, current)
    assert diff["routes_added"] == ["POST /new"]
    assert diff["routes_removed"] == ["GET /old"]
