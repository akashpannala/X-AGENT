from __future__ import annotations

import pytest

from app.writer import ApiWriter


def test_writer_requires_project_id() -> None:
    writer = ApiWriter("http://api.test", "service-secret")
    with pytest.raises(ValueError, match="project_id"):
        writer.post_snapshot({"commit_sha": "abc"})
    with pytest.raises(ValueError, match="project_id"):
        writer.post_journal({"kind": "pr_merge"})


def test_writer_requires_configuration() -> None:
    with pytest.raises(ValueError, match="API URL and service token"):
        ApiWriter("", "")
