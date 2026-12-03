from __future__ import annotations

import base64
import subprocess
from pathlib import Path


def workspace_path(
    work_dir: str | Path, repo: str, project_id: str | None = None
) -> Path:
    base = Path(work_dir)
    if project_id:
        base = base / project_id
    return base / repo.replace("/", "__")


def _redact(message: str, token: str) -> str:
    return message.replace(token, "***") if token else message


def _git(args: list[str], *, token: str, timeout: int, cwd: str | None = None) -> None:
    """Run git with a per-command auth header so the token is never persisted."""

    header = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    command = [
        "git",
        "-c",
        f"http.extraheader=Authorization: Basic {header}",
        *args,
    ]
    try:
        subprocess.run(
            command,
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(_redact(detail or "git command failed", token)) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"git timed out: {args[0]}") from exc


def ensure_repo(
    work_dir: str | Path,
    repo: str,
    token: str,
    timeout: int = 300,
    project_id: str | None = None,
) -> Path:
    path = workspace_path(work_dir, repo, project_id)
    if (path / ".git").exists():
        _git(
            [
                "-C",
                str(path),
                "fetch",
                "--prune",
                "--no-tags",
                "origin",
                "+refs/heads/*:refs/remotes/origin/*",
                "+refs/pull/*/head:refs/remotes/origin/pull/*",
            ],
            token=token,
            timeout=timeout,
        )
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        _git(
            [
                "clone",
                "--no-checkout",
                f"https://github.com/{repo}.git",
                str(path),
            ],
            token=token,
            timeout=timeout,
        )
    return path


def checkout(path: Path, sha: str, token: str, timeout: int = 300) -> None:
    _git(
        ["-C", str(path), "checkout", "--force", "--detach", sha],
        token=token,
        timeout=timeout,
    )
